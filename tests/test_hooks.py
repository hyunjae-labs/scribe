"""Run the hooks the way Claude Code does (through run-hook.cmd), and the
scripts/scribe.py command line, in temp folders.

python3 -m unittest discover -s tests
"""
import itertools
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / "hooks"
sys.path.insert(0, str(HOOKS))
import _scribe_catalog as catalog  # noqa: E402
import _scribe_core as core  # noqa: E402


def run(hook, project, shared, stdin="{}", budget=None):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project), SCRIBE_SHARED_DIR=str(shared),
               SCRIBE_AUTO_NOTES="0")  # the in-session prompt; test_worker.py covers the default
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)  # whoever runs the tests
    if budget is not None:
        env["SCRIBE_CATALOG_BUDGET"] = str(budget)
    # The wrapper has no shebang (it is also a .cmd file); Claude Code's shell runs it as
    # a shell script, so run it with sh the same way.
    proc = subprocess.run(["/bin/sh", str(HOOKS / "run-hook.cmd"), hook], input=stdin, env=env,
                          capture_output=True, text=True, check=True)
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def units(text):
    """Characters as Claude Code counts them, like JavaScript."""
    return len(text.encode("utf-16-le")) // 2


def note(folder, stem, description="", updated="2026-10-29", extra=(), body="Body line."):
    folder.mkdir(parents=True, exist_ok=True)
    head = ["---", f"name: {stem}"]
    head += [f"description: {description}"] if description else []
    head += [f"updated: {updated}", *extra, "---", "", body]
    (folder / f"{stem}.md").write_text("\n".join(head), encoding="utf-8")


def zsh_note(folder):
    """The note as 0.4 wrote it on 2026-11-01: its front matter still has `triggers:`,
    `enforce:` and `fix:`, which 0.5 ignores."""
    note(folder, "zsh-is-the-mac-shell",
         "The Bash tool on a Mac runs zsh: `echo =====` fails with \"= not found\".",
         updated="2026-11-01",
         extra=["triggers:", "  Bash: 'echo\\s+='   # a word that starts with = after echo",
                "  Write|Edit:", "    - '(^|/)\\.env$'",
                "enforce: block", "fix: \"Quote it: echo '====='\""])


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def write_log(path, events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project, self.shared = base / "proj", base / "shared"
        self.knowledge = self.project / ".scribe" / "knowledge"
        self.project.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def context(self, hook="session-start", **kw):
        out = run(hook, self.project, self.shared, **kw)
        return out["hookSpecificOutput"]["additionalContext"] if out else ""

    def lists(self, **kw):
        """What the two hooks put in front of a session: the project's part and the shared one."""
        return self.context(**kw), self.context("session-start-shared", **kw)


class SupersedeHelper(unittest.TestCase):
    def note(self, stem, meta=None, name=None):
        return {"stem": stem, "name": name or stem, "meta": meta or {}}

    def test_targets_parse_single_list_and_brackets(self):
        self.assertEqual(core.supersedes_targets({"supersedes": "old"}), ["old"])
        self.assertEqual(core.supersedes_targets({"supersedes": "old, older"}), ["old", "older"])
        self.assertEqual(core.supersedes_targets({"supersedes": "[old, `older`]"}), ["old", "older"])
        self.assertEqual(core.supersedes_targets({"supersedes": "[\"old\", 'older']"}), ["old", "older"])
        self.assertEqual(core.supersedes_targets({}), [])
        self.assertEqual(core.supersedes_targets({"supersedes": " , "}), [])

    def test_chain_hides_targets_and_keeps_the_latest(self):
        notes = [self.note("v1"), self.note("v2", {"supersedes": "v1"}),
                 self.note("v3", {"supersedes": "v2"})]
        self.assertEqual(core.superseded(notes), {0, 1})

    def test_cycle_self_reference_and_unknown_target_hide_nothing(self):
        cycle = [self.note("a", {"supersedes": "b"}), self.note("b", {"supersedes": "a"})]
        self.assertEqual(core.superseded(cycle), set())
        self.assertEqual(core.superseded([self.note("a", {"supersedes": "a"})]), set())
        self.assertEqual(core.superseded([self.note("a", {"supersedes": "missing"})]), set())

    def test_target_may_be_a_note_name(self):
        notes = [self.note("old-file", name="old-decision"),
                 self.note("new", {"supersedes": "old-decision"})]
        self.assertEqual(core.superseded(notes), {0})

    def test_ambiguous_slug_hides_nothing(self):
        notes = [self.note("same"), self.note("same", name="other"),
                 self.note("new", {"supersedes": "same"})]
        self.assertEqual(core.superseded(notes), set())


class Clip(unittest.TestCase):
    def test_a_long_line_is_cut_inside_and_not_left_out(self):
        text = "# Map\n" + "key fact " * 200
        cut = catalog.clip(text, 500)
        self.assertGreater(units(cut), 450)
        self.assertLessEqual(units(cut), 500)
        self.assertEqual(catalog.clip("one\ntwo\nthree\n" + "x" * 9, 16), "one\ntwo\nthree\n…")  # else at a line end
        self.assertEqual(catalog.clip("a\n" + "😀" * 20, 12), "a\n" + "😀" * 4 + "\n…")  # no half of a pair


class SessionStartLists(Folders):
    HOW_TO = "Open a note with Read"

    def clear(self):
        for folder in (self.project / ".scribe", self.shared):
            shutil.rmtree(folder, ignore_errors=True)

    def test_each_output_has_its_own_notes_and_says_where_they_are(self):
        note(self.shared, "zsh-traps", "zsh is the Mac shell")
        note(self.knowledge, "deploy-gate", "deploy only through the gate")
        project, shared = self.lists()
        self.assertIn("this project: `.scribe/knowledge/<name>.md` (1)\n", project)
        self.assertIn("\n- deploy-gate: deploy only through the gate", project)
        self.assertNotIn("zsh-traps", project)
        self.assertIn(f"shared by all projects: `{self.shared}/<name>.md` (1)\n", shared)
        self.assertIn("\n- zsh-traps: zsh is the Mac shell", shared)
        self.assertNotIn("deploy-gate", shared)

    def test_the_projects_titles_show_however_many_shared_notes_there_are(self):
        for i in range(600):
            note(self.shared, f"shared-note-of-usual-length-{i:03d}", "s" * 120, updated=f"2026-{i // 60 + 1:02d}-01")
        for i in range(40):
            note(self.knowledge, f"project-{i:02d}", "p" * 120)
        project, shared = self.lists()
        self.assertEqual([i for i in range(40) if f"\n- project-{i:02d}: ppp" not in project], [])
        self.assertIn("shared-note-of-usual-length-599", shared)
        self.assertNotIn("shared-note-of-usual-length-000", shared)

    def test_the_instructions_come_once(self):
        """With the project's list or map, else with the shared list."""
        for has_note, has_map, has_shared in itertools.product((True, False), repeat=3):
            self.clear()
            if has_note:
                note(self.knowledge, "local", "x")
            if has_map:
                self.knowledge.mkdir(parents=True, exist_ok=True)
                (self.knowledge / "MAP.md").write_text("- a key fact\n", encoding="utf-8")
            if has_shared:
                note(self.shared, "everywhere", "y")
            project, shared = self.lists()
            here = has_note or has_map
            self.assertEqual((project.count(self.HOW_TO), shared.count(self.HOW_TO)),
                             (int(here), int(has_shared and not here)), (has_note, has_map, has_shared))
            self.assertEqual((bool(project), bool(shared)), (here, has_shared))

    def test_lore_is_named_only_where_it_is(self):
        note(self.knowledge, "deploy-gate", "deploy only through the gate")
        db = self.project / "lore.db"
        for there in (False, True):
            if there:
                db.write_bytes(b"")
            with mock.patch.dict(os.environ, LORE_DB=str(db)):
                text = self.context()
            self.assertEqual((text.count("lore"), text.count(catalog.LORE)), (int(there), int(there)))

    def test_no_output_is_longer_than_claude_code_shows(self):
        rng = random.Random(10)

        def words(letters, most):
            return "".join(rng.choice(letters) for _ in range(rng.randrange(1, most)))

        for _ in range(5):
            self.clear()
            for folder, most in ((self.shared, 700), (self.knowledge, 300)):
                for i in range(rng.randrange(most)):
                    note(folder, "%d-%s" % (i, words("ab-\uac00\U0001f600", 45)), words("word \uac00\U0001f600", 300))
            self.knowledge.mkdir(parents=True, exist_ok=True)
            (self.knowledge / "MAP.md").write_text(words("fact \n\U0001f600", 5000), encoding="utf-8")
            (self.project / ".scribe" / "decisions.json").write_text(json.dumps([
                {"id": i, "state": "open", "record": "shared/x", "why": words("why \U0001f600", 500),
                 "edits": [{"old": words("old \U0001f600", 500), "new": "new"}] * rng.randrange(1, 40)}
                for i in range(1, 10)]), encoding="utf-8")
            for budget in (None, 10 ** 6, rng.randrange(9500)):
                for text in self.lists(budget=budget):
                    self.assertLessEqual(units(text), min(9500, budget or 9500))

    def test_long_changes_that_wait_leave_the_titles_their_room(self):
        for i in range(40):
            note(self.knowledge, f"local-{i:02d}", "x")
        (self.project / ".scribe" / "decisions.json").write_text(json.dumps([
            {"id": i, "state": "open", "record": "shared/x", "edits": [{"old": "o" * 200, "new": "n" * 200}] * 30}
            for i in range(1, 4)]), encoding="utf-8")
        text = self.context()
        self.assertEqual(text.count("\n- local-"), 40)
        self.assertIn("scribe: 1 record left as it is", text)

    def test_the_limit_can_be_lowered_but_not_raised(self):
        for i in range(600):
            note(self.shared, f"note-{i:03d}", "z" * 150)
        for budget, limit in ((None, 9500), (50000, 9500), (3000, 3000)):
            length = units(self.context("session-start-shared", budget=budget))
            self.assertTrue(limit - 100 < length <= limit, (budget, length))
        for budget in (0, -5):
            self.assertEqual(self.context("session-start-shared", budget=budget), "")

    def test_a_title_comes_before_the_description_of_another(self):
        from _scribe_catalog import note_lines
        notes = [{"stem": f"note-{i}", "desc": "d" * 200} for i in range(100, 200)]  # newest first
        for width in (150, 100, 60):
            line = "\n- note-100: " + "d" * (width - 1) + "\u2026"
            for spare in (0, 99):  # not enough for one more character everywhere
                self.assertEqual(note_lines(notes, 100 * len(line) + spare)[-1], line[1:].replace("100", "199"))
        some = note_lines(notes, 100 * len("\n- note-100") + 5 * 62 + 61)
        self.assertEqual([line.partition(":")[0] for line in some], ["- " + n["stem"] for n in notes])
        self.assertEqual([len(line) > 20 for line in some], [True] * 5 + [False] * 95)
        fewer = note_lines(notes, 600)
        self.assertLessEqual(len("\n".join(fewer)) + 1, 600)
        self.assertEqual(fewer[:-1], ["- " + n["stem"] for n in notes[:len(fewer) - 1]])
        self.assertIn(f"{101 - len(fewer)} older notes not listed", fewer[-1])
        self.assertIn("/scribe-search", fewer[-1])

    def test_newest_first(self):
        note(self.shared, "old", "old", updated="2026-01-01")
        note(self.shared, "new", "new", updated="2026-10-29")
        text = self.context("session-start-shared")
        self.assertLess(text.index("- new"), text.index("- old"))

    def test_no_output_without_notes_and_counter_reset(self):
        self.assertEqual(self.context("session-start-shared"), "")
        self.assertFalse(self.shared.exists() or (self.project / ".scribe").exists())  # it only reads
        legacy = self.project / ".scribe" / "turn_count"
        legacy.parent.mkdir(parents=True, exist_ok=True)
        legacy.write_text("7")
        start = '{"session_id": "s-1", "source": "startup"}'
        self.assertIsNone(run("session-start", self.project, self.shared, stdin=start))
        state = json.loads((self.project / ".scribe" / "turns" / "s-1.json").read_text())
        self.assertEqual(state, {"count": 0, "review_next": False})
        self.assertFalse(legacy.exists())  # the shared counter of 0.5.0 is gone
        self.assertTrue(self.shared.is_dir())

    def test_a_note_is_listed_by_the_name_of_its_file(self):
        note(self.knowledge, "deploy-gate", "before a release")
        (self.knowledge / "deploy-gate.md").rename(self.knowledge / "deploy_gate_2026.md")
        self.assertIn("\n- deploy_gate_2026: before a release", self.context())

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
        self.assertIn("- a: Title only", text)
        self.assertIn("- b: folded text", text)
        self.assertIn("- c: Heading only", text)
        self.assertNotIn("- INDEX", text)
        self.assertNotIn("- log", text)
        self.assertIn("/scribe-search", text)
        self.assertIn("`updated:`", text)

    def test_description_quoting(self):
        """A description that starts with a quote but goes on stays whole; a quoted one loses
        its quotes, and a comment after them."""
        self.shared.mkdir()
        (self.shared / "q.md").write_text(
            '---\nname: q\ndescription: "Fix the build" is a recurring ask\n---\nBody', encoding="utf-8")
        (self.shared / "r.md").write_text(
            "---\nname: r\ndescription: 'it''s quoted'   # comment\n---\nBody", encoding="utf-8")
        text = self.context("session-start-shared")
        self.assertIn('- q: "Fix the build" is a recurring ask', text)
        self.assertIn("- r: it's quoted", text)

    def test_old_trigger_lines_are_ignored(self):
        """A note from 0.4 lists by its description; its `triggers:` block, even a pattern that
        does not compile, adds no line, and a key after the block still reads."""
        zsh_note(self.shared)
        note(self.knowledge, "broken", updated="2026-10-30",
             extra=["triggers:", "  Bash: 'echo ('", "enforce: warn", "description: still read"])
        project, shared = self.lists()
        self.assertIn('- zsh-is-the-mac-shell: The Bash tool on a Mac runs zsh: `echo =====` fails '
                      'with "= not found".', shared)
        self.assertIn("- broken: still read", project)
        for word in ("trigger", "enforce", "block", "Quote it", "skipped", "["):
            self.assertNotIn(word, project + shared)
        self.assertFalse((self.project / ".scribe" / "triggers.json").exists())

    def test_superseded_notes_are_hidden_with_a_count(self):
        note(self.knowledge, "old-rule", "old rule", updated="2026-01-01")
        note(self.knowledge, "new-rule", "new rule", updated="2026-11-01",
             extra=["supersedes: old-rule, old-way"])
        note(self.knowledge, "other", "still current", updated="2026-10-01")
        note(self.shared, "old-way", "replaced by a note of the project")
        note(self.shared, "plain", "x")
        note(self.shared, "plain-too", "y")
        project, shared = self.lists()
        self.assertIn("- new-rule: new rule", project)
        self.assertIn("- other: still current", project)
        self.assertNotIn("old-rule", project)
        self.assertNotIn("old-way", shared)
        for text in (project, shared):
            self.assertIn("1 superseded note omitted", text)
            self.assertIn("--include-superseded", text)

    def test_a_note_of_the_other_scope_with_the_same_file_name_stays(self):
        (self.knowledge).mkdir(parents=True)
        (self.knowledge / "foo.md").write_text("---\nname: foo-p\ndescription: old way\n---\nB.\n", encoding="utf-8")
        note(self.shared, "foo", "another topic")
        note(self.knowledge, "bar", "new way", extra=["supersedes: foo-p"])
        project, shared = self.lists()
        self.assertNotIn("old way", project)
        self.assertIn("- foo: another topic", shared)
        found = subprocess.run([sys.executable, str(ROOT / "scripts" / "scribe.py"), "--project", str(self.project),
                                "search", "another", "way"], capture_output=True, text=True, check=True,
                               env=dict(os.environ, SCRIBE_SHARED_DIR=str(self.shared))).stdout
        self.assertIn("another topic", found)
        self.assertNotIn("old way", found)

    def test_a_byte_order_mark_hides_nothing(self):
        note(self.knowledge, "old", "the old one")
        note(self.knowledge, "bom", "when X matters", extra=["supersedes: old"])
        path = self.knowledge / "bom.md"
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
        text = self.context()
        self.assertIn("- bom: when X matters", text)
        self.assertNotIn("the old one", text)

    def test_supersedes_chain_hides_history_and_cycle_hides_nothing(self):
        note(self.knowledge, "v1", "one", updated="2026-01-01")
        note(self.knowledge, "v2", "two", updated="2026-02-01", extra=["supersedes: v1"])
        note(self.knowledge, "v3", "three", updated="2026-03-01", extra=["supersedes: v2"])
        note(self.shared, "loop-a", "a", extra=["supersedes: loop-b"])
        note(self.shared, "loop-b", "b", extra=["supersedes: loop-a"])
        project, shared = self.lists()
        self.assertIn("- v3: three", project)
        self.assertNotIn("- v2", project)
        self.assertNotIn("- v1", project)
        self.assertIn("2 superseded notes omitted", project)
        self.assertIn("- loop-a: a", shared)
        self.assertIn("- loop-b: b", shared)
        self.assertNotIn("superseded", shared)


class SessionStartMap(Folders):
    MAP = ("---\nname: map\nupdated: 2026-11-01\n---\n\n## Key facts\n- Ships only with `make release`\n\n"
           "## Situation \u2192 search words \u2192 record\n- choosing a library \u2192 `library|framework` \u2192 docs/decisions/\n")

    def test_project_map_comes_first(self):
        note(self.shared, "zsh-traps", "zsh is the Mac shell")
        note(self.knowledge, "deploy-gate", "deploy only through the gate")
        (self.knowledge / "MAP.md").write_text(self.MAP, encoding="utf-8")
        text, shared = self.lists()
        self.assertTrue(text.startswith("## scribe project map (`.scribe/knowledge/MAP.md`)\n## Key facts"))
        self.assertIn("- choosing a library \u2192 `library|framework` \u2192 docs/decisions/", text)
        self.assertLess(text.index("Key facts"), text.index("- deploy-gate"))
        self.assertNotIn("name: map", text)
        self.assertNotIn("- map", text)  # the map is not listed as a note
        self.assertNotIn("Key facts", shared)

    def test_long_map_is_cut_and_everything_fits(self):
        self.knowledge.mkdir(parents=True)
        lines = "\n".join(f"- situation {i} \u2192 `word{i}` \u2192 note-{i}" for i in range(300))
        (self.knowledge / "MAP.md").write_text(f"---\nname: map\n---\n{lines}\n", encoding="utf-8")
        for i in range(40):
            note(self.knowledge, f"local-note-{i:02d}", "z" * 120)
        text = self.context()
        self.assertIn("\u2026 (cut; read `.scribe/knowledge/MAP.md` for the rest)", text)
        self.assertLess(text.index("(cut;"), 1500)
        self.assertNotIn("situation 299", text)
        self.assertEqual(text.count("\n- local-note-"), 40)


class OlderVersions(Folders):
    def test_their_logs_of_reads_are_ignored_and_left_alone(self):
        note(self.shared, "old-but-read", "a", updated="2026-01-01")
        note(self.shared, "newest", "b", updated="2026-10-30")
        note(self.knowledge, "local", "c")
        plain = self.lists()
        logs = (self.shared / ".hits.jsonl", self.project / ".scribe" / "hits.jsonl")
        self.assertFalse(any(log.exists() for log in logs))  # none is started any more
        now = time.time()
        for log in logs:
            write_log(log, [{"t": iso(now - 400 * 86400), "kind": "start"}]
                      + [{"t": iso(now - 60), "note": "old-but-read", "kind": "read"}] * 9)
        before = [log.read_bytes() for log in logs]
        self.assertEqual(self.lists(), plain)
        self.assertEqual([log.read_bytes() for log in logs], before)


class HookWiring(unittest.TestCase):
    def test_every_hook_in_hooks_json_leads_to_a_file(self):
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        names = sorted(h["command"].split()[-1] for entries in hooks.values() for entry in entries for h in entry["hooks"])
        windows, unix = (HOOKS / "run-hook.cmd").read_text(encoding="utf-8").split("\nCMDBLOCK\n")
        for half, line in ((windows, r'^if "%SCRIPT%"=="([\w-]+)" +set "PY_FILE=(\w+\.py)"$'),
                           (unix, r'^  ([\w-]+)\) +exec python3 "\$\{SCRIPT_DIR\}/(\w+\.py)" ;;$')):
            known = dict(re.findall(line, half, re.M))
            self.assertEqual(sorted(known), names)
            for script in known.values():
                self.assertTrue((HOOKS / script).is_file(), script)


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

    def test_a_map_line_names_only_the_whole_note(self):
        note(self.knowledge, "deploy", "something else")
        note(self.knowledge, "deploy-ec2", "steps")
        (self.knowledge / "MAP.md").write_text("- see deploy-ec2를 release\n", encoding="utf-8")
        out = self.cli("search", "release")
        self.assertIn("Top 1 of 1", out)
        self.assertIn("1. deploy-ec2 ", out)

    def test_search_reads_extra_record_folders(self):
        docs = self.project / "docs" / "decisions"
        note(docs, "why-postgres", "we chose postgres over mysql")
        self.assertIn("1. why-postgres — docs", self.cli("search", "--dir", "docs", "postgres"))

    def test_search_finds_a_project_note_in_a_subfolder(self):
        note(self.knowledge / "billing", "invoice-rounding", "round each line, not the total")
        self.assertIn("1. invoice-rounding — .scribe/knowledge", self.cli("search", "rounding"))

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

    def test_lint_names_a_note_that_cannot_be_read(self):
        note(self.knowledge, "good", "g")
        (self.knowledge / "cp949.md").write_bytes("---\nname: cp949\n---\n한국어\n".encode("cp949"))
        res = self.cli_result("lint")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("- project/cp949: cannot be read (it is not UTF-8)", res.stdout)
        self.assertIn("1 schema problem(s)", res.stdout)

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

    def test_verify_reads_ranges_columns_and_anchors(self):
        (self.project / "a.py").write_text("1\n2\n3\n", encoding="utf-8")
        (self.project / "c#.md").write_text("1\n", encoding="utf-8")
        for name, source in (("range", "./a.py:1-3"), ("column", "./a.py:2:14"), ("anchor", "./a.py#main"),
                             ("sharp", "./c#.md"), ("na", "N/A"), ("beyond", "./a.py:2-9"),
                             ("backwards", "./a.py:3-1"), ("gone", "./b.py#main")):
            note(self.knowledge, name, "d", extra=["source: " + source])
        out = self.cli_result("verify").stdout
        for line in ("range: source `./a.py:1-3` — ok (lines 1-3 of 3)", "column: source `./a.py:2:14` — ok (line 2 of 3)",
                     "anchor: source `./a.py#main` — ok (file exists)", "sharp: source `./c#.md` — ok (file exists)",
                     "na: source `N/A` — skipped", "beyond: source `./a.py:2-9` — broken (lines 2-9 out of range",
                     "backwards: source `./a.py:3-1` — broken", "gone: source `./b.py#main` — broken (file not found: ./b.py)"):
            self.assertIn("- project/" + line, out)

    def test_verify_does_not_guess_the_project_of_a_shared_note(self):
        note(self.shared, "relative", "r", extra=["source: scripts/x.py"])
        note(self.shared, "words", "w", extra=["source: PR #12"])
        res = self.cli_result("verify")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("- shared/relative: source `scripts/x.py` — skipped (a relative path", res.stdout)
        self.assertIn("0 ok, 2 skipped, 0 broken", res.stdout)
        note(self.shared, "absolute", "a", extra=[f"source: {self.project / 'gone.py'}"])
        self.assertEqual(self.cli_result("verify").returncode, 1)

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
