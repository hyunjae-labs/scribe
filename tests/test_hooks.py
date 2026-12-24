"""Run the hooks the way Claude Code does (through run-hook.cmd), and the
scripts/scribe.py command line, in temp folders.

python3 -m unittest discover -s tests
"""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hooks"
sys.path.insert(0, str(HOOKS))
import _scribe_core as core  # noqa: E402


def run(hook, project, shared, stdin="{}", budget=None, env_extra=None, raw=False):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), SCRIBE_SHARED_DIR=str(shared),
               SCRIBE_AUTO_NOTES="0")  # the in-session prompt; test_worker.py covers the default
    if budget is not None:
        env["SCRIBE_CATALOG_BUDGET"] = str(budget)
    env.update(env_extra or {})
    # The wrapper has no shebang (it is also a .cmd file); Claude Code's shell runs it as
    # a shell script, so run it with sh the same way.
    proc = subprocess.run(["/bin/sh", str(HOOKS / "run-hook.cmd"), hook], input=stdin, env=env,
                          capture_output=True, text=True, check=True)
    if raw:
        return proc
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def call(project, shared, tool, tool_input, session="sess-0001", **kw):
    """One PreToolUse event."""
    payload = json.dumps({"session_id": session, "hook_event_name": "PreToolUse",
                          "tool_name": tool, "tool_input": tool_input})
    return run("pre-tool-use", project, shared, stdin=payload, **kw)


def note(folder, stem, description="", updated="2026-10-29", extra=(), body="Body line."):
    folder.mkdir(parents=True, exist_ok=True)
    head = ["---", f"name: {stem}"]
    head += [f"description: {description}"] if description else []
    head += [f"updated: {updated}", *extra, "---", "", body]
    (folder / f"{stem}.md").write_text("\n".join(head), encoding="utf-8")


def zsh_note(folder, enforce="block"):
    """The note as 0.4 wrote it on 2026-11-01: its front matter still has `triggers:`,
    `enforce:` and `fix:`, which 0.5 ignores."""
    note(folder, "zsh-is-the-mac-shell",
         "The Bash tool on a Mac runs zsh: `echo =====` fails with \"= not found\".",
         updated="2026-11-01",
         extra=["triggers:", "  Bash: 'echo\\s+='   # a word that starts with = after echo",
                "  Write|Edit:", "    - '(^|/)\\.env$'",
                f"enforce: {enforce}", "fix: \"Quote it: echo '====='\""])


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def write_log(path, events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


def read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project, self.shared = base / "proj", base / "shared"
        self.knowledge = self.project / ".scribe" / "knowledge"
        self.project.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def context(self, **kw):
        out = run("session-start", self.project, self.shared, **kw)
        return out and out["hookSpecificOutput"]["additionalContext"]

    def call(self, tool, tool_input, **kw):
        return call(self.project, self.shared, tool, tool_input, **kw)


class SupersedeHelper(unittest.TestCase):
    def note(self, stem, meta=None, name=None):
        return {"stem": stem, "name": name or stem, "meta": meta or {}}

    def test_targets_parse_single_list_and_brackets(self):
        self.assertEqual(core.supersedes_targets({"supersedes": "old"}), ["old"])
        self.assertEqual(core.supersedes_targets({"supersedes": "old, older"}), ["old", "older"])
        self.assertEqual(core.supersedes_targets({"supersedes": "[old, `older`]"}), ["old", "older"])
        self.assertEqual(core.supersedes_targets({}), [])
        self.assertEqual(core.supersedes_targets({"supersedes": " , "}), [])

    def test_chain_hides_targets_and_keeps_the_latest(self):
        notes = [self.note("v1"), self.note("v2", {"supersedes": "v1"}),
                 self.note("v3", {"supersedes": "v2"})]
        self.assertEqual(core.superseded_slugs(notes), {"v1", "v2"})

    def test_cycle_self_reference_and_unknown_target_hide_nothing(self):
        cycle = [self.note("a", {"supersedes": "b"}), self.note("b", {"supersedes": "a"})]
        self.assertEqual(core.superseded_slugs(cycle), set())
        self.assertEqual(core.superseded_slugs([self.note("a", {"supersedes": "a"})]), set())
        self.assertEqual(core.superseded_slugs([self.note("a", {"supersedes": "missing"})]), set())

    def test_target_may_be_a_note_name(self):
        notes = [self.note("old-file", name="old-decision"),
                 self.note("new", {"supersedes": "old-decision"})]
        self.assertEqual(core.superseded_slugs(notes), {"old-file"})

    def test_ambiguous_slug_hides_nothing(self):
        notes = [self.note("same"), self.note("same", name="other"),
                 self.note("new", {"supersedes": "same"})]
        self.assertEqual(core.superseded_slugs(notes), set())


class SessionStartCatalog(Folders):
    def test_lists_shared_first_then_project(self):
        note(self.shared, "zsh-traps", "zsh is the Mac shell")
        note(self.knowledge, "deploy-gate", "deploy only through the gate")
        text = self.context()
        self.assertIn("- zsh-traps — zsh is the Mac shell", text)
        self.assertIn("- deploy-gate — deploy only through the gate", text)
        self.assertLess(text.index("zsh-traps"), text.index("deploy-gate"))

    def test_newest_first(self):
        note(self.shared, "old", "old", updated="2026-01-01")
        note(self.shared, "new", "new", updated="2026-10-29")
        text = self.context()
        self.assertLess(text.index("- new"), text.index("- old"))

    def test_no_output_without_notes_and_counter_reset(self):
        legacy = self.project / ".scribe" / "turn_count"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text("7")
        start = '{"session_id": "s-1", "source": "startup"}'
        self.assertIsNone(run("session-start", self.project, self.shared, stdin=start))
        state = json.loads((self.project / ".scribe" / "turns" / "s-1.json").read_text())
        self.assertEqual(state, {"count": 0, "review_next": False})
        self.assertFalse(legacy.exists())  # the shared counter of 0.5.0 is gone
        self.assertTrue(self.shared.is_dir())

    def test_large_project_folds_to_pointer_within_budget(self):
        note(self.shared, "zsh-traps", "zsh is the Mac shell")
        for i in range(600):
            note(self.knowledge, f"long-note-name-for-folding-{i:04d}", "x" * 120)
        (self.project / "docs").mkdir()
        (self.project / "docs" / "INDEX.md").write_text("index", encoding="utf-8")
        text = self.context(budget=6000)
        self.assertLessEqual(len(text), 6000)
        self.assertIn("- zsh-traps — zsh is the Mac shell", text)
        self.assertIn("600 notes, too many to list", text)
        self.assertIn("docs/INDEX.md", text)
        self.assertNotIn("long-note-name-for-folding-0000", text)

    def test_tiny_budget_still_fits(self):
        for i in range(50):
            note(self.shared, f"shared-note-{i:02d}", "y" * 100)
        text = self.context(budget=400)
        self.assertLessEqual(len(text), 400)
        self.assertIn("older shared notes not listed", text)

    def test_title_folded_and_heading_fallbacks(self):
        self.knowledge.mkdir(parents=True)
        (self.knowledge / "a.md").write_text("---\ntitle: Title only\ntags: [x]\n---\n\nBody",
                                             encoding="utf-8")
        (self.knowledge / "b.md").write_text("---\nname: b\ndescription: >-\n  folded\n  text\n---\nBody",
                                             encoding="utf-8")
        (self.knowledge / "c.md").write_text("# Heading only\n\nBody", encoding="utf-8")
        (self.knowledge / "INDEX.md").write_text("# index", encoding="utf-8")
        (self.knowledge / "log.md").write_text("# log", encoding="utf-8")
        text = self.context()
        self.assertIn("- a — Title only", text)
        self.assertIn("- b — folded text", text)
        self.assertIn("- c — Heading only", text)
        self.assertNotIn("- INDEX", text)
        self.assertNotIn("- log", text)
        self.assertIn("found with /scribe-search (or grep)", text)
        self.assertIn("`updated:`", text)

    def test_description_quoting(self):
        """A description that starts with a quote but goes on stays whole; a quoted one loses
        its quotes, and a comment after them."""
        self.shared.mkdir()
        (self.shared / "q.md").write_text(
            '---\nname: q\ndescription: "Fix the build" is a recurring ask\n---\nBody', encoding="utf-8")
        (self.shared / "r.md").write_text(
            "---\nname: r\ndescription: 'it''s quoted'   # comment\n---\nBody", encoding="utf-8")
        text = self.context()
        self.assertIn('- q — "Fix the build" is a recurring ask', text)
        self.assertIn("- r — it's quoted", text)

    def test_old_trigger_lines_are_ignored(self):
        """A note from 0.4 lists by its description; its `triggers:` block, even a pattern that
        does not compile, adds no line, and a key after the block still reads."""
        zsh_note(self.shared)
        note(self.knowledge, "broken", updated="2026-10-30",
             extra=["triggers:", "  Bash: 'echo ('", "enforce: warn", "description: still read"])
        text = self.context()
        self.assertIn('- zsh-is-the-mac-shell — The Bash tool on a Mac runs zsh: `echo =====` fails '
                      'with "= not found".', text)
        self.assertIn("- broken — still read", text)
        for word in ("trigger", "enforce", "block", "Quote it", "skipped", "["):
            self.assertNotIn(word, text)
        self.assertFalse((self.project / ".scribe" / "triggers.json").exists())

    def test_superseded_notes_are_hidden_with_a_count(self):
        note(self.knowledge, "old-rule", "old rule", updated="2026-01-01")
        note(self.knowledge, "new-rule", "new rule", updated="2026-11-01",
             extra=["supersedes: old-rule"])
        note(self.knowledge, "other", "still current", updated="2026-10-01")
        text = self.context()
        self.assertIn("- new-rule — new rule", text)
        self.assertIn("- other — still current", text)
        self.assertNotIn("old-rule", text)
        self.assertIn("1 superseded note omitted", text)
        self.assertIn("--include-superseded", text)

    def test_supersedes_chain_hides_history_and_cycle_hides_nothing(self):
        note(self.knowledge, "v1", "one", updated="2026-01-01")
        note(self.knowledge, "v2", "two", updated="2026-02-01", extra=["supersedes: v1"])
        note(self.knowledge, "v3", "three", updated="2026-03-01", extra=["supersedes: v2"])
        note(self.shared, "loop-a", "a", extra=["supersedes: loop-b"])
        note(self.shared, "loop-b", "b", extra=["supersedes: loop-a"])
        text = self.context()
        self.assertIn("- v3 — three", text)
        self.assertNotIn("- v2", text)
        self.assertNotIn("- v1", text)
        self.assertIn("- loop-a — a", text)
        self.assertIn("- loop-b — b", text)
        self.assertIn("2 superseded notes omitted", text)

    def test_catalog_without_superseded_notes_has_no_count_line(self):
        note(self.knowledge, "plain", "x")
        self.assertNotIn("superseded", self.context())


class SessionStartMapAndLogs(Folders):
    MAP = ("---\nname: map\nupdated: 2026-11-01\n---\n\n## Key facts\n- Ships only with `make release`\n\n"
           "## Situation → search words → note\n- before a release → `release|deploy|ship` → deploy-gate\n")

    def test_project_map_comes_first(self):
        note(self.shared, "zsh-traps", "zsh is the Mac shell")
        note(self.knowledge, "deploy-gate", "deploy only through the gate")
        (self.knowledge / "MAP.md").write_text(self.MAP, encoding="utf-8")
        text = self.context()
        self.assertTrue(text.startswith("## scribe project map (`.scribe/knowledge/MAP.md`)\n## Key facts"))
        self.assertIn("- before a release → `release|deploy|ship` → deploy-gate", text)
        self.assertLess(text.index("Key facts"), text.index("## scribe notes"))
        self.assertNotIn("name: map", text)
        self.assertNotIn("- map", text)  # the map is not listed as a note

    def test_long_map_is_cut_and_everything_fits(self):
        self.knowledge.mkdir(parents=True)
        lines = "\n".join(f"- situation {i} → `word{i}` → note-{i}" for i in range(300))
        (self.knowledge / "MAP.md").write_text(f"---\nname: map\n---\n{lines}\n", encoding="utf-8")
        for i in range(40):
            note(self.shared, f"shared-note-{i:02d}", "z" * 120)
        text = self.context(budget=3000)
        self.assertLessEqual(len(text), 3000)
        self.assertIn("… (cut; read `.scribe/knowledge/MAP.md` for the rest)", text)
        self.assertNotIn("situation 299", text)
        self.assertIn("## scribe notes", text)

    def test_the_hits_log_does_not_change_the_order(self):
        """Newest first, whatever the log holds: reads, or the warnings 0.4 wrote."""
        now = time.time()
        note(self.shared, "old-but-read", "a", updated="2026-01-01")
        note(self.shared, "newest", "b", updated="2026-10-30")
        note(self.shared, "old-warned", "c", updated="2026-01-02")
        write_log(self.shared / ".hits.jsonl", [{"t": iso(now - 400 * 86400), "kind": "start"}]
                  + [{"t": iso(now - 60), "note": "old-but-read", "kind": "read"}] * 9
                  + [{"t": iso(now - 3600), "note": "old-warned", "kind": "warn"}] * 5)
        text = self.context()
        self.assertLess(text.index("- newest — b"), text.index("- old-warned — c"))
        self.assertLess(text.index("- old-warned — c"), text.index("- old-but-read — a"))
        self.assertNotIn("[", text)  # no [N hits] marks

    def test_garden_reminder_after_a_month(self):
        note(self.shared, "a", "x")
        write_log(self.shared / ".hits.jsonl", [{"t": iso(time.time() - 40 * 86400), "kind": "start"}])
        self.assertIn("notes not gardened for 40 days. /scribe-garden", self.context())
        (self.shared / ".garden_last").write_text(iso(time.time() - 86400), encoding="utf-8")
        self.assertNotIn("not gardened", self.context())

    def test_fresh_install_starts_both_hit_logs_quietly(self):
        note(self.shared, "a", "x")
        note(self.knowledge, "b", "y")
        self.assertNotIn("not gardened", self.context())
        for log in (self.shared / ".hits.jsonl", self.project / ".scribe" / "hits.jsonl"):
            self.assertEqual(read_log(log)[0]["kind"], "start")


class PreToolUse(Folders):
    def test_registered_for_read_only(self):
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.assertEqual([entry["matcher"] for entry in hooks["PreToolUse"]], ["Read"])

    def test_never_blocks_or_warns(self):
        """Not even for a note from 0.4 whose `triggers:` match the call and say `enforce: block`."""
        zsh_note(self.shared)
        note(self.knowledge, "any-tool", "x", extra=["triggers:", "  '*': 'qqq-marker'", "enforce: block"])
        for tool, tool_input in (("Bash", {"command": "echo ====="}),
                                 ("Write", {"file_path": "/repo/.env", "content": "A=1"}),
                                 ("Grep", {"pattern": "qqq-marker"}),
                                 ("Read", {"file_path": "/repo/qqq-marker/echo =====.txt"}),
                                 ("Read", {"file_path": str(self.shared / "zsh-is-the-mac-shell.md")})):
            proc = self.call(tool, tool_input, raw=True)
            self.assertEqual((proc.returncode, proc.stdout), (0, ""), tool)
        logs = (self.shared / ".hits.jsonl", self.project / ".scribe" / "hits.jsonl")
        kinds = [e["kind"] for log in logs if log.exists() for e in read_log(log)]
        self.assertEqual(sorted(kinds), ["read", "start"])  # only the Read of the note
        self.assertFalse((self.project / ".scribe" / "triggers.json").exists())

    def test_reading_a_note_is_logged(self):
        zsh_note(self.shared)
        note(self.knowledge, "local", "y")
        self.assertIsNone(self.call("Read", {"file_path": str(self.shared / "zsh-is-the-mac-shell.md")},
                                    session="abcdefgh-1234"))
        self.call("Read", {"file_path": str(self.knowledge / "local.md")})
        self.call("Read", {"file_path": os.path.realpath(self.knowledge / "local.md")})
        self.call("Read", {"file_path": str(self.project / "README.md")})
        self.call("Read", {"file_path": str(self.knowledge / "MAP.md")})
        self.call("Bash", {"command": f"cat {self.knowledge / 'local.md'}"})  # only a Read counts
        self.assertEqual([(e["note"], e["kind"], e["tool"], e["session"])
                          for e in read_log(self.shared / ".hits.jsonl")[1:]],
                         [("zsh-is-the-mac-shell", "read", "Read", "abcdefgh")])
        self.assertEqual([(e["note"], e["kind"]) for e in read_log(self.project / ".scribe" / "hits.jsonl")[1:]],
                         [("local", "read"), ("local", "read")])

    def test_stays_import_light(self):
        """It runs before every Read, so it must not import logging or pathlib (~8 ms)."""
        note(self.shared, "plain", "x")
        payload = json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(self.shared / "plain.md")}})
        proc = run("pre-tool-use", self.project, self.shared, stdin=payload, raw=True,
                   env_extra={"PYTHONPROFILEIMPORTTIME": "1"})
        imported = {line.rsplit("|", 1)[-1].strip() for line in proc.stderr.splitlines()}
        self.assertIn("_scribe_core", imported)
        self.assertFalse(imported & {"logging", "pathlib", "calendar"}, imported)

    def test_broken_input_never_blocks(self):
        zsh_note(self.shared)
        for stdin in ("", "not json", '["Read"]', '{"tool_name": "Read", "tool_input": "x.md"}',
                      '{"tool_name": "Read", "tool_input": {"file_path": 7}}'):
            self.assertIsNone(run("pre-tool-use", self.project, self.shared, stdin=stdin), stdin)


def start(project, shared, session, source):
    run("session-start", project, shared,
        stdin=json.dumps({"session_id": session, "source": source}))


def stops(project, shared, session, n):
    """n Stop events of one session; the 1-based turns that got the reflect prompt."""
    outs = [run("stop", project, shared, stdin=json.dumps({"session_id": session}))
            for _ in range(n)]
    return [i + 1 for i, o in enumerate(outs) if o], outs


class StopPrompt(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.project, self.shared = Path(self._tmp.name) / "proj", Path(self._tmp.name) / "shared"
        self.project.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_every_tenth_turn_and_names_shared_folder(self):
        start(self.project, self.shared, "t", "startup")
        fired, outs = stops(self.project, self.shared, "t", 20)
        self.assertEqual(fired, [10, 20])
        self.assertEqual(outs[9]["decision"], "block")
        self.assertIn(str(self.shared), outs[9]["reason"])
        self.assertIn("→ TEST:", outs[9]["reason"])
        self.assertNotIn("compacted", outs[9]["reason"])
        self.assertIsNone(run("stop", self.project, self.shared,
                              stdin='{"session_id": "t", "stop_hook_active": true}'))
        # the prompt's own follow-up Stop is not counted as a turn
        self.assertEqual(stops(self.project, self.shared, "t", 10)[0], [10])

    def test_prompt_carries_value_gate_provenance_and_supersession(self):
        start(self.project, self.shared, "t", "startup")
        reason = [run("stop", self.project, self.shared,
                      stdin=json.dumps({"session_id": "t"})) for _ in range(10)][-1]["reason"]
        for token in ("source:", "lore://<session_id>/<chunk_id>", "scribe.py verify",
                      "supersedes: <old-slug>", "git log"):
            self.assertIn(token, reason)

    def test_compaction_keeps_the_count_and_reviews_at_next_stop(self):
        """2026-11-07: a long session compacted six times and was reviewed once in two days,
        because every compaction reset the count before it reached ten."""
        start(self.project, self.shared, "long", "startup")
        self.assertEqual(stops(self.project, self.shared, "long", 6)[0], [])
        start(self.project, self.shared, "long", "compact")
        fired, outs = stops(self.project, self.shared, "long", 1)
        self.assertEqual(fired, [1])
        self.assertIn("compacted", outs[0]["reason"])
        self.assertIn("→ TEST:", outs[0]["reason"])
        self.assertEqual(stops(self.project, self.shared, "long", 10)[0], [10])

    def test_compaction_with_few_turns_between_still_reviews(self):
        """Three turns between compactions: 0.5.0 never reviewed; now each compaction does."""
        start(self.project, self.shared, "long", "startup")
        fired = []
        for _ in range(4):
            fired.append(stops(self.project, self.shared, "long", 3)[0])
            start(self.project, self.shared, "long", "compact")
        self.assertEqual(fired, [[], [1], [1], [1]])
        self.assertEqual(stops(self.project, self.shared, "long", 1)[0], [1])

    def test_resume_keeps_the_count(self):
        start(self.project, self.shared, "r", "startup")
        stops(self.project, self.shared, "r", 6)
        start(self.project, self.shared, "r", "resume")
        self.assertEqual(stops(self.project, self.shared, "r", 4)[0], [4])

    def test_startup_and_clear_start_over(self):
        for source in ("startup", "clear"):
            start(self.project, self.shared, "c", "startup")
            stops(self.project, self.shared, "c", 6)
            start(self.project, self.shared, "c", source)
            self.assertEqual(stops(self.project, self.shared, "c", 10)[0], [10], source)

    def test_sessions_in_one_project_count_apart(self):
        """2026-11-05: four sessions of one project added to one counter, and the prompt came
        in the session that happened to end the tenth turn."""
        start(self.project, self.shared, "a", "startup")
        self.assertEqual(stops(self.project, self.shared, "a", 6)[0], [])
        start(self.project, self.shared, "b", "startup")  # used to reset a's count
        self.assertEqual(stops(self.project, self.shared, "b", 5)[0], [])
        self.assertEqual(stops(self.project, self.shared, "a", 4)[0], [4])
        self.assertEqual(stops(self.project, self.shared, "b", 5)[0], [5])

    def test_bad_input_never_breaks(self):
        for stdin in ("", "not json", "[1, 2]", '{"session_id": 7}', '{"session_id": "../../x"}'):
            run("session-start", self.project, self.shared, stdin=stdin)
            run("stop", self.project, self.shared, stdin=stdin)
        turns = self.project / ".scribe" / "turns"
        self.assertTrue(all(f.parent == turns for f in turns.iterdir()))
        self.assertFalse((self.project.parent / "x.json").exists())

    def test_old_session_files_are_pruned(self):
        start(self.project, self.shared, "old", "startup")
        old = self.project / ".scribe" / "turns" / "old.json"
        then = time.time() - 15 * 86400
        os.utime(old, (then, then))
        start(self.project, self.shared, "new", "startup")
        self.assertFalse(old.exists())
        self.assertTrue((old.parent / "new.json").exists())

    def test_no_word_about_triggers(self):
        """Not even when the hits log still holds this session's warnings, written by 0.4."""
        with tempfile.TemporaryDirectory() as t:
            project, shared = Path(t) / "proj", Path(t) / "shared"
            project.mkdir()
            zsh_note(shared)
            now = time.time()
            write_log(shared / ".hits.jsonl", [{"t": iso(now), "kind": "start"}]
                      + [{"t": iso(now), "note": "zsh-is-the-mac-shell", "kind": "warn",
                          "session": "abcdefgh"}] * 2)
            run("session-start", project, shared)
            stop = '{"session_id": "abcdefgh-1"}'
            reason = [run("stop", project, shared, stdin=stop) for _ in range(10)][-1]["reason"]
            for word in ("trigger", "enforce", "block", "fired", "zsh-is-the-mac-shell"):
                self.assertNotIn(word, reason.lower())


class ScribeCli(Folders):
    def cli(self, *args, check=True):
        env = dict(os.environ, SCRIBE_SHARED_DIR=str(self.shared))
        env.pop("CLAUDE_PROJECT_DIR", None)
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "scribe.py"), "--project",
                               str(self.project), *args], env=env, capture_output=True, text=True,
                              check=check).stdout

    def cli_result(self, *args, env_extra=None):
        env = dict(os.environ, SCRIBE_SHARED_DIR=str(self.shared))
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.update(env_extra or {})
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "scribe.py"), "--project",
                               str(self.project), *args], env=env, capture_output=True, text=True)

    def test_search_ranks_spelling_variants(self):
        note(self.shared, "zsh-is-the-mac-shell", "The Mac Bash tool runs zsh; echo ===== fails")
        note(self.knowledge, "test-server-login", "Der Prüf-Server ist nur hinter dem VPN erreichbar")
        note(self.knowledge, "unrelated", "nothing to see")
        nfd = "Prüf server"  # macOS hands out decomposed (NFD) text; notes are NFC
        out = self.cli("search", nfd, "test server", "staging")
        self.assertIn("1. test-server-login — project", out)
        self.assertIn(f"matched: {nfd}, test server", out)
        self.assertNotIn("unrelated", out)
        self.assertIn("1. zsh-is-the-mac-shell — shared", self.cli("search", "zsh", "shells", "SHELL"))
        self.assertIn("No note matches any of: kubernetes, k8s", self.cli("search", "kubernetes", "k8s"))

    def test_search_ignores_old_trigger_lines(self):
        zsh_note(self.shared)
        self.assertIn("No note matches any of: quote", self.cli("search", "quote"))  # only in `fix:`
        self.assertIn("No note matches any of: env", self.cli("search", "env"))  # only in `triggers:`
        self.assertIn("1. zsh-is-the-mac-shell — shared", self.cli("search", "zsh"))

    def test_search_follows_the_project_map(self):
        note(self.knowledge, "a-note", "alpha")
        note(self.knowledge, "b-note", "beta")
        (self.knowledge / "MAP.md").write_text("- before a release → `release` → b-note\n",
                                               encoding="utf-8")
        out = self.cli("search", "release")
        self.assertIn("1. b-note", out)
        self.assertNotIn("a-note", out)

    def test_search_reads_extra_record_folders(self):
        docs = self.project / "docs" / "decisions"
        note(docs, "why-postgres", "we chose postgres over mysql")
        self.assertIn("1. why-postgres — docs", self.cli("search", "--dir", "docs", "postgres"))

    def test_search_finds_a_project_note_in_a_subfolder(self):
        note(self.knowledge / "billing", "invoice-rounding", "round each line, not the total")
        self.assertIn("1. invoice-rounding — .scribe/knowledge", self.cli("search", "rounding"))
        self.assertIn("project 0", self.cli("garden"))  # Reads in subfolders are not logged, so it cannot judge them

    def test_garden_report_and_done(self):
        now = time.time()
        today = iso(now)[:10]
        zsh_note(self.shared)
        note(self.shared, "zsh-mac-shell-traps", "zsh traps", updated="2026-01-01",
             extra=["triggers:", "  Bash: 'echo\\s+='"])
        note(self.knowledge, "stale-claim", "the export works", updated="2026-01-01",
             body="Fixed in v1.2.0 and still fine.")
        note(self.knowledge, "used-old", "old but read", updated="2026-01-01")
        note(self.knowledge, "fresh", "new note", updated=today)
        (self.knowledge / "MAP.md").write_text("- releases → `release` → fresh, gone-note\n",
                                               encoding="utf-8")
        write_log(self.shared / ".hits.jsonl", [{"t": iso(now - 400 * 86400), "kind": "start"},
                                                {"t": iso(now - 380 * 86400), "note": "x", "kind": "read"}]
                  + [{"t": iso(now - 3600), "note": "zsh-mac-shell-traps", "kind": "warn"}] * 4)
        write_log(self.project / ".scribe" / "hits.jsonl",
                  [{"t": iso(now - 90 * 86400), "kind": "start"},
                   {"t": iso(now - 86400), "note": "used-old", "kind": "read"}])
        out = self.cli("garden")
        self.assertIn("project 3 (`.scribe/knowledge`).\n", out)
        dup = out.split("## 1.")[1].split("## 2.")[0]
        self.assertIn("shared/zsh-is-the-mac-shell ↔ shared/zsh-mac-shell-traps: names share mac, shell, zsh",
                      dup)
        claims = out.split("## 2.")[1].split("## 3.")[0]
        self.assertIn("project/stale-claim (2026-01-01): Fixed in v1.2.0 and still fine.", claims)
        prune = out.split("## 3.")[1].split("## 4.")[0]
        self.assertIn("project/stale-claim (updated 2026-01-01)", prune)
        self.assertIn("shared/zsh-mac-shell-traps (updated 2026-01-01)", prune)  # a warning is no use
        self.assertNotIn("used-old", prune)
        self.assertNotIn("fresh", prune)
        mapped = out.split("## 4. Project map")[1]
        self.assertIn("names `gone-note`, which is not a note", mapped)
        self.assertIn("Not on the map: stale-claim, used-old", mapped)
        for word in ("trigger", "promote", "enforce", "block", "## 5."):
            self.assertNotIn(word, out.lower())
        self.assertFalse((self.project / ".scribe" / "triggers.json").exists())  # the report only reads

        self.assertIn("dropped 1 hit lines", self.cli("garden", "--done"))
        log = read_log(self.shared / ".hits.jsonl")
        self.assertEqual(log[0]["kind"], "start")
        self.assertEqual(len(log), 5)
        self.assertTrue((self.shared / ".garden_last").is_file())
        self.assertTrue((self.project / ".scribe" / "garden_last").is_file())

    def test_garden_status_words_in_another_language(self):
        note(self.knowledge, "export", "Export nach CSV", updated="2026-01-01", body="Ist seit 2.1 behoben.")
        self.assertIn("- none", self.cli("garden").split("## 2.")[1].split("## 3.")[0])
        claims = self.cli("garden", "--status-words", "behoben|funktioniert").split("## 2.")[1]
        self.assertIn("project/export (2026-01-01): Ist seit 2.1 behoben.", claims)

    def test_garden_waits_for_sixty_days_of_hits(self):
        note(self.knowledge, "old", "x", updated="2026-01-01")
        write_log(self.project / ".scribe" / "hits.jsonl", [{"t": iso(time.time() - 10 * 86400),
                                                             "kind": "start"}])
        self.assertIn("project: not judged yet; Reads are logged since", self.cli("garden"))

    def test_search_fuzzy_fallback_helps_typos_conservatively(self):
        note(self.knowledge, "webhook-idempotency",
             "Store an idempotency key to skip duplicate webhook events")
        out = self.cli("search", "idempotancy")
        self.assertIn("1. webhook-idempotency — project", out)
        self.assertIn("idempotancy (fuzzy ≈ idempotency)", out)
        # Correctly spelled exact term still scores as exact (no fuzzy marker).
        exact = self.cli("search", "idempotency")
        self.assertIn("matched: idempotency", exact)
        self.assertNotIn("fuzzy", exact)

    def test_search_hides_superseded_notes_until_asked(self):
        note(self.knowledge, "deploy-gate", "deploy only through make release",
             updated="2026-01-01", body="Old gate: quantum pipeline.")
        note(self.knowledge, "deploy-release-v2", "deploy through make release, now signed",
             updated="2026-11-01", extra=["supersedes: deploy-gate"])
        current = self.cli("search", "deploy")
        self.assertIn("1. deploy-release-v2 — project, updated 2026-11-01, score", current)
        self.assertNotIn("deploy-gate", current)
        self.assertIn("searched 1; 1 superseded omitted; terms: deploy", current)
        history = self.cli("search", "--include-superseded", "deploy")
        self.assertIn("deploy-gate — project, updated 2026-01-01, superseded, score", history)
        self.assertNotIn("superseded omitted", history)
        self.assertIn("1. deploy-gate", history)  # same score, stable path order
        # a term only the hidden note matches
        miss = self.cli("search", "quantum")
        self.assertIn("No note matches any of: quantum", miss)
        self.assertIn("1 superseded note hidden; --include-superseded shows them.", miss)
        self.assertIn("1. deploy-gate", self.cli("search", "--include-superseded", "quantum"))

    def test_search_supersedes_cycle_hides_nothing(self):
        note(self.knowledge, "loop-a", "alpha loop", extra=["supersedes: loop-b"])
        note(self.knowledge, "loop-b", "beta loop", extra=["supersedes: loop-a"])
        out = self.cli("search", "loop")
        self.assertIn("loop-a", out)
        self.assertIn("loop-b", out)
        self.assertNotIn("superseded", out)

    def test_search_fuzzy_fallback_keeps_negative_queries_empty(self):
        note(self.knowledge, "pg-deadlock", "Sort rows before a bulk upsert to avoid deadlock")
        note(self.shared, "webhook-hmac", "Verify webhook callbacks with HMAC-SHA256")
        for args in (["kubernetes", "k8s"], ["terraform"], ["graphql"], ["grahpql"], ["terrafom"]):
            self.assertIn("No note matches any of: " + ", ".join(args), self.cli("search", *args))
        # A typo with no close neighbour in the notes stays unmatched.
        note(self.knowledge, "stripe-duplicate", "Stripe delivers events more than once; skip repeats")
        self.assertIn("No note matches any of: idempotancy", self.cli("search", "idempotancy"))
        # A close typo does match (deadlock -> dedlock).
        self.assertIn("1. pg-deadlock", self.cli("search", "dedlock"))

    def test_lint_accepts_legacy_notes_and_valid_optional_fields(self):
        note(self.shared, "legacy-note", "legacy", updated="2026-01-01",
             extra=["triggers:", "  Bash: 'echo\\s+='"])
        note(self.knowledge, "old-note", "older decision", updated="2026-01-01")
        note(self.knowledge, "new-note", "current decision", updated="2026-11-01",
             extra=["source: PR #12", "verified: 2026-11-01", "confidence: high",
                    "supersedes: old-note"])
        note(self.knowledge, "bool-note", "b", extra=["verified: no", "confidence: medium",
                                                     "source: https://example.test/x"])
        res = self.cli_result("lint")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("scribe schema lint — 4 notes checked", res.stdout)
        self.assertIn("No schema problems.", res.stdout)

    def test_lint_reports_schema_and_frontmatter_problems(self):
        note(self.knowledge, "target", "ok", updated="2026-11-01")
        note(self.knowledge, "bad-values", "b",
             extra=["confidence: certain", "verified: maybe", "source:"])
        note(self.knowledge, "bad-supersedes", "b",
             extra=["supersedes: missing-note, bad-supersedes"])
        note(self.knowledge, "valid-date", "b", extra=["verified: 2026-11-01", "confidence: low"])
        self.knowledge.mkdir(parents=True, exist_ok=True)
        (self.knowledge / "unclosed.md").write_text(
            "---\nname: unclosed\ndescription: no end\nupdated: 2026-11-01\n", encoding="utf-8")
        (self.knowledge / "malformed.md").write_text(
            "---\nname: malformed\nthis line has no colon\nupdated: 2026-11-01\nupdated: 2026-11-02\n---\n\nBody\n",
            encoding="utf-8")
        res = self.cli_result("lint")
        self.assertEqual(res.returncode, 1)
        out = res.stdout
        self.assertIn("confidence `certain` must be high, medium or low", out)
        self.assertIn("verified `maybe` must be true, false, yes, no or a YYYY-MM-DD date", out)
        self.assertIn("project/bad-values: source is present but empty", out)
        self.assertIn("supersedes target `missing-note` is not a known note", out)
        self.assertIn("supersedes `bad-supersedes` points to the note itself", out)
        self.assertIn("project/unclosed: front matter has no closing `---`", out)
        self.assertIn("project/malformed: front matter line 3 has no `key: value` colon", out)
        self.assertIn("front matter key `updated` is duplicated", out)
        self.assertNotIn("valid-date", out.split("schema problem")[0])
        self.assertIn("schema problem(s) found.", out)

    def test_lint_accepts_comma_separated_supersedes(self):
        note(self.knowledge, "old-a", "a", updated="2026-01-01")
        note(self.knowledge, "old-b", "b", updated="2026-01-02")
        note(self.knowledge, "new", "c", updated="2026-11-01",
             extra=["supersedes: old-a, old-b"])
        res = self.cli_result("lint")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("No schema problems.", res.stdout)

    def test_verify_checks_files_lines_and_urls(self):
        docs = self.project / "docs"
        docs.mkdir()
        (docs / "adr.md").write_text("line one\nline two\nline three\n", encoding="utf-8")
        note(self.knowledge, "good-file", "f", extra=["source: docs/adr.md"])
        note(self.knowledge, "good-line", "l", extra=["source: docs/adr.md:2"])
        note(self.knowledge, "good-abs", "a", extra=[f"source: {docs / 'adr.md'}"])
        note(self.knowledge, "good-url", "u", extra=["source: https://example.com/adr"])
        note(self.knowledge, "free-text", "t", extra=["source: PR #12"])
        note(self.knowledge, "no-source", "n")
        res = self.cli_result("verify", env_extra={"LORE_DB": str(self.project / "absent.db")})
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("6 notes, 5 with source: 4 ok, 1 skipped, 0 broken", res.stdout)
        self.assertIn("- project/good-file: source `docs/adr.md` — ok (file exists)", res.stdout)
        self.assertIn("- project/good-line: source `docs/adr.md:2` — ok (line 2 of 3)", res.stdout)
        self.assertIn(f"- project/good-abs: source `{docs / 'adr.md'}` — ok (file exists)", res.stdout)
        self.assertIn("- project/good-url: source `https://example.com/adr` — ok (URL syntax)", res.stdout)
        self.assertIn("- project/free-text: source `PR #12` — skipped", res.stdout)
        self.assertNotIn("no-source", res.stdout)

    def test_verify_reports_broken_sources_and_exits_1(self):
        docs = self.project / "docs"
        docs.mkdir()
        (docs / "adr.md").write_text("one\ntwo\n", encoding="utf-8")
        note(self.knowledge, "missing", "m", extra=["source: docs/missing.md"])
        note(self.knowledge, "out-of-range", "l", extra=["source: docs/adr.md:9"])
        note(self.knowledge, "bad-url", "u", extra=["source: https://"])
        note(self.knowledge, "ok-file", "k", extra=["source: docs/adr.md:1"])
        res = self.cli_result("verify", env_extra={"LORE_DB": str(self.project / "absent.db")})
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("4 with source: 1 ok, 0 skipped, 3 broken", res.stdout)
        self.assertIn("- project/missing: source `docs/missing.md` — broken "
                      "(file not found: docs/missing.md)", res.stdout)
        self.assertIn("- project/out-of-range: source `docs/adr.md:9` — broken "
                      "(line 9 out of range (file has 2 line(s)))", res.stdout)
        self.assertIn("- project/bad-url: source `https://` — broken (malformed URL)", res.stdout)
        self.assertIn("- project/ok-file: source `docs/adr.md:1` — ok (line 1 of 2)", res.stdout)

    def test_verify_lore_uri_skipped_without_a_local_db(self):
        note(self.knowledge, "lore-note", "l", extra=["source: lore://sess-42/7"])
        note(self.knowledge, "malformed", "b", extra=["source: lore://sess-42"])
        res = self.cli_result("verify", env_extra={"LORE_DB": str(self.project / "absent.db")})
        self.assertEqual(res.returncode, 1, res.stdout)  # only the malformed URI is broken
        self.assertIn("- project/lore-note: source `lore://sess-42/7` — skipped "
                      "(local lore db not present)", res.stdout)
        self.assertIn("- project/malformed: source `lore://sess-42` — broken "
                      "(malformed lore URI; expected lore://<session_id>/<chunk_id>)", res.stdout)

    def test_verify_lore_uri_against_temp_sqlite_db(self):
        db = self.project / "lore.db"
        conn = sqlite3.connect(str(db))
        conn.executescript(
            "CREATE TABLE sessions (id INTEGER PRIMARY KEY, session_id TEXT UNIQUE NOT NULL);"
            "CREATE TABLE chunks (id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL, "
            "content TEXT NOT NULL);"
            "INSERT INTO sessions (id, session_id) VALUES (1, 'sess-42');"
            "INSERT INTO chunks (id, session_id, content) VALUES (7, 1, 'hello');"
        )
        conn.commit()
        conn.close()
        note(self.knowledge, "found", "f", extra=["source: lore://sess-42/7"])
        note(self.knowledge, "missing-chunk", "m", extra=["source: lore://sess-42/99"])
        note(self.knowledge, "missing-session", "s", extra=["source: lore://other/7"])
        res = self.cli_result("verify", env_extra={"LORE_DB": str(db)})
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("3 with source: 1 ok, 0 skipped, 2 broken", res.stdout)
        self.assertIn("- project/found: source `lore://sess-42/7` — ok "
                      "(chunk 7 in session sess-42)", res.stdout)
        self.assertIn("- project/missing-chunk: source `lore://sess-42/99` — broken "
                      "(chunk 99 not found in session sess-42)", res.stdout)
        self.assertIn("- project/missing-session: source `lore://other/7` — broken "
                      "(chunk 7 not found in session other)", res.stdout)


if __name__ == "__main__":
    unittest.main()
