"""Tests for the incremental background extraction worker and its hooks.

100% deterministic: zero tokens, zero network (a mock runner is used, and hook
subprocesses get a PATH that has python3 but no claude).

python3 -m unittest discover -s tests
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hooks"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(HOOKS))
import _scribe_curator as curator  # noqa: E402
import _scribe_worker as worker  # noqa: E402


# ---------------------------------------------------------------- helpers

def user_event(text):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def assistant_event(text):
    return {"type": "assistant",
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def write_transcript(path, events):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")


def make_shim_bin(base):
    """A PATH with python3 (a shim to this interpreter) and NO claude CLI."""
    bindir = Path(base) / "shim-bin"
    bindir.mkdir(parents=True, exist_ok=True)
    shim = bindir / "python3"
    shim.write_text("#!/bin/sh\nexec %s \"$@\"\n" % shlex.quote(sys.executable), encoding="utf-8")
    shim.chmod(0o755)
    return bindir


def run_hook(hook, project, shared, stdin="{}", env_extra=None, shim=None):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), SCRIBE_SHARED_DIR=str(shared),
               SCRIBE_AUTO_NOTES="0")
    env.pop("SCRIBE_WORKER", None)
    if shim is not None:
        env["PATH"] = str(shim)
    env.update(env_extra or {})
    return subprocess.run(["/bin/sh", str(HOOKS / "run-hook.cmd"), hook], input=stdin, env=env,
                          capture_output=True, text=True, timeout=30)


def wait_for_log(path, needle, timeout=15.0):
    deadline = time.time() + timeout
    text = ""
    while time.time() < deadline:
        if path.exists():
            text = path.read_text(encoding="utf-8", errors="replace")
            if needle in text:
                return text
        time.sleep(0.05)
    return text


def wait_lock_gone(path, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline and path.exists():
        time.sleep(0.05)
    return not path.exists()


class WorkerBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.project = self.base / "proj"
        self.project.mkdir()
        self.shared = self.base / "shared"
        self.transcript = self.base / "transcript.jsonl"
        self.scribe = self.project / ".scribe"

    def tearDown(self):
        self._tmp.cleanup()

    def cursor(self, session_id):
        return json.loads((self.scribe / "cursors" / (session_id + ".json"))
                          .read_text(encoding="utf-8"))


# ---------------------------------------------------------------- worker core

class WorkerCursorAndTurns(WorkerBase):
    def test_incremental_cursor_reads_only_appended_lines(self):
        write_transcript(self.transcript, [
            user_event("First question: postgres deadlock on upsert"),
            assistant_event("Sort rows before the bulk upsert."),
        ])
        prompts = []

        def runner(prompt, model):
            prompts.append((prompt, model))
            return "[]"

        res = worker.process_session(str(self.project), "sess-inc-1", str(self.transcript),
                                     runner=runner)
        self.assertEqual(res["status"], "ok")
        self.assertEqual((res["accepted"], res["rejected"]), (0, 0))
        self.assertIsNone(res["pending_file"])
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0][1], "haiku")  # default model
        self.assertIn("postgres deadlock on upsert", prompts[0][0])
        cursor_path = self.scribe / "cursors" / "sess-inc-1.json"
        self.assertTrue(cursor_path.is_file())
        cursor = json.loads(cursor_path.read_text(encoding="utf-8"))
        self.assertEqual(set(cursor), {"session_id", "transcript_path", "offset", "updated_at"})
        self.assertEqual(cursor["session_id"], "sess-inc-1")
        self.assertEqual(cursor["transcript_path"], str(self.transcript))
        self.assertEqual(cursor["offset"], self.transcript.stat().st_size)

        write_transcript(self.transcript, [assistant_event("Now check the deploy gate before shipping.")])
        res2 = worker.process_session(str(self.project), "sess-inc-1", str(self.transcript),
                                      runner=runner)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("postgres deadlock", prompts[1][0])
        self.assertIn("deploy gate before shipping", prompts[1][0])
        self.assertEqual(self.cursor("sess-inc-1")["offset"], self.transcript.stat().st_size)

        res3 = worker.process_session(str(self.project), "sess-inc-1", str(self.transcript),
                                      runner=runner)
        self.assertEqual(res3["status"], "no_new_content")
        self.assertEqual(len(prompts), 2)
        self.assertFalse((self.scribe / "worker.lock").exists())

    def test_extracts_only_text_turns_and_skips_tool_dumps(self):
        long_dump = {"type": "user",
                     "message": {"role": "user", "content": [
                         {"type": "tool_result", "tool_use_id": "t1", "content": "x" * 90000}]},
                     "toolUseResult": {"stdout": "y" * 90000}}
        image_text = {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "image", "source": {"data": "AAAA"}},
            {"type": "text", "text": "Visible answer about deadlock."}]}}
        plain_str_user = {"type": "user", "message": {"role": "user", "content": "Visible question"}}
        write_transcript(self.transcript, [long_dump, plain_str_user, image_text])
        prompts = []

        def runner(prompt, model):
            prompts.append(prompt)
            return "[]"

        res = worker.process_session(str(self.project), "sess-text", str(self.transcript),
                                     runner=runner)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(prompts), 1)
        self.assertIn("Visible question", prompts[0])
        self.assertIn("Visible answer about deadlock.", prompts[0])
        self.assertNotIn("xxxx", prompts[0])
        self.assertNotIn("AAAA", prompts[0])
        self.assertNotIn("tool_result", prompts[0])
        self.assertEqual(self.cursor("sess-text")["offset"], self.transcript.stat().st_size)

    def test_truncated_or_replaced_transcript_resets_offset(self):
        write_transcript(self.transcript, [user_event("old long content " * 20)])
        res = worker.process_session(str(self.project), "sess-trunc", str(self.transcript),
                                     runner=lambda p, m: "[]")
        self.assertEqual(res["status"], "ok")
        old_offset = self.cursor("sess-trunc")["offset"]
        self.assertGreater(old_offset, 0)

        self.transcript.write_text(json.dumps(user_event("fresh after truncation")) + "\n",
                                   encoding="utf-8")
        prompts = []

        def runner(prompt, model):
            prompts.append(prompt)
            return "[]"

        res2 = worker.process_session(str(self.project), "sess-trunc", str(self.transcript),
                                      runner=runner)
        self.assertEqual(res2["status"], "ok")
        self.assertIn("fresh after truncation", prompts[0])
        self.assertEqual(self.cursor("sess-trunc")["offset"], self.transcript.stat().st_size)
        log = (self.scribe / "hook.log").read_text(encoding="utf-8")
        self.assertIn("truncated/replaced", log)

    def test_text_cap_reads_the_rest_on_the_next_run(self):
        write_transcript(self.transcript, [user_event("turn %03d " % i + "k" * 1500) for i in range(15)])
        prompts = []

        def runner(prompt, model):
            prompts.append(prompt)
            return "[]"

        res = worker.process_session(str(self.project), "sess-cap", str(self.transcript),
                                     runner=runner, model="haiku")
        self.assertEqual(res["status"], "ok")
        first_offset = self.cursor("sess-cap")["offset"]
        self.assertLess(first_offset, self.transcript.stat().st_size)
        res2 = worker.process_session(str(self.project), "sess-cap", str(self.transcript),
                                      runner=runner)
        self.assertEqual(res2["status"], "ok")
        self.assertGreater(self.cursor("sess-cap")["offset"], first_offset)
        self.assertNotEqual(prompts[0], prompts[1])

    def test_model_comes_from_env_when_not_given(self):
        write_transcript(self.transcript, [user_event("model env question")])
        seen = []
        with mock.patch.dict(os.environ, {"SCRIBE_WORKER_MODEL": "sonnet"}):
            worker.process_session(str(self.project), "sess-model", str(self.transcript),
                                   runner=lambda p, m: seen.append(m) or "[]")
        self.assertEqual(seen, ["sonnet"])

    def test_recursion_guard_blocks_worker_and_hooks(self):
        write_transcript(self.transcript, [user_event("guard question")])
        called = []
        with mock.patch.dict(os.environ, {"SCRIBE_WORKER": "1"}):
            res = worker.process_session(str(self.project), "g-1", str(self.transcript),
                                         runner=lambda p, m: called.append(p) or "[]")
        self.assertEqual(res["status"], "recursion_guard")
        self.assertFalse(called)
        self.assertFalse(self.scribe.exists())

        shim = make_shim_bin(self.base)
        env = {"SCRIBE_WORKER": "1"}
        payload = json.dumps({"session_id": "g-2", "source": "startup",
                              "transcript_path": str(self.transcript)})
        for hook in ("session-start", "stop", "pre-tool-use", "pre-compact", "session-end"):
            proc = run_hook(hook, self.project, self.shared, stdin=payload, env_extra=env, shim=shim)
            self.assertEqual(proc.returncode, 0, hook)
            self.assertEqual(proc.stdout, "", hook)

        self.shared.mkdir(parents=True, exist_ok=True)
        note_path = self.shared / "note.md"
        note_path.write_text("---\nname: note\n---\nBody\n", encoding="utf-8")
        proc = run_hook("pre-tool-use", self.project, self.shared,
                        stdin=json.dumps({"session_id": "g-2", "tool_name": "Read",
                                          "tool_input": {"file_path": str(note_path)}}),
                        env_extra=env, shim=shim)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))
        self.assertFalse(self.scribe.exists())
        self.assertFalse((self.shared / ".hits.jsonl").exists())

        proc = subprocess.run([sys.executable, str(SCRIPTS / "extract_worker.py"),
                               "--project", str(self.project), "--session", "g-3",
                               "--transcript", str(self.transcript)],
                              env=dict(os.environ, SCRIBE_WORKER="1", PATH=str(shim)),
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(self.scribe.exists())


class WorkerCrashSafety(WorkerBase):
    def test_runner_error_and_invalid_json_keep_cursor(self):
        write_transcript(self.transcript, [user_event("question about deploy gate")])
        cursor_path = self.scribe / "cursors" / "sess-crash.json"

        def failing(prompt, model):
            raise RuntimeError("boom")

        res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                     runner=failing)
        self.assertEqual(res["status"], "runner_error")
        self.assertEqual(self.cursor("sess-crash")["offset"], 0)  # registered for the sweep
        self.assertFalse((self.scribe / "pending").exists())

        for bad in ("not json at all", '{"type": "pitfall"}', "[] trailing", ""):
            cursor_path.unlink()  # each answer is a first failure
            res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                         runner=lambda p, m, b=bad: b)
            self.assertEqual(res["status"], "parse_error", bad)
            self.assertEqual(self.cursor("sess-crash")["offset"], 0, bad)

        res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                     runner=lambda p, m: "[]")
        self.assertEqual(res["status"], "ok")
        offset_after_first = self.cursor("sess-crash")["offset"]

        write_transcript(self.transcript, [assistant_event("second turn about the manifest")])
        res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                     runner=failing)
        self.assertEqual(res["status"], "runner_error")
        self.assertEqual(self.cursor("sess-crash")["offset"], offset_after_first)

        def timeout(prompt, model):
            raise subprocess.TimeoutExpired(cmd="claude", timeout=1)

        res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                     runner=timeout)
        self.assertEqual(res["status"], "runner_timeout")
        self.assertEqual(self.cursor("sess-crash")["offset"], offset_after_first)

        fenced = ('```json\n[{"type": "pitfall", "name": "manifest-stamp", '
                  '"description": "d", "body": "b", "source": "", '
                  '"evidence_quote": "second turn about the manifest", "supersedes": ""}]\n```')
        res = worker.process_session(str(self.project), "sess-crash", str(self.transcript),
                                     runner=lambda p, m: fenced)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["accepted"], 1)

    def test_runner_error_envelope_is_reported_cleanly(self):
        write_transcript(self.transcript, [user_event("question")])

        def timed_out(prompt, model):
            raise worker.RunnerError("claude CLI timed out after 1s")

        res = worker.process_session(str(self.project), "sess-env", str(self.transcript),
                                     runner=timed_out)
        self.assertEqual(res["status"], "runner_timeout")
        self.assertEqual(self.cursor("sess-env")["offset"], 0)


class WorkerVerification(WorkerBase):
    def test_evidence_quote_must_be_literal_transcript_text(self):
        knowledge = self.scribe / "knowledge"
        knowledge.mkdir(parents=True, exist_ok=True)
        active = knowledge / "deploy-gate.md"
        original = "---\nname: deploy-gate\n---\noriginal active note\n"
        active.write_text(original, encoding="utf-8")
        write_transcript(self.transcript, [
            user_event("Always run `make release` before deploying;\n  the gate signs artifacts."),
            assistant_event("Noted: use make release."),
        ])
        candidates = [
            {"type": "pitfall", "name": "deploy-gate", "description": "deploy only via make release",
             "body": "Use make release.", "source": "", "supersedes": "",
             "evidence_quote": "Always run `make release` before deploying"},
            {"type": "pitfall", "name": "fabricated", "description": "made up",
             "body": "x", "source": "", "supersedes": "",
             "evidence_quote": "Never deploy on Fridays without approval"},
            {"type": "decision", "name": "whitespace-quote", "description": "ws normalized",
             "body": "x", "source": "", "supersedes": "",
             "evidence_quote": "Always run   `make release`\n before deploying"},
            {"type": "technique", "name": "no-quote", "description": "no evidence",
             "body": "x", "source": "", "supersedes": "", "evidence_quote": ""},
        ]
        res = worker.process_session(str(self.project), "evid1234", str(self.transcript),
                                     runner=lambda p, m: json.dumps(candidates))
        self.assertEqual(res["status"], "ok")
        self.assertEqual((res["accepted"], res["rejected"]), (3, 1))
        pending_file = Path(res["pending_file"])
        self.assertTrue(pending_file.is_file())
        self.assertRegex(pending_file.name, r"^evid1234-\d{8}T\d{6}Z\.json$")
        self.assertEqual(pending_file.parent, self.scribe / "pending")
        data = json.loads(pending_file.read_text(encoding="utf-8"))
        by_name = {c["name"]: c for c in data["candidates"]}
        self.assertEqual(set(by_name), {"deploy-gate", "whitespace-quote", "no-quote"})
        self.assertTrue(by_name["deploy-gate"]["evidence_verified"])
        self.assertTrue(by_name["whitespace-quote"]["evidence_verified"])
        self.assertFalse(by_name["no-quote"]["evidence_verified"])
        # active notes are never overwritten by the worker
        self.assertEqual(active.read_text(encoding="utf-8"), original)
        log = (self.scribe / "hook.log").read_text(encoding="utf-8")
        self.assertIn("accepted 3, rejected 1", log)
        self.assertIn("evidence_quote not found in transcript", log)

    def test_source_verification_rejects_broken_and_keeps_free_text(self):
        docs = self.project / "docs"
        docs.mkdir()
        (docs / "adr.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
        write_transcript(self.transcript, [user_event("The decision is in docs/adr.md line 2.")])
        quote = "The decision is in docs/adr.md line 2."

        def cand(name, source):
            return {"type": "decision", "name": name, "description": name, "body": "b",
                    "source": source, "evidence_quote": quote, "supersedes": ""}

        candidates = [
            cand("bad-file", "docs/missing.md"),
            cand("out-of-range", "docs/adr.md:9"),
            cand("good-file", "docs/adr.md:2"),
            cand("good-url", "https://example.com/adr"),
            cand("bad-url", "https://"),
            cand("lore-note", "lore://sess-42/7"),
            cand("free-text", "PR #12"),
        ]
        with mock.patch.dict(os.environ, {"LORE_DB": str(self.base / "absent-lore.db")}):
            res = worker.process_session(str(self.project), "sess-src-1", str(self.transcript),
                                         runner=lambda p, m: json.dumps(candidates))
        self.assertEqual(res["status"], "ok")
        self.assertEqual((res["accepted"], res["rejected"]), (4, 3))
        data = json.loads(Path(res["pending_file"]).read_text(encoding="utf-8"))
        by_name = {c["name"]: c for c in data["candidates"]}
        self.assertEqual(set(by_name), {"good-file", "good-url", "lore-note", "free-text"})
        self.assertEqual(by_name["good-file"]["source_status"], "ok")
        self.assertEqual(by_name["good-url"]["source_status"], "ok")
        self.assertEqual(by_name["lore-note"]["source_status"], "skipped")
        self.assertEqual(by_name["free-text"]["source_status"], "skipped")
        log = (self.scribe / "hook.log").read_text(encoding="utf-8")
        self.assertIn("broken source: docs/missing.md", log)
        self.assertIn("broken source: docs/adr.md:9", log)
        self.assertIn("broken source: https://", log)
        self.assertFalse((self.scribe / "knowledge").exists())


class WorkerPidLock(WorkerBase):
    def test_pid_lock_skips_concurrent_and_recovers_stale(self):
        lock = self.scribe / "worker.lock"
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.scribe.mkdir(parents=True, exist_ok=True)
        lock.write_text("%d\n" % dead.pid, encoding="utf-8")
        self.assertTrue(worker.acquire_lock(str(lock)))
        self.assertEqual(worker.read_lock_pid(str(lock)), os.getpid())
        worker.release_lock(str(lock))
        self.assertFalse(lock.exists())

        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            lock.write_text("%d\n" % sleeper.pid, encoding="utf-8")
            self.assertFalse(worker.acquire_lock(str(lock)))
            worker.release_lock(str(lock))  # another PID's lock: must stay
            self.assertTrue(lock.exists())
            self.assertEqual(worker.read_lock_pid(str(lock)), sleeper.pid)

            write_transcript(self.transcript, [user_event("locked out question")])
            called = []
            res = worker.process_session(str(self.project), "sess-lock", str(self.transcript),
                                         runner=lambda p, m: called.append(p) or "[]")
            self.assertEqual(res["status"], "locked")
            self.assertFalse(called)
            self.assertIn("worker.lock held", (self.scribe / "hook.log").read_text(encoding="utf-8"))
        finally:
            sleeper.terminate()
            sleeper.wait(timeout=10)

        # the dead holder's lock is recovered
        self.assertTrue(worker.acquire_lock(str(lock)))
        self.assertEqual(worker.read_lock_pid(str(lock)), os.getpid())
        worker.release_lock(str(lock))
        self.assertFalse(lock.exists())

        res = worker.process_session(str(self.project), "sess-lock", str(self.transcript),
                                     runner=lambda p, m: "[]")
        self.assertEqual(res["status"], "ok")
        self.assertFalse(lock.exists())


# ---------------------------------------------------------------- whole transcripts

def tool_result_event(size):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "x" * size}]}}


class WorkerDrain(WorkerBase):
    def run_worker(self, sid="", path="", runner=None, **kw):
        kw.setdefault("lock_wait", 0)
        return worker.run_worker(str(self.project), sid, str(path), runner=runner, **kw)

    def test_no_turn_is_lost_between_tool_dumps(self):
        """Shaped like a real transcript: lines of very mixed size, most of it tool output."""
        events = []
        for i in range(120):
            events += [tool_result_event((i * 997) % 9000), user_event("marker-%03d " % i + "k" * 400)]
            if i % 40 == 0:
                events.append(tool_result_event(300000))
        write_transcript(self.transcript, events)
        prompts = []
        res = self.run_worker("s-all", self.transcript, lambda p, m: prompts.append(p) or "[]")
        joined = "\n".join(prompts)
        for i in range(120):
            self.assertEqual(joined.count("marker-%03d" % i), 1, i)
        self.assertEqual(res["chunks"], len(prompts))
        self.assertLess(len(prompts), 8)  # tool output does not use up the slices
        self.assertEqual(self.cursor("s-all")["offset"], self.transcript.stat().st_size)

    def test_over_long_line_is_skipped_and_the_next_turn_kept(self):
        write_transcript(self.transcript, [user_event("before"), tool_result_event(5000),
                                           user_event("after")])
        read = worker.read_new_turns(str(self.transcript), 0, max_line_bytes=1000)
        self.assertEqual([t for _, t in read["turns"]], ["before", "after"])
        self.assertEqual(read["new_offset"], self.transcript.stat().st_size)

    def test_line_still_being_written_is_left_for_the_next_run(self):
        write_transcript(self.transcript, [user_event("one")])
        complete = self.transcript.stat().st_size
        rest = json.dumps(user_event("two")) + "\n"
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(rest[:20])
        read = worker.read_new_turns(str(self.transcript), 0)
        self.assertEqual(read["new_offset"], complete)
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.write(rest[20:])
        read = worker.read_new_turns(str(self.transcript), complete)
        self.assertFalse(read["reset"])
        self.assertEqual(read["turns"], [("user", "two")])

    def test_meta_and_compact_summary_turns_are_ignored(self):
        write_transcript(self.transcript, [dict(user_event("skill body"), isMeta=True),
                                           dict(user_event("summary"), isCompactSummary=True),
                                           user_event("real")])
        self.assertEqual(worker.read_new_turns(str(self.transcript), 0)["turns"], [("user", "real")])

    def test_failed_first_run_is_found_by_the_sweep(self):
        write_transcript(self.transcript, [user_event("first run fails")])

        def failing(prompt, model):
            raise worker.RunnerError("claude CLI exited 1")

        self.run_worker("s-first", self.transcript, failing)
        self.assertEqual(worker.unfinished_sessions(str(self.project)),
                         [("s-first", str(self.transcript))])
        self.run_worker(runner=lambda p, m: "[]")
        self.assertEqual(worker.unfinished_sessions(str(self.project)), [])

    def test_unparseable_slice_is_skipped_after_three_tries(self):
        write_transcript(self.transcript, [user_event("poison")])
        calls = []

        def prose(prompt, model):
            calls.append(prompt)
            return "Sure! []"

        for _ in range(6):
            self.run_worker("s-bad", self.transcript, prose)
        self.assertEqual(len(calls), worker.MAX_PARSE_FAILURES)
        cursor = self.cursor("s-bad")
        self.assertEqual(cursor["offset"], self.transcript.stat().st_size)
        self.assertNotIn("failures", cursor)
        self.assertIn("slice skipped", (self.scribe / "hook.log").read_text(encoding="utf-8"))

    def test_one_worker_drains_every_session_left_behind(self):
        for i in range(4):
            path = self.base / ("t%d.jsonl" % i)
            write_transcript(path, [user_event("session-%d" % i)])
            worker.save_cursor(str(self.scribe / "cursors"), "s%d" % i, str(path), 0)
        prompts = []

        def runner(prompt, model):
            prompts.append(prompt)
            return "no json" if "session-1" in prompt else "[]"

        res = self.run_worker("s2", self.base / "t2.jsonl", runner)
        self.assertEqual((res["status"], res["chunks"]), ("done", 4))
        self.assertIn("session-2", prompts[0])  # its own session first
        self.assertEqual([s for s, _ in worker.unfinished_sessions(str(self.project))], ["s1"])

    def test_session_that_finds_the_lock_held_is_done_by_the_running_worker(self):
        other = self.base / "other.jsonl"
        write_transcript(self.transcript, [user_event("mine")])
        write_transcript(other, [user_event("ended meanwhile")])
        prompts = []

        def runner(prompt, model):
            prompts.append(prompt)
            if len(prompts) == 1:
                self.assertEqual(self.run_worker("late", other, runner)["status"], "locked")
            return "[]"

        self.run_worker("first", self.transcript, runner)
        self.assertEqual(len(prompts), 2)
        self.assertIn("ended meanwhile", prompts[1])

    def test_model_calls_per_run_are_capped_and_the_rest_is_kept(self):
        write_transcript(self.transcript, [user_event("%d " % i + "k" * 3900) for i in range(30)])
        calls = []
        self.run_worker("s-cap", self.transcript, lambda p, m: calls.append(p) or "[]", max_chunks=2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(worker.unfinished_sessions(str(self.project))), 1)

    def test_lock_not_refreshed_for_long_is_stale_even_with_a_live_pid(self):
        lock = self.scribe / "worker.lock"
        self.scribe.mkdir()
        lock.write_text("%d\n" % os.getppid(), encoding="utf-8")  # a PID reused after a reboot
        self.assertTrue(worker.lock_is_held(str(lock)))
        old = time.time() - worker.LOCK_STALE_SECONDS - 1
        os.utime(str(lock), (old, old))
        self.assertFalse(worker.lock_is_held(str(lock)))
        self.assertTrue(worker.acquire_lock(str(lock)))

    def test_verbose_cli_output_still_gives_the_answer(self):
        events = [{"type": "system"}, {"type": "result", "is_error": False, "result": "[]"}]
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps(events), stderr="")
        with mock.patch.object(worker.subprocess, "run", return_value=done):
            self.assertEqual(worker.default_runner("p", "haiku"), "[]")


# ---------------------------------------------------------------- hooks / CLI

class SessionStartSweepAndPending(WorkerBase):
    def test_unfinished_sessions_and_spawn_respect_lock(self):
        t1 = self.base / "old.jsonl"
        write_transcript(t1, [user_event("unfinished session turn")])
        cursors = self.scribe / "cursors"
        cursors.mkdir(parents=True, exist_ok=True)
        (cursors / "old1.json").write_text(json.dumps(
            {"session_id": "old1", "transcript_path": str(t1), "offset": 0, "updated_at": ""}),
            encoding="utf-8")
        done_t = self.base / "done.jsonl"
        write_transcript(done_t, [user_event("done")])
        (cursors / "done1.json").write_text(json.dumps(
            {"session_id": "done1", "transcript_path": str(done_t),
             "offset": done_t.stat().st_size, "updated_at": ""}), encoding="utf-8")
        (cursors / "gone1.json").write_text(json.dumps(
            {"session_id": "gone1", "transcript_path": str(self.base / "gone.jsonl"),
             "offset": 0, "updated_at": ""}), encoding="utf-8")
        self.assertEqual(worker.unfinished_sessions(str(self.project)), [("old1", str(t1))])

        with mock.patch.object(worker, "spawn_worker", return_value=object()) as spawn:
            self.assertEqual(worker.spawn_unfinished(str(self.project)), 1)
            spawn.assert_called_once_with(str(self.project))

        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            (self.scribe / "worker.lock").write_text("%d\n" % sleeper.pid, encoding="utf-8")
            with mock.patch.object(worker, "spawn_worker", return_value=object()) as spawn:
                self.assertEqual(worker.spawn_unfinished(str(self.project)), 0)
                spawn.assert_not_called()
        finally:
            sleeper.terminate()
            sleeper.wait(timeout=10)
            (self.scribe / "worker.lock").unlink()

    def test_session_start_notices_pending_and_runs_crash_recovery(self):
        knowledge = self.scribe / "knowledge"
        knowledge.mkdir(parents=True, exist_ok=True)
        (knowledge / "existing.md").write_text(
            "---\nname: existing\ndescription: existing note\nupdated: 2026-12-01\n---\nBody\n",
            encoding="utf-8")
        pdir = self.scribe / "pending"
        pdir.mkdir(parents=True, exist_ok=True)
        pending_file = pdir / "evid1234-20261222T000000Z.json"

        def set_pending(candidates):
            pending_file.write_text(json.dumps(
                {"session_id": "evid1234", "created_at": "2026-12-22T00:00:00Z", "model": "haiku",
                 "candidates": candidates}), encoding="utf-8")

        set_pending([
            {"type": "pitfall", "name": "cand-a", "description": "first", "evidence_verified": True},
            {"type": "decision", "name": "cand-b", "description": "second", "evidence_verified": False},
        ])
        shim = make_shim_bin(self.base)
        env_extra = {"LORE_DB": str(self.base / "absent-lore.db")}
        start = '{"session_id": "new-sess", "source": "startup"}'

        def context(stdin):
            proc = run_hook("session-start", self.project, self.shared, stdin=stdin,
                            shim=shim, env_extra=env_extra)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

        ctx = context(start)
        self.assertIn("- existing — existing note", ctx)
        self.assertIn("(2 pending candidate notes — /scribe-review turns them into notes or drops them)", ctx)
        self.assertNotIn("superseded", ctx)

        set_pending([{"type": "pitfall", "name": "cand-a", "description": "first",
                      "evidence_verified": True}])
        self.assertIn("(1 pending candidate note — /scribe-review turns them into notes or drops them)", context(start))

        set_pending([])
        ctx = context(start)
        self.assertNotIn("pending candidate", ctx)

        # crash recovery: an unfinished prior cursor makes SessionStart spawn a detached worker
        t1 = self.base / "old.jsonl"
        write_transcript(t1, [user_event("unfinished prior session turn")])
        cursors = self.scribe / "cursors"
        cursors.mkdir(parents=True, exist_ok=True)
        (cursors / "old1.json").write_text(json.dumps(
            {"session_id": "old1", "transcript_path": str(t1), "offset": 0, "updated_at": ""}),
            encoding="utf-8")
        proc = run_hook("session-start", self.project, self.shared, stdin=start,
                        shim=shim, env_extra=env_extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        log = self.scribe / "hook.log"
        text = wait_for_log(log, "worker: session=old1 claude CLI not found")
        self.assertIn("worker: session=old1 claude CLI not found", text)
        self.assertEqual(json.loads((cursors / "old1.json").read_text(encoding="utf-8"))["offset"], 0)
        self.assertTrue(wait_lock_gone(self.scribe / "worker.lock"))

    def test_pending_notice_prints_even_without_notes(self):
        pdir = self.scribe / "pending"
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "x.json").write_text(json.dumps(
            {"candidates": [{"name": "c", "type": "pitfall", "description": "d"}]}), encoding="utf-8")
        shim = make_shim_bin(self.base)
        proc = run_hook("session-start", self.project, self.shared,
                        stdin='{"session_id": "p", "source": "startup"}', shim=shim)
        self.assertEqual(proc.returncode, 0)
        ctx = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(ctx, "(1 pending candidate note — /scribe-review turns them into notes or drops them)")


class ExtractWorkerEntrypoint(WorkerBase):
    def test_default_runner_calls_claude_cli_and_parses_json_envelope(self):
        write_transcript(self.transcript, [user_event("Always run `make release` before deploying.")])
        bindir = self.base / "fake-bin"
        bindir.mkdir()
        claude = bindir / "claude"
        claude.write_text(
            "#!%s\n" % sys.executable
            + "import json, os, sys\n"
            + "answer = json.dumps([{\n"
            + "    'type': 'pitfall', 'name': 'deploy-gate',\n"
            + "    'description': 'deploy only via make release', 'body': 'Use make release.',\n"
            + "    'source': '', 'supersedes': '',\n"
            + "    'evidence_quote': 'Always run `make release` before deploying.'}])\n"
            + "with open(os.environ['FAKE_CLAUDE_LOG'], 'w', encoding='utf-8') as f:\n"
            + "    json.dump({'argv': sys.argv[1:], 'worker_env': os.environ.get('SCRIBE_WORKER'),\n"
            + "               'prompt': sys.stdin.read()}, f)\n"
            + "print(json.dumps({'type': 'result', 'is_error': False, 'result': answer}))\n",
            encoding="utf-8")
        claude.chmod(0o755)
        fake_log = self.base / "fake-claude.json"
        env = dict(os.environ, PATH=str(bindir),
                   FAKE_CLAUDE_LOG=str(fake_log), SCRIBE_AUTO_NOTES="0",
                   LORE_DB=str(self.base / "absent-lore.db"))
        env.pop("SCRIBE_WORKER", None)
        env.pop("SCRIBE_WORKER_MODEL", None)
        proc = subprocess.run([sys.executable, str(SCRIPTS / "extract_worker.py"),
                               "--project", str(self.project), "--session", "sess-fake",
                               "--transcript", str(self.transcript)],
                              env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        call = json.loads(fake_log.read_text(encoding="utf-8"))
        argv = call["argv"]
        for token in ("-p", "--model", "haiku", "--output-format", "json",
                      "--no-session-persistence", "--strict-mcp-config"):
            self.assertIn(token, argv)
        # untrusted transcript text: no tools, no user settings (permission mode, hooks)
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "")
        self.assertEqual(call["worker_env"], "1")
        self.assertIn("make release", call["prompt"])
        pending = list((self.scribe / "pending").glob("sess-fak-*.json"))
        self.assertEqual(len(pending), 1)
        data = json.loads(pending[0].read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "haiku")
        self.assertEqual(data["candidates"][0]["name"], "deploy-gate")
        self.assertEqual(self.cursor("sess-fake")["offset"], self.transcript.stat().st_size)

    def test_missing_claude_cli_exits_zero_and_keeps_cursor(self):
        write_transcript(self.transcript, [user_event("question for missing claude")])
        empty_path = self.base / "empty-path"
        empty_path.mkdir()
        env = dict(os.environ, PATH=str(empty_path),
                   LORE_DB=str(self.base / "absent-lore.db"))
        env.pop("SCRIBE_WORKER", None)

        def run():
            return subprocess.run([sys.executable, str(SCRIPTS / "extract_worker.py"),
                                   "--project", str(self.project), "--session", "sess-noclaude",
                                   "--transcript", str(self.transcript)],
                                  env=env, capture_output=True, text=True, timeout=30)

        proc = run()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")
        cursor = self.scribe / "cursors" / "sess-noclaude.json"
        self.assertEqual(self.cursor("sess-noclaude")["offset"], 0)
        self.assertFalse((self.scribe / "pending").exists())
        log = (self.scribe / "hook.log").read_text(encoding="utf-8")
        self.assertIn("claude CLI not found", log)
        self.assertFalse((self.scribe / "worker.lock").exists())

        cursor.write_text(json.dumps({"session_id": "sess-noclaude",
                                      "transcript_path": str(self.transcript),
                                      "offset": 5, "updated_at": ""}), encoding="utf-8")
        proc = run()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(cursor.read_text(encoding="utf-8"))
        self.assertEqual((data["offset"], data["updated_at"]), (5, ""))


class PendingCli(WorkerBase):
    def cli(self, *args):
        env = dict(os.environ, SCRIBE_SHARED_DIR=str(self.shared))
        env.pop("CLAUDE_PROJECT_DIR", None)
        return subprocess.run([sys.executable, str(SCRIPTS / "scribe.py"), "--project",
                               str(self.project), *args], env=env, capture_output=True, text=True,
                              check=True)

    def test_pending_cli_lists_and_removes(self):
        pdir = self.scribe / "pending"
        pdir.mkdir(parents=True, exist_ok=True)
        f1 = pdir / "evid1234-20261222T010000Z.json"
        f1.write_text(json.dumps({
            "session_id": "evid1234", "created_at": "2026-12-22T01:00:00Z", "model": "haiku",
            "candidates": [
                {"type": "pitfall", "name": "deploy-gate", "description": "deploy only via gate",
                 "evidence_verified": True, "source": "docs/adr.md:2", "source_status": "ok",
                 "supersedes": "old-gate"},
                {"type": "decision", "name": "hmac-verify", "description": "verify webhooks",
                 "evidence_verified": False, "source": "", "source_status": ""},
            ]}), encoding="utf-8")
        f2 = pdir / "evid5678-20261222T020000Z.json"
        f2.write_text(json.dumps([
            {"type": "technique", "name": "sort-rows", "description": "sort before upsert",
             "evidence_verified": True}]), encoding="utf-8")

        out = self.cli("pending").stdout
        self.assertIn("scribe pending — 2 files, 3 candidates", out)
        self.assertIn("- evid1234-20261222T010000Z.json (2 candidates; session_id evid1234, "
                      "created_at 2026-12-22T01:00:00Z, model haiku)", out)
        self.assertIn("- [pitfall] deploy-gate — deploy only via gate "
                      "(evidence verified, source ok: docs/adr.md:2, supersedes: old-gate)", out)
        self.assertIn("- [decision] hmac-verify — verify webhooks (evidence unverified)", out)
        self.assertIn("- [technique] sort-rows — sort before upsert (evidence verified)", out)

        out = self.cli("pending", "--drop", f1.name).stdout
        self.assertIn("removed 1 file", out)
        self.assertFalse(f1.exists())
        self.assertTrue(f2.exists())
        self.assertIn("scribe pending — 1 file, 1 candidate", out)

        out = self.cli("pending", "--drop", "../escape.json").stdout
        self.assertIn("No pending file named `escape.json`", out)

        out = self.cli("pending", "--clear").stdout
        self.assertIn("removed 1 file", out)
        self.assertIn("scribe pending — 0 files, 0 candidates", out)
        self.assertIn("No pending candidates.", out)
        self.assertFalse(f2.exists())

        out = self.cli("pending").stdout
        self.assertIn("No pending candidates.", out)


class PendingReview(PendingCli):
    test_pending_cli_lists_and_removes = None  # inherited helper only

    def setUp(self):
        super().setUp()
        self.shared.mkdir()
        for stem, desc in (("systemd-symlink-restart", "deploy with a systemd symlink needs restart"),
                           ("claude-code-hooks-paths", "hook commands need full paths"),
                           ("claude-code-login-file", "login file and keychain differ")):
            (self.shared / (stem + ".md")).write_text(
                "---\nname: %s\ndescription: %s\n---\nBody\n" % (stem, desc), encoding="utf-8")
        self.pdir = self.scribe / "pending"
        self.pdir.mkdir(parents=True)
        self.file = self.pdir / "a.json"
        self.file.write_text(json.dumps({"session_id": "sess-a", "created_at": "2026-12-22", "candidates": [
            {"type": "pitfall", "name": "deploy-restart-symlink", "description": "systemd deploy",
             "body": "Use restart.", "evidence_quote": "restart, not reload", "evidence_verified": True},
            {"type": "technique", "name": "unrelated-topic", "description": "nothing in common"},
            {"type": "decision", "name": "third", "description": "three"}]}), encoding="utf-8")

    def names(self):
        return [c["name"] for c in json.loads(self.file.read_text(encoding="utf-8"))["candidates"]]

    def test_review_shows_full_text_and_the_closest_note(self):
        out = self.cli("pending", "--review").stdout
        self.assertIn("3 of 3 candidates", out)
        self.assertIn("1. [pitfall] deploy-restart-symlink", out)
        self.assertIn("body: Use restart.", out)
        self.assertIn("evidence: restart, not reload", out)
        self.assertEqual(out.count("close note:"), 1)
        self.assertIn(str(self.shared / "systemd-symlink-restart.md"), out)
        self.assertIn("evidence: none found", out)
        self.assertEqual(len(self.names()), 3)  # reading changes nothing

        out = self.cli("pending", "--review", "--limit", "1").stdout
        self.assertIn("1 of 3 candidates (2 more after these)", out)
        self.assertNotIn("unrelated-topic", out)

    def test_drop_items_keeps_the_rest_and_the_file_goes_with_the_last(self):
        self.assertIn("1 left", self.cli("pending", "--drop", "a.json", "--items", "1,3").stdout)
        self.assertEqual(self.names(), ["unrelated-topic"])
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["session_id"], "sess-a")
        for bad in ("2", "0", "x"):
            with self.assertRaises(subprocess.CalledProcessError):
                self.cli("pending", "--drop", "a.json", "--items", bad)
        with self.assertRaises(subprocess.CalledProcessError):
            self.cli("pending", "--items", "1")
        self.assertEqual(self.names(), ["unrelated-topic"])
        self.cli("pending", "--drop", "a.json", "--items", "1")
        self.assertFalse(self.file.exists())
        self.assertIn("No pending candidates.", self.cli("pending", "--review").stdout)

    def test_reflect_prompt_names_waiting_candidates(self):
        def tenth_turn(sid):
            for _ in range(10):
                proc = run_hook("stop", self.project, self.shared,
                                stdin=json.dumps({"session_id": sid}))
            return json.loads(proc.stdout)["reason"]

        self.assertIn("3 candidate(s) from earlier sessions wait", tenth_turn("with"))
        self.file.unlink()
        reason = tenth_turn("without")
        self.assertNotIn("candidate(s)", reason)
        self.assertTrue(reason.endswith('If nothing → respond "Nothing to record." only.'))


class Curator(WorkerBase):
    """Pending candidates become notes in the background (mock model)."""

    def setUp(self):
        super().setUp()
        self.shared.mkdir()
        self.note = self.shared / "systemd-symlink-restart.md"
        self.original = "---\nname: systemd-symlink-restart\ndescription: systemd symlink deploy restart\n---\nOld.\n"
        self.note.write_text(self.original, encoding="utf-8")
        env = mock.patch.dict(os.environ, {"SCRIBE_SHARED_DIR": str(self.shared), "SCRIBE_AUTO_NOTES": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.pdir = self.scribe / "pending"

    def pend(self, *cands):
        self.pdir.mkdir(parents=True, exist_ok=True)
        base = {"type": "pitfall", "description": "systemd symlink deploy", "body": "b",
                "evidence_quote": "q", "evidence_verified": True}
        (self.pdir / "a.json").write_text(json.dumps(
            {"session_id": "sess-a", "candidates": [dict(base, **c) for c in cands]}), encoding="utf-8")

    def left(self):
        path = self.pdir / "a.json"
        return json.loads(path.read_text(encoding="utf-8"))["candidates"] if path.exists() else []

    def curate(self, decisions):
        answer = decisions if isinstance(decisions, str) else json.dumps(decisions)
        self.prompts = []
        return curator.curate(str(self.project), runner=lambda p, m: self.prompts.append((p, m)) or answer)

    NEW = {"action": "new", "scope": "project", "name": "Deploy Gate!", "type": "decision",
           "description": "before a deploy", "body": "Run make release."}

    def test_new_merge_and_drop(self):
        self.pend({"name": "one"}, {"name": "two"}, {"name": "three"}, {"name": "four"})
        counts = self.curate([dict(self.NEW, items=[1, 4]),
                              {"items": [2], "action": "merge", "note": "shared/systemd-symlink-restart",
                               "body": "reload is\nnot enough"},
                              {"items": [3], "action": "drop", "reason": "trivia"}])
        self.assertEqual(counts, {"new": 2, "merge": 1, "drop": 1})
        self.assertEqual(self.prompts[0][1], "sonnet")
        self.assertIn("Old.", self.prompts[0][0])  # the close note is shown in full
        text = (self.scribe / "knowledge" / "deploy-gate.md").read_text(encoding="utf-8")
        for part in ("name: deploy-gate\n", "source: session sess-a\n", "verified: false\n", "Run make release."):
            self.assertIn(part, text)
        merged = self.note.read_text(encoding="utf-8")
        self.assertTrue(merged.startswith(self.original))  # nothing it said is changed
        self.assertIn("(session sess-a, not verified):** reload is not enough", merged)
        self.assertEqual(self.left(), [])
        log = [json.loads(x) for x in (self.scribe / "auto_notes.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["action"] for r in log], ["new", "merge", "drop"])
        self.assertEqual(log[2]["candidates"][0]["name"], "three")  # a dropped one can be found again
        lint = subprocess.run([sys.executable, str(SCRIPTS / "scribe.py"), "--project", str(self.project), "lint"],
                              capture_output=True, text=True)
        self.assertEqual(lint.returncode, 0, lint.stdout)

    def test_refused_decisions_write_nothing_and_stop_after_three_tries(self):
        (self.scribe / "knowledge").mkdir(parents=True)
        (self.scribe / "knowledge" / "taken.md").write_text("mine", encoding="utf-8")
        bad = [
            dict(self.NEW, items=[1], name="taken"),
            dict(self.NEW, items=[1], scope="/etc"),
            dict(self.NEW, items=[1], name="../.."),
            dict(self.NEW, items=[1], body="password: hunter2hunter2"),
            dict(self.NEW, items=[1], body="use ghp_" + "a" * 36),
            dict(self.NEW, items=[9]),
            dict(self.NEW, items=[True]),
            {"items": [1], "action": "merge", "note": "shared/../../x", "body": "x"},
            {"items": [1], "action": "delete"},
            "not an object",
        ]
        for decision in bad:
            self.pend({"name": "one"})
            self.assertEqual(sum(self.curate([decision]).values()), 0, decision)
            self.assertEqual(self.left()[0]["tries"], 1, decision)
        self.assertEqual(self.note.read_text(encoding="utf-8"), self.original)
        self.assertEqual(sorted(p.name for p in (self.scribe / "knowledge").iterdir()), ["taken.md"])
        self.assertEqual((self.scribe / "knowledge" / "taken.md").read_text(encoding="utf-8"), "mine")

        self.curate("no json")
        self.curate("no json")
        self.curate([])
        self.assertEqual(self.prompts, [])  # not paid for a fourth time
        self.assertEqual(self.left()[0]["tries"], 3)  # still there for /scribe-review

    def test_no_verified_evidence_is_never_written(self):
        self.pend({"name": "one", "evidence_verified": False})
        self.assertEqual(self.curate([dict(self.NEW, items=[1])]), {"new": 0, "merge": 0, "drop": 1})
        self.assertFalse((self.scribe / "knowledge").exists())

    def test_runner_failure_keeps_candidates_untouched(self):
        self.pend({"name": "one"})

        def failing(prompt, model):
            raise worker.RunnerError("usage limit")

        curator.curate(str(self.project), runner=failing)
        self.assertNotIn("tries", self.left()[0])

    def test_worker_goes_from_transcript_to_note(self):
        write_transcript(self.transcript, [user_event("Always run make release first.")])
        cand = {"type": "pitfall", "name": "gate", "description": "d", "body": "b",
                "evidence_quote": "Always run make release first."}

        def go(**env):
            with mock.patch.dict(os.environ, env):
                worker.run_worker(str(self.project), "s1", str(self.transcript), lock_wait=0,
                                  runner=lambda p, m: json.dumps([cand]),
                                  curator=lambda p, m: json.dumps([dict(self.NEW, items=[1])]))

        go(SCRIBE_AUTO_NOTES="0")
        self.assertFalse((self.scribe / "knowledge").exists())
        self.assertEqual(len(list(self.pdir.iterdir())), 1)
        go()  # nothing new in the transcript, but the candidate still waits
        self.assertTrue((self.scribe / "knowledge" / "deploy-gate.md").exists())
        self.assertEqual(list(self.pdir.iterdir()), [])
        self.assertFalse((self.scribe / "worker.lock").exists())

    def test_conversation_stays_quiet_and_the_tenth_turn_starts_the_worker(self):
        write_transcript(self.transcript, [user_event("a turn")])
        self.pend({"name": "one", "tries": 3})
        shim = make_shim_bin(self.base)
        env = {"SCRIBE_AUTO_NOTES": "1", "LORE_DB": str(self.base / "absent.db")}
        stdin = json.dumps({"session_id": "quiet", "transcript_path": str(self.transcript)})
        proc = run_hook("session-start", self.project, self.shared, stdin=stdin, shim=shim, env_extra=env)
        self.assertNotIn("pending", proc.stdout)
        for turn in range(10):
            self.assertFalse((self.scribe / "cursors").exists(), turn)
            proc = run_hook("stop", self.project, self.shared, stdin=stdin, shim=shim, env_extra=env)
            self.assertEqual((proc.returncode, proc.stdout), (0, ""))
        needle = "worker: session=quiet claude CLI not found"
        self.assertIn(needle, wait_for_log(self.scribe / "hook.log", needle))
        self.assertTrue(wait_lock_gone(self.scribe / "worker.lock"))


class HookLaunchers(WorkerBase):
    def test_hooks_json_registers_pre_compact_and_session_end(self):
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for event, script in (("PreCompact", "pre-compact"), ("SessionEnd", "session-end")):
            self.assertIn(event, hooks)
            entry = hooks[event][0]["hooks"][0]
            self.assertEqual(entry["type"], "command")
            self.assertIn("run-hook.cmd", entry["command"])
            self.assertTrue(entry["command"].endswith(script))
            self.assertLessEqual(entry["timeout"], 10)
        for event in ("SessionStart", "PreToolUse", "Stop"):
            self.assertIn(event, hooks)

    def test_pre_compact_and_session_end_spawn_detached_worker(self):
        write_transcript(self.transcript, [user_event("a turn before compaction")])
        shim = make_shim_bin(self.base)
        env_extra = {"LORE_DB": str(self.base / "absent-lore.db")}
        log = self.scribe / "hook.log"
        for hook, sid, label in (("pre-compact", "pcsess1234", "pcsess12"),
                                 ("session-end", "sesess5678", "sesess56")):
            payload = json.dumps({"session_id": sid, "transcript_path": str(self.transcript),
                                  "cwd": str(self.project)})
            started = time.time()
            proc = run_hook(hook, self.project, self.shared, stdin=payload,
                            shim=shim, env_extra=env_extra)
            self.assertEqual(proc.returncode, 0, hook)
            self.assertEqual(proc.stdout, "", hook)
            self.assertLess(time.time() - started, 5.0, hook)  # returned immediately
            text = wait_for_log(log, "worker: session=%s claude CLI not found" % label)
            self.assertIn("worker: session=%s claude CLI not found" % label, text, hook)
            self.assertEqual(self.cursor(sid)["offset"], 0)  # the next sweep finds it
            self.assertTrue(wait_lock_gone(self.scribe / "worker.lock"))

    def test_hook_without_transcript_path_is_noop(self):
        shim = make_shim_bin(self.base)
        proc = run_hook("pre-compact", self.project, self.shared,
                        stdin=json.dumps({"session_id": "x"}), shim=shim)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))
        self.assertFalse((self.scribe / "hook.log").exists())


if __name__ == "__main__":
    unittest.main()
