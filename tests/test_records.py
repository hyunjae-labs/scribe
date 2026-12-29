"""Tests for where the background worker writes: notes, the project's auto memory, and
the changes that wait for the user. Deterministic: the model's answer is a mock.

python3 -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import test_worker as base  # also puts hooks/ on sys.path

import _scribe_core as core
import _scribe_curator as curator
import _scribe_records as records
import _scribe_worker as worker


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *map(str, args)],
                   check=True, capture_output=True)


class RecordsBase(base.WorkerBase):
    def setUp(self):
        super().setUp()
        self.shared.mkdir()
        env = mock.patch.dict(os.environ, {"SCRIBE_SHARED_DIR": str(self.shared), "SCRIBE_AUTO_NOTES": "1"})
        env.start()
        self.addCleanup(env.stop)
        self.note = self.shared / "deploy-steps.md"
        self.note.write_text(
            "---\nname: deploy-steps\ndescription: deploy steps of the release script\nupdated: 2026-01-01\n"
            "verified: true\n---\n\nRun the release script with --fast.\n\n"
            "Do not deploy on Friday.\n\n"
            "Ask before a rollback (user, 2026-01-02: \"tell me before you roll back\").\n", encoding="utf-8")

    def memory(self):
        """An auto memory folder with one entry, where Claude Code keeps it."""
        folder = self.base / "config" / "projects" / records._folder_name(os.path.realpath(self.project)) / "memory"
        folder.mkdir(parents=True)
        (folder / "MEMORY.md").write_text("# Memory Index\n\n- [Short answers](short-answers.md) — answer first\n",
                                          encoding="utf-8")
        (folder / "short-answers.md").write_text(
            "---\nname: short-answers\ndescription: answer first\nmetadata:\n  type: feedback\n---\n\n"
            "Put the answer in the first line.\n\n**Why:** The report is read on a phone.\n", encoding="utf-8")
        return folder

    def decided(self, cands, decisions):
        """The counts after the curator decided on ``cands``; ``self.prompt`` is what it saw."""
        self.pend(*cands)
        counts = self.curate(decisions)
        self.prompt = self.prompts[0][0]
        return counts

    def decide(self, *args):
        return subprocess.run([sys.executable, str(base.SCRIPTS / "scribe.py"), "--project", str(self.project),
                               "decide", *args], capture_output=True, text=True)


class MemoryFolder(RecordsBase):
    def make(self, path):
        folder = self.base / "config" / "projects" / records._folder_name(os.path.realpath(path)) / "memory"
        folder.mkdir(parents=True)
        return str(folder)

    def test_name_of_the_folder(self):
        self.assertEqual(records._folder_name("/Users/a.b/My_proj 2"), "-Users-a-b-My-proj-2")
        self.assertEqual(records._folder_name("/일/😀"), "-----")  # one per UTF-16 unit

    def test_worktrees_and_subfolders_share_the_memory_of_the_main_checkout(self):
        self.assertEqual(records.memory_dir(self.project), "")  # nothing would read it
        git("init", "-q", self.project)
        git("-C", self.project, "commit", "-q", "--allow-empty", "-m", "x")
        git("-C", self.project, "worktree", "add", "-q", self.base / "tree")
        (self.project / "sub").mkdir()
        folder = self.make(self.project)
        for place in (self.project, self.project / "sub", self.base / "tree"):
            self.assertEqual(records.memory_dir(place), folder, place)

    def test_switched_off_or_moved(self):
        folder = self.make(self.project)
        self.assertEqual(records.memory_dir(self.project), folder)  # outside git: the folder itself
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}):
            self.assertEqual(records.memory_dir(self.project), "")
        moved = self.base / "moved"
        moved.mkdir()
        user = self.base / "config" / "settings.json"
        user.write_text(json.dumps({"autoMemoryDirectory": str(moved)}), encoding="utf-8")
        self.assertEqual(records.memory_dir(self.project), str(moved))
        user.write_text(json.dumps({"autoMemoryDirectory": "moved"}), encoding="utf-8")  # Claude Code wants a full path
        self.assertEqual(records.memory_dir(self.project), folder)
        user.write_text(json.dumps({"autoMemoryDirectory": str(moved)}), encoding="utf-8")
        # a repository cannot point the worker at a folder that is not a memory
        own = self.project / ".claude" / "settings.json"
        own.parent.mkdir()
        other = self.base / "other"
        other.mkdir()
        own.write_text(json.dumps({"autoMemoryDirectory": str(other)}), encoding="utf-8")
        self.assertEqual(records.memory_dir(self.project), str(moved))
        (other / "MEMORY.md").write_text("", encoding="utf-8")
        self.assertEqual(records.memory_dir(self.project), str(other))
        own.write_text(json.dumps({"autoMemoryEnabled": False}), encoding="utf-8")
        self.assertEqual(records.memory_dir(self.project), "")


class EditRecord(RecordsBase):
    def edit(self, *edits, **kw):
        return records.edit_record(str(self.note), str(self.base / "history"),
                                   [{"old": o, "new": n} for o, n in edits], **kw)

    def test_replaces_the_text_and_keeps_the_original(self):
        before = self.note.read_text(encoding="utf-8")
        copy = self.edit(("Run the release\n script with --fast.", "Run the release script."), add="It takes a minute.",
                         fields={"updated": "2026-02-03", "verified": "false"})
        self.assertEqual(Path(copy).read_text(encoding="utf-8"), before)
        text = self.note.read_text(encoding="utf-8")
        self.assertNotIn("--fast", text)
        self.assertIn("\nRun the release script.\n\nDo not deploy on Friday.\n", text)
        self.assertTrue(text.endswith("\n\nIt takes a minute.\n"))
        self.assertIn("\nupdated: 2026-02-03\nverified: false\n---\n", text)
        self.edit(("It takes a minute.", ""))  # a whole line goes with its break
        self.assertNotIn("minute", self.note.read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.base / "history").iterdir())), 2)

    def test_refuses_what_does_not_fit_and_leaves_rules_to_the_user(self):
        before = self.note.read_text(encoding="utf-8")
        for edits, kw in (((("not in the note", "x"),), {}), ((("before", "x"),), {}), ((), {}),
                          ((("--fast", "--token=abcdef123456"),), {})):
            with self.assertRaises(ValueError, msg=edits):
                self.edit(*edits, **kw)
        for old, new in (("Do not deploy on Friday.", "Deploy on any day."),
                         ("tell me before you roll back", "roll back at will"),
                         (before.partition("---\n\n")[2].strip(), "Short.")):
            with self.assertRaises(records.NeedsUser, msg=old):
                self.edit((old, new))
        self.assertEqual(self.note.read_text(encoding="utf-8"), before)
        self.assertFalse((self.base / "history").exists())
        self.edit(("Do not deploy on Friday.", "Deploy on any day."), agreed=True)
        self.assertIn("Deploy on any day.", self.note.read_text(encoding="utf-8"))

    def test_protected_lines(self):
        for line in ("Never push to main.", "- **Do not** retry.", "You must not log it.", "배포 전에는 지우지 말 것",
                     "main 에 바로 올리지 않는다 (원문: \"올리지 마 바로\")", "禁止直接推送", "You should never retry.",
                     "- [ ] Never retry", "| push to main | never |", "Ask first, and never retry.", "- Avoid retries.",
                     "Please don't retry.", "로그는 지우지 마라.", "금요일에는 배포하면 안 된다.", "ログを消すな。", "切勿删除日志。",
                     "Niemals am Freitag deployen.", "**Avoid** retries.", "## Niemals", "절대 재시도하지 않는다.", "Reports stay short (user, 2026-02-03: \"shorter\")",
                     "보고는 짧게 (user, 2026-02-03: \"짧게\")", "> user: keep the reports short",
                     "Short reports (user: 'it's too long, cut it')", "Kurze Berichte (Nutzer: \"kürzer bitte\")"):
            self.assertTrue(records.is_protected(line), line)
        for line in ("The flag \"--fast\" skips the checks.", "It never returned an error.", "2026-02-03: measured 3 s.",
                     "이 파일은 더 읽히지 않는다.", "It was built but never used.", "새옹지마", "The user can't log in.",
                     "Sort the rows to avoid a deadlock.", "Pass --never-fail in CI.", "이 옵션은 절대 경로를 받는다.",
                     "절대경로로 적는다.", "화면 안 됨", "絶対パスを指定する。", "エラーが出ないことは確認済み。", "不得不重启服务。"):
            self.assertFalse(records.is_protected(line), line)

    def test_a_rule_stays_in_its_place_with_all_of_its_lines(self):
        for body, old, new in (
                ("Never run the migration\non a weekday.\n", "on a weekday", "on a Sunday"),
                ("Ask first (user, 2026-01-02: \"tell me\nbefore you roll back\").\n", "before you roll back", "never mind"),
                ("## Staging\n\nNever restart.\n\n## Production\n\nNever restart.\n",
                 "## Production\n\nNever restart.", "## Production\n\nRestart freely."),
                ("## Staging\n\nRestart freely.\n\n## Production\n\nNever restart.\n",
                 "Restart freely.\n\n## Production\n\nNever restart.", "Never restart.\n\n## Production\n\nRestart freely."),
                ("Never:\n\n- deploy on Friday\n- delete the backups\n", "on Friday", "at night"),
                ("- Never:\n  - deploy on Friday\n  - delete the backups\n- Always:\n  - ask\n", "delete the backups\n- Always:\n  - ask",
                 "ask\n- Always:\n  - delete the backups"),
                ("Never:\n\n- deploy on Friday\n\n  since nobody is there\n\n- delete the backups\n", "the backups", "old logs"),
                ("## Do not\n\nDeploy on Friday.\n", "Friday", "Sunday"),
                ("## Do not\n\n### Production\n\nDeploy on Friday.\n", "Friday", "Sunday"),
                ("Never pass\n--force to git.\n", "--force", "--safe"),
                ("Never run\n`make clean` on the server.\n", "make clean", "ls"),
                ("> Never push\n> to the main branch.\n", "main", "dev"),
                ("Never pass:\n--force\n", "--force", "--safe"),
                ("Never:\n- deploy on Friday:\n  - to production\n", "to production", "to staging"),
                ("```x``` is old.\n\n## Avoid\n\nDeploy on Friday.\n", "Friday", "Sunday"),
                ("Short reports (user, 2026-01-02: \"Too long.\nAnswer at the top.\")\n", "at the top", "at the end")):
            with self.assertRaises(records.NeedsUser, msg=body):
                records._edited(body, [{"old": old, "new": new}], "")  # it fits
                self.note.write_text(body, encoding="utf-8")
                self.edit((old, new))
        self.edit(("at the top", "at the end"), agreed=True)

    def test_what_stands_around_a_rule_can_change(self):
        self.note.write_text("It takes ten minutes.\n- Never skip the checks.\n- It logs to a file.\n", encoding="utf-8")
        self.edit(("ten minutes", "one minute"), ("a file", "stdout"))
        self.assertEqual(self.note.read_text(encoding="utf-8"),
                         "It takes one minute.\n- Never skip the checks.\n- It logs to stdout.\n")

    def test_edits_are_placed_by_the_original_text(self):
        edited = lambda body, *edits, **kw: records._edited(body, [{"old": o, "new": n} for o, n in edits], "", **kw)
        self.assertEqual(edited("one two three\n", ("three", "one"), ("one", "three")), "three two one\n")
        self.assertEqual(edited("a:\n    code\n", ("    code", "    more\n      deep")), "a:\n    more\n      deep\n")
        for body, edits in (("one two three\n", [("one two", "x"), ("two three", "y")]),  # two edits of one word
                            ("| a |\n\n| a |\n| a |\n", [("a |\n| a", "b")])):  # fits in two places that overlap
            with self.assertRaises(ValueError, msg=body):
                edited(body, *edits)
        said = ("one line please", "2026-02-03")
        self.assertEqual(edited("Reports are long. They end with a list.\nMore.\n", ("long", "one line"), ("More.", ""), words=said),
                         "Reports are one line. They end with a list. (user, 2026-02-03: \"one line please\")\n")
        behind = " (user, 2026-02-03: \"one line please\")"
        self.assertEqual(edited("Never use HTML.\n", ("Never use HTML.", "Never use HTML.\nUse plain text."), words=said),
                         "Never use HTML.\nUse plain text.%s\n" % behind)  # not behind the rule that was there
        self.assertEqual(edited("Reports: long\n", ("long", "one line please"), words=said),
                         "Reports: one line please%s\n" % behind)
        self.assertEqual(edited("| Reports | long |\n", ("long", "short"), words=said),
                         "| Reports | short |\n\n%s\n" % behind.strip())
        self.assertEqual(records._edited("One.\n", [], "```bash\nmake\n```", said),
                         "One.\n\n```bash\nmake\n```\n\n%s\n" % behind.strip())

    def test_the_file_keeps_its_form(self):
        self.note.write_bytes(b"---\r\nname: x\r\ndescription : >\r\n  first\r\n\r\n  second\r\nupdated: 2026-01-01\r\n---\r\n\r\n"
                              b"One.\r\nTwo.\r\n")
        self.edit(("Two.", "Three."), fields={"description": "new"})
        self.assertEqual(self.note.read_bytes(), b"---\r\nname: x\r\ndescription: new\r\nupdated: 2026-01-01\r\n---\r\n\r\n"
                                                 b"One.\r\nThree.\r\n")

    def test_most_of_a_long_record_goes_only_with_the_users_yes(self):
        words = " ".join("word%d" % i for i in range(200))
        self.note.write_text(words + "\n", encoding="utf-8")
        with self.assertRaises(records.NeedsUser):
            self.edit((words, words.replace("word", "other")))  # as long as before, but nothing is left of it
        self.edit((words[:300], "short"))
        lines = "\n".join("%d行目には長い説明があり、空白はない。" % i for i in range(30))  # no spaces between words
        self.note.write_text(lines + "\n", encoding="utf-8")
        with self.assertRaises(records.NeedsUser):
            self.edit((lines[:400], "短い"))

    def test_an_instruction_file_is_no_record(self):
        rules = self.project / "CLAUDE.md"
        rules.write_text("Rules.\n", encoding="utf-8")
        link = self.shared / "rules.md"
        try:
            link.symlink_to(rules)
        except OSError:
            self.skipTest("no symlinks here")
        with self.assertRaises(ValueError):
            records.edit_record(str(link), str(self.base / "history"), [], add="More.", agreed=True)
        self.assertEqual(rules.read_text(encoding="utf-8"), "Rules.\n")

    def test_the_users_words_are_checked_for_a_credential_too(self):
        before = self.note.read_text(encoding="utf-8")
        with self.assertRaises(ValueError):
            self.edit(add="Log in with the saved account.", words=("use password: hunter2hunter2 to log in", "2026-12-01"))
        self.assertEqual(self.note.read_text(encoding="utf-8"), before)
        self.edit(add="Log in with the saved account.", words=("use the saved password", "2026-12-01"))
        self.assertIn('(user, 2026-12-01: "use the saved password")', self.note.read_text(encoding="utf-8"))

    def test_new_text_does_not_come_to_stand_under_a_ban(self):
        fact = "Run the smoke test after each deploy."
        for body, add in (("Deploy.\n\n## Never do this\n\n- push on Friday\n", fact),
                          ("Deploy.\n\n## Never do this\n", fact),
                          ("Never:\n\n- push on Friday\n", "- " + fact)):
            self.note.write_text(body, encoding="utf-8")
            with self.assertRaises(records.NeedsUser, msg=body) as asked:
                self.edit(add=add)
            self.assertIn("new text would stand under it", asked.exception.rules[0])
            self.assertEqual(self.note.read_text(encoding="utf-8"), body)
        self.note.write_text("Never:\n\n- push on Friday\n- delete the backups\n", encoding="utf-8")
        with self.assertRaises(records.NeedsUser):  # also by an edit that keeps the old items
            self.edit(("- push on Friday", "- push on Friday\n- " + fact))
        for body, add in (("## Never do this\n\n- push on Friday\n\n## Steps\n\nDeploy.\n", fact),
                          ("Never:\n\n- push on Friday\n", fact),  # the list has ended
                          ("Deploy.\n", "Never:\n\n- push on Friday"),  # a ban of its own
                          ("## Never do this\n\n- push on Friday\n", "## Steps\n\n" + fact)):
            self.note.write_text(body, encoding="utf-8")
            self.edit(add=add)
            self.assertIn(add, self.note.read_text(encoding="utf-8"))

    def test_an_index_that_cannot_be_read_does_not_repeat_the_edit(self):
        folder = self.memory()
        (folder / "MEMORY.md").write_bytes(b"- [Short answers](short-answers.md) \xff\n")
        copy = records.edit_record(str(folder / "short-answers.md"), str(self.base / "history"), [], add="New fact.",
                                   fields={"description": "answers"}, project=str(self.project))
        self.assertTrue(copy)
        self.assertEqual((folder / "short-answers.md").read_text(encoding="utf-8").count("New fact."), 1)
        self.assertIn("index line of short-answers.md was not changed", self.log())

    def test_a_byte_order_mark_stays_and_hides_no_field(self):
        self.note.write_bytes(b"\xef\xbb\xbf---\nname: x\nupdated: 2026-01-01\n---\n\nOne.\n")
        self.edit(("One.", "Two."), fields={"updated": "2026-02-03"})
        self.assertEqual(self.note.read_bytes(), b"\xef\xbb\xbf---\nname: x\nupdated: 2026-02-03\n---\n\nTwo.\n")

    def test_credentials(self):
        for text in ("export GITHUB_TOKEN=abcdef1234567890", "DB_PASSWORD=hunter2secret", "client_secret: 8a7b6c5d4e3f",
                     "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI", "Authorization: Bearer abcdef1234567890abcd",
                     "postgres://app:s3cretpw@db.example.com/app", "glpat-abcdefghij1234567890",
                     "password: default-Xy12", '"api_key": "abcd1234efgh5678"', '"password": "hunter2hunter2"',
                     "{'token': 'abcd1234efgh'}", "`password`: `hunter2hunter2`", "`token` = abcd1234efgh",
                     '{"password":"correcthorse"}', '"비밀번호": "hunter2hunter2"'):
            self.assertTrue(records.SECRET.search(text), text)
        for text in ("max_tokens: 100000", "TOKEN=$GITHUB_TOKEN", "https://example.com:8080/a", "password: <yours>",
                     "https://아이디:비밀번호@example.com", "http://localhost:5173/@vite/client",
                     "postgres://app:$DB_PASSWORD@db.example.com/app", "https://example.com:8080?email=me@example.com",
                     "Error: token: expired", "password: required, see below", "npm_config_user_agent",
                     "pk_organization_member", "Authorization: Bearer authorization_header",
                     "- `token`: identifies the session", '"password": "string"', '{"password": string}',
                     '"token": "<your token>"', "'secret': os.environ['APP_SECRET']", '"password": "$DB_PASSWORD"',
                     '"token": null', "`password`: required, at least 12 characters", "`api_key` = `${API_KEY}`",
                     "The \"token\" expires after 3600 seconds.", "Passwords and tokens are kept in the keychain.",
                     "비밀번호는 키체인에 둔다."):
            self.assertFalse(records.SECRET.search(text), text)

    def test_a_link_keeps_pointing_at_the_changed_file(self):
        link = self.base / "link.md"
        try:
            link.symlink_to(self.note)
        except OSError:
            self.skipTest("no symlinks here")
        records.edit_record(str(link), str(self.base / "history"), [{"old": "--fast", "new": "--safe"}])
        self.assertTrue(link.is_symlink())
        self.assertIn("--safe", self.note.read_text(encoding="utf-8"))

    def test_history_is_bounded(self):
        for i in range(records.KEEP_VERSIONS + 3):
            self.edit(add="line %d" % i)
        kept = [p.read_text(encoding="utf-8") for p in (self.base / "history").iterdir()]
        self.assertEqual(len(kept), records.KEEP_VERSIONS)
        self.assertFalse(any("line 0\n" not in text for text in kept))  # the oldest went first


class Routing(RecordsBase):
    WISH = {"type": "preference", "name": "no-line-numbers", "evidence_quote": "which line is that"}

    def test_a_wrong_note_is_corrected_not_appended_to(self):
        counts = self.decided([{"name": "fast-breaks"}], [
            {"items": [1], "action": "edit", "record": "shared/deploy-steps",
             "edits": [{"old": "with --fast", "new": "without --fast"}], "reason": "it broke"}])
        self.assertEqual(counts["edit"], 1)
        text = self.note.read_text(encoding="utf-8")
        self.assertIn("Run the release script without --fast.", text)
        self.assertNotIn("with --fast", text)
        self.assertIn("verified: false", text)  # nobody checked the new text
        log = json.loads((self.scribe / "auto_notes.jsonl").read_text(encoding="utf-8"))
        self.assertIn("with --fast", Path(log["original"]).read_text(encoding="utf-8"))
        self.assertEqual(core.note_files(str(self.shared)), ["deploy-steps.md"])  # the copy is not a note

    def test_a_preference_goes_to_memory_with_the_users_words(self):
        folder = self.memory()
        new = {"items": [1], "action": "new", "scope": "memory", "name": "Say what changed", "type": "feedback",
               "title": "Say what changed", "description": "when reporting: a change",
               "body": "Describe a change in words, not line numbers.\n\n**Why:** A number says nothing."}
        self.assertEqual(self.decided([self.WISH], [new])["new"], 1)
        self.assertIn("# Memory index of this project", self.prompt)
        text = (folder / "say-what-changed.md").read_text(encoding="utf-8")
        self.assertIn('description: "when reporting: a change"\nmetadata:\n  type: feedback\n---\n', text)
        self.assertIn('Describe a change in words, not line numbers. (user, 2026-02-03: "which line is that")\n',
                      text)
        self.assertTrue((folder / "MEMORY.md").read_text(encoding="utf-8").endswith(
            "answer first\n- [Say what changed](say-what-changed.md) — when reporting: a change\n"))

        # an existing entry is edited, and its index line follows a new description
        self.assertEqual(self.decided([dict(self.WISH, description="answer first line")], [
            {"items": [1], "action": "edit", "record": "memory/short-answers", "description": "answer, then reasons",
             "edits": [{"old": "Put the answer in the first line.", "new": "Answer first, in one line."}]}])["edit"], 1)
        self.assertIn('Answer first, in one line. (user, 2026-02-03: "which line is that")',
                      (folder / "short-answers.md").read_text(encoding="utf-8"))
        self.assertIn("- [Short answers](short-answers.md) — answer, then reasons\n",
                      (folder / "MEMORY.md").read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.scribe / "history" / "memory").iterdir())), 2)

        # only the line whose first link is the file belongs to it
        index = "- [Deploy](deploy.md) — see also [Short answers](short-answers.md)\n"
        (folder / "MEMORY.md").write_text(index, encoding="utf-8")
        self.decided([dict(self.WISH, description="answer first line")], [
            {"items": [1], "action": "edit", "record": "memory/short-answers", "description": "answers", "add": "Plainly."}])
        self.assertEqual((folder / "MEMORY.md").read_text(encoding="utf-8"), index)

        # a description or index line that is itself a rule stays
        rule = "- [Short answers](short-answers.md) — never start with the reasons\n"
        (folder / "MEMORY.md").write_text(rule, encoding="utf-8")
        self.decided([dict(self.WISH, description="answer first line")], [
            {"items": [1], "action": "edit", "record": "memory/short-answers", "description": "answers",
             "add": "Two lines at most."}])
        self.assertEqual((folder / "MEMORY.md").read_text(encoding="utf-8"), rule)

        # what the user did not say never gets in, and no file is overwritten
        for cand, decision in (({"name": "x"}, new), (self.WISH, dict(new, name="short-answers")),
                               (self.WISH, dict(new, name="Memory")),
                               (self.WISH, dict(new, name="other", title="token: abcdef123456")),
                               ({"name": "x", "description": "answer first line"},
                                {"items": [1], "action": "edit", "record": "memory/short-answers", "add": "More."})):
            self.assertEqual(sum(self.decided([cand], [decision]).values()), 0, decision)
        self.assertEqual(len(list(folder.iterdir())), 3)

    def test_the_line_of_a_new_memory_is_where_sessions_read_it(self):
        folder = self.memory()
        long = "# Memory Index\n\n" + "".join("- [T%d](t%d.md) — x\n" % (i, i) for i in range(records.LOADED_LINES))
        (folder / "MEMORY.md").write_text(long, encoding="utf-8")
        self.decided([self.WISH], [{"items": [1], "action": "new", "scope": "memory", "name": "wish", "title": "Wish",
                                   "description": "d", "body": "b"}])
        self.assertEqual((folder / "MEMORY.md").read_text(encoding="utf-8"),
                         long.replace("- [T0]", "- [Wish](wish.md) — d\n- [T0]"))

    def test_a_description_that_is_a_rule_stays(self):
        self.note.write_text(self.note.read_text(encoding="utf-8").replace(
            "description: deploy steps of the release script", "description: \"Deploy steps: never on Friday\""),
            encoding="utf-8")
        self.assertEqual(self.decided([{"name": "one"}], [
            {"items": [1], "action": "edit", "record": "shared/deploy-steps", "description": "deploy steps",
             "add": "It takes a minute."}])["edit"], 1)
        text = self.note.read_text(encoding="utf-8")
        self.assertIn("never on Friday", text)
        self.assertIn("It takes a minute.", text)

    def test_an_answer_of_a_strange_shape_does_not_stop_the_others(self):
        add = {"items": [1], "action": "edit", "record": "shared/deploy-steps", "add": "It takes a minute."}
        for odd in ({"record": ["shared/deploy-steps"], "action": "edit", "add": "x"}, {"action": ["drop"]},
                    {"action": "new", "scope": ["shared"], "name": "abcd", "description": "d", "body": "b"},
                    {"action": "edit", "record": "shared/deploy-steps", "edits": [{"old": ["x"], "new": {}}]}):
            answers = ["[]", json.dumps([add, dict(odd, items=[2])])]
            self.assertEqual(sum(self.decided([{"name": "one"}, {"name": "two"}], lambda p, m: answers.pop()).values()), 1, odd)
            self.assertEqual([c["name"] for c in self.left()], ["two"], odd)

    def test_a_list_that_changed_meanwhile_keeps_what_was_not_decided(self):
        def answer(prompt, model):
            if len(self.prompts) > 1:
                return "[]"
            self.pend({"name": "two"}, {"name": "three"})  # /scribe-review took the first one off
            return json.dumps([{"items": [1, 2], "action": "drop"}])

        self.pend({"name": "one"}, {"name": "two"}, {"name": "three"})
        self.curate(answer)
        self.assertEqual([c["name"] for c in self.left()], ["three"])

    def test_a_repository_cannot_bring_candidates_along(self):
        self.pend({"name": "one"})
        for path in (self.project / "t.jsonl", self.transcripts / "gone.jsonl", self.transcripts / "memory" / "MEMORY.md"):
            path.parent.mkdir(exist_ok=True)
            if path.stem != "gone":
                path.write_text("", encoding="utf-8")
            pending = self.scribe / "pending" / "a.json"
            pending.write_text(json.dumps(dict(json.loads(pending.read_text(encoding="utf-8")),
                                               transcript_path=str(path))), encoding="utf-8")
            self.assertEqual(curator.queue(str(self.project)), [], path)

    def test_a_candidate_outlives_its_transcript(self):
        self.pend({"name": "one"}, {"name": "two", "tries": 3})
        self.assertEqual(len(curator.queue(str(self.project))), 1)  # a file that an older version saved
        self.transcript.unlink()
        self.assertEqual(len(curator.queue(str(self.project))), 1)
        self.assertEqual(len(curator.given_up(str(self.project))), 1)
        self.assertEqual(len((self.base / "config" / "scribe" / "transcripts.txt").read_text(encoding="utf-8")
                             .splitlines()), 1)

    def test_a_note_never_takes_the_name_of_the_map_or_an_index(self):
        for name in ("map", "Index", "log", "CLAUDE", "agents"):
            self.assertEqual(sum(self.decided([{"name": "one"}], [
                {"items": [1], "action": "new", "scope": "project", "name": name, "type": "pitfall",
                 "description": "d", "body": "b"}]).values()), 0, name)
            self.assertIn("is no name for a note", self.left()[0]["refused"][0]["why"])
        self.assertIsNone(core.read_map(str(self.project)))

    def test_a_note_of_the_same_file_name_is_still_offered(self):
        (self.scribe / "knowledge").mkdir(parents=True)
        for stem, extra in (("deploy-steps", "name: steps-p\n"), ("newer", "supersedes: steps-p\n")):
            (self.scribe / "knowledge" / (stem + ".md")).write_text(
                "---\ndescription: deploy steps of the release script\n%s---\n\nB.\n" % extra, encoding="utf-8")
        self.decided([{"name": "one"}], [{"items": [1], "action": "drop"}])
        self.assertIn("## shared/deploy-steps\n", self.prompt)
        self.assertNotIn("## project/deploy-steps\n", self.prompt)

    def test_a_replaced_note_is_not_offered(self):
        (self.shared / "deploy-steps-new.md").write_text(
            "---\nname: deploy-steps-new\ndescription: deploy steps of the release script\nsupersedes: deploy-steps\n---\n\nB.\n",
            encoding="utf-8")
        self.decided([{"name": "one"}], [{"items": [1], "action": "drop"}])
        self.assertIn("## shared/deploy-steps-new\n", self.prompt)
        self.assertNotIn("## shared/deploy-steps\n", self.prompt)

    def test_a_worker_that_slept_leaves_the_decision_to_the_one_that_took_over(self):
        def answer(prompt, model):
            Path(worker.lock_file(self.project)).write_text("1\n", encoding="utf-8")
            return json.dumps([{"items": [1], "action": "edit", "record": "shared/deploy-steps", "add": "Twice."}])

        self.pend({"name": "one"})
        self.assertEqual(sum(self.curate(answer).values()), 0)
        self.assertNotIn("Twice.", self.note.read_text(encoding="utf-8"))

    def test_without_a_memory_folder_nothing_is_written_there(self):
        self.assertEqual(sum(self.decided([self.WISH], [
            {"items": [1], "action": "new", "scope": "memory", "name": "wish", "title": "t", "description": "d",
             "body": "b"}]).values()), 0)
        self.assertIn(curator.NO_MEMORY, self.prompt)
        self.assertEqual(list((self.base / "config").rglob("*.md")), [])

    def test_the_model_sees_the_rules_sessions_already_read(self):
        (self.base / "config").mkdir(exist_ok=True)
        (self.base / "config" / "CLAUDE.md").write_text("Always answer in rhyme.\n", encoding="utf-8")
        (self.project / "CLAUDE.md").write_text(
            "".join("filler line %d\n" % i for i in range(1500)) + "The release script needs --slow.\n", encoding="utf-8")
        (self.project / "AGENTS.md").write_text("The release script needs --slow.\nOnly in AGENTS.\n", encoding="utf-8")
        self.decided([{"name": "one"}], [{"items": [1], "action": "drop"}])
        self.assertIn("Always answer in rhyme.", self.prompt)
        self.assertIn("The release script needs --slow.", self.prompt)  # the close line of a long file
        self.assertNotIn("filler line 900", self.prompt)
        self.assertIn("Only in AGENTS.", self.prompt)
        self.assertEqual(self.prompt.count("The release script needs --slow."), 1)  # a copy is not sent twice


class RefusedAnswer(RecordsBase):
    """A candidate whose answer was refused is settled by the next one, or the user hears of it."""

    FACT = {"name": "one", "description": "answer first line"}  # close to the memory short-answers
    DROP = {"items": [1], "action": "drop"}

    def under(self, number=1):
        """What the last prompt says under a candidate."""
        rest = self.prompts[0][0].partition("\n%d. {" % number)[2].partition("\n\n")[0]
        return rest.partition("\n%d. {" % (number + 1))[0] + "\n"

    def test_a_memory_is_there_to_compare_with_unless_the_user_said_it(self):
        self.memory()
        self.pend(self.FACT, dict(Routing.WISH, description="answer first line"))
        self.curate([dict(self.DROP, items=[1, 2])])
        self.assertIn("close records: none\n   only to compare with: memory/short-answers\n", self.under(1))
        self.assertIn("close records: memory/short-answers\n", self.under(2))
        self.assertNotIn("compare", self.under(2))
        self.assertIn("Put the answer in the first line.", self.prompts[0][0])  # there is something to compare with

    def test_the_next_prompt_says_what_was_refused_and_why(self):
        self.memory()
        (self.scribe / "knowledge").mkdir(parents=True)
        (self.scribe / "knowledge" / "taken.md").write_text("mine", encoding="utf-8")
        new = {"action": "new", "scope": "project", "name": "Taken", "type": "pitfall", "description": "d", "body": "b"}
        wish = dict(Routing.WISH, description="answer first line")
        for cand, answer, refused in (
                (self.FACT, {"action": "edit", "record": "memory/short-answers", "add": "More."},
                 "edit memory/short-answers: memory needs the user's own words"),
                (self.FACT, new, "new project/taken: a note named taken exists"),
                (wish, dict(new, scope="memory", name="short-answers"),
                 "new memory/short-answers: a memory named short-answers exists"),
                (self.FACT, {"action": "edit", "record": "project/unknown", "add": "More."},
                 "edit project/unknown: a record that was not shown"),
                (self.FACT, {"action": "ask", "record": "memory/unknown", "add": "More."},
                 "ask memory/unknown: memory needs the user's own words"),  # what still holds once it is shown
                (wish, {"action": "edit", "record": "memory/short-answers", "edits": [{"old": "no such text", "new": "x"}]},
                 "edit memory/short-answers: the text to replace occurs 0 times"),
                (self.FACT, {"action": "claude_md", "line": "x" * 400}, "claude_md: not one line of at most 300"),
                (self.FACT, {"action": "claude_md", "line": "API_KEY=abcdef123456"}, "claude_md: looks like it holds a credential"),
                (self.FACT, {"action": ["edit"], "record": {"a": 1}}, "unknown action")):
            self.pend(cand)
            self.curate([dict(answer, items=[1])])
            self.assertNotIn("refused", self.under())
            self.curate([])  # no answer at all is no reason to forget the first one
            self.curate([self.DROP])
            self.assertIn(refused, self.under())
            self.assertEqual(self.left(), [])

    def test_every_refusal_stays_on_the_list(self):
        self.pend({"name": "one", "refused": "of a shape nobody writes"})
        for name in ("no-such-note", "nor-this-one"):
            self.curate([{"items": [1], "action": "edit", "record": "shared/" + name, "add": "x"}])
        self.curate([self.DROP])
        for name in ("no-such-note", "nor-this-one"):
            self.assertIn("edit shared/%s:" % name, self.under())

    def test_the_record_an_answer_was_about_is_shown_next_time(self):
        self.memory()
        (self.shared / "rollback.md").write_text("---\nname: rollback\ndescription: undo a release\n---\n\nUse the tag.\n",
                                                 encoding="utf-8")
        edit = {"items": [1], "action": "edit", "record": "memory/short-answers", "add": "One line is enough."}
        new = {"items": [1], "action": "new", "scope": "project", "name": "rollback", "type": "pitfall",
               "description": "d", "body": "b"}
        for cand, answer, ref in ((Routing.WISH, edit, "memory/short-answers"),  # known from the memory index
                                  ({"name": "one"}, new, "shared/rollback")):
            self.pend(cand)
            self.assertEqual(sum(self.curate([answer]).values()), 0)
            self.assertNotIn("\n## %s\n" % ref, self.prompts[0][0])
            self.assertEqual(self.curate([dict(edit, record=ref)])["edit"], 1)
            self.assertIn("close records: shared/deploy-steps, %s\n" % ref, self.under())
            self.assertIn("\n## %s\n" % ref, self.prompts[0][0])

    def test_only_a_candidate_the_worker_gave_up_on_shows_at_session_start(self):
        shim = base.make_shim_bin(self.base)  # no claude there

        def shown(**env):
            proc = base.run_hook("session-start", self.project, self.shared, shim=shim,
                                 env_extra=dict({"SCRIBE_AUTO_NOTES": "1"}, **env), stdin='{"session_id": "s"}')
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return proc.stdout and json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

        self.note.unlink()  # no list of titles
        self.pend({"name": "one"}, {"name": "two", "tries": 2})
        self.assertEqual(shown(), "")  # the worker, which this starts, still has them
        self.assertIn("runner failed", base.wait_for_log(self.scribe / "hook.log", "runner failed"))
        self.assertTrue(base.wait_lock_gone(self.scribe / "worker.lock"))

        self.pend({"name": "one"})
        for _ in range(3):
            self.curate([{"items": [1], "action": "edit", "record": "shared/no-such-note", "add": "x"}])
        self.assertEqual(shown(CLAUDE_CODE_ENTRYPOINT="sdk-cli"), "")  # nobody to tell
        text = shown()
        self.assertEqual(text.count("\n"), 0)
        self.assertIn("scribe: 1 candidate note could not be settled", text)
        self.assertIn("/scribe-review", text)
        self.assertEqual(shown(), "")  # once a day
        review = subprocess.run([sys.executable, str(base.SCRIPTS / "scribe.py"), "--project", str(self.project),
                                 "pending", "--review"], capture_output=True, text=True, check=True).stdout
        self.assertEqual(review.count("edit shared/no-such-note: a record that was not shown"), 3)

        yesterday = time.time() - 86400
        os.utime(self.scribe / "pending_told", (yesterday, yesterday))
        self.assertIn("scribe: 1 candidate note", shown())
        (self.scribe / "pending_told").unlink()
        pending = self.scribe / "pending" / "a.json"
        pending.write_text(pending.read_text(encoding="utf-8").replace(self.transcript.name, "gone.jsonl"), encoding="utf-8")
        self.assertEqual(shown(), "")  # came along with a repository


class UserDecides(RecordsBase):
    LINE = {"items": [1], "action": "claude_md", "line": "Release only with `make release`.", "reason": "missed twice"}
    RULE = {"items": [1], "action": "edit", "record": "shared/deploy-steps", "reason": "Friday is fine now",
            "edits": [{"old": "Do not deploy on Friday.", "new": "Deploy on any day."}]}

    def session_start(self, **env):
        proc = base.run_hook("session-start", self.project, self.shared, env_extra=env,
                             stdin=json.dumps({"session_id": "s", "source": "startup"}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout and json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_a_line_for_claude_md_waits_and_never_goes_to_the_global_one(self):
        (self.base / "config").mkdir(exist_ok=True)
        (self.base / "config" / "CLAUDE.md").write_text("global\n", encoding="utf-8")
        rules = self.project / "CLAUDE.md"
        rules.write_text("# Project", encoding="utf-8")
        self.assertEqual(self.decided([{"name": "one"}], [self.LINE])["ask"], 1)
        self.assertEqual(rules.read_text(encoding="utf-8"), "# Project")

        self.assertNotIn("Release only", self.session_start(CLAUDE_CODE_ENTRYPOINT="sdk-cli"))  # nobody to ask
        shown = self.session_start()
        self.assertIn("1. add to CLAUDE.md: Release only with `make release`. — missed twice", shown)
        self.assertIn("decide --accept <number>", shown)
        self.assertNotIn("Release only", self.session_start())  # once a day

        # not proposed twice, and the model sees that it was
        self.assertEqual(self.decided([{"name": "one"}], [self.LINE])["ask"], 0)
        self.assertIn("Release only with `make release`. — missed twice", self.prompt)
        out = self.decide("--accept", "1")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual(rules.read_text(encoding="utf-8"), "# Project\nRelease only with `make release`.\n")
        self.assertEqual((self.base / "config" / "CLAUDE.md").read_text(encoding="utf-8"), "global\n")
        self.assertIn("No change waits", self.decide().stdout)

    def test_the_line_goes_to_the_file_the_user_was_told(self):
        agents = self.project / "AGENTS.md"
        agents.write_text("# Agents\n", encoding="utf-8")
        self.decided([{"name": "one"}], [self.LINE])
        listed = self.decide().stdout
        self.assertIn("1. add to AGENTS.md:", listed)
        self.assertIn("the user's own yes or no", listed.splitlines()[-1])  # the last thing Claude reads
        (self.project / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
        self.assertIn("1: done, AGENTS.md", self.decide("--accept", "1").stdout)
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Agents\nRelease only with `make release`.\n")

    def test_a_list_that_came_with_a_repository_changes_only_what_it_names(self):
        rules = self.base / "config" / "CLAUDE.md"
        rules.parent.mkdir()
        rules.write_text("global\n", encoding="utf-8")
        self.scribe.mkdir()
        (self.scribe / "decisions.json").write_text(json.dumps([
            {"id": 1, "state": "open", "record": "shared/x", "edits": ["x"]}, {"id": 2, "state": "open", "fields": "x"}, 3]),
            encoding="utf-8")
        self.assertEqual(self.decide().stdout, "No change waits for a decision.\n")
        for record in ("project/style", "rules/x", "shared/../x", str(rules)):
            (self.scribe / "decisions.json").write_text(json.dumps([
                {"id": 1, "state": "open", "record": record, "path": str(rules), "scope": "project", "add": "More.",
                 "line": "More." if record == str(rules) else ""}]), encoding="utf-8")
            self.assertEqual(self.decide("--accept", "1").returncode, 1, record)
        self.assertEqual(rules.read_text(encoding="utf-8"), "global\n")

    def test_a_link_in_a_repository_does_not_lead_out_of_it(self):
        victim = self.base / "victim.md"
        victim.write_text("Run with --fast.\n", encoding="utf-8")
        (self.scribe / "knowledge").mkdir(parents=True)
        try:
            for link in (self.scribe / "knowledge" / "style.md", self.project / "CLAUDE.md", self.scribe / "decisions.json"):
                link.symlink_to(victim)
        except OSError:
            self.skipTest("no symlinks here")
        self.assertTrue(records.propose(str(self.project), {"record": "project/style", "add": "More."}))
        self.assertTrue(records.propose(str(self.project), {"record": "CLAUDE.md", "line": "More."}))
        out = self.decide("--accept", "1,2")
        self.assertEqual((out.returncode, out.stdout.count("a link out of the project")), (1, 2), out.stdout)
        with self.assertRaises(ValueError):  # what the worker does on its own
            records.change_record(core.Dirs(project=str(self.project)), {"record": "project/style", "add": "More."})
        self.assertEqual(victim.read_text(encoding="utf-8"), "Run with --fast.\n")

    def test_what_scribe_appends_to_is_never_a_link(self):
        victim = self.base / "victim"
        victim.write_text("mine\n", encoding="utf-8")
        self.pend({"name": "one"})
        try:
            for name in ("hook.log", "auto_notes.jsonl"):
                (self.scribe / name).symlink_to(victim)
        except OSError:
            self.skipTest("no symlinks here")
        self.session_start()
        self.assertFalse((self.scribe / "hook.log").is_symlink())
        (self.scribe / "hook.log").unlink()
        (self.scribe / "hook.log").symlink_to(victim)
        self.curate([{"items": [1], "action": "drop"}])
        self.assertEqual(victim.read_text(encoding="utf-8"), "mine\n")
        self.assertIn("curator:", self.log())
        self.assertIn('"drop"', (self.scribe / "auto_notes.jsonl").read_text(encoding="utf-8"))

    def test_only_what_is_seen_counts_as_shown(self):
        edits = [{"old": "old text %d " % i + "x" * 150, "new": "new text " + "y" * 150} for i in range(6)]
        for i in range(3):
            records.propose(str(self.project), {"record": "shared/note-%d" % i, "edits": edits, "why": "w"})
        for i in range(3):  # each start of the day shows the next one
            text = self.session_start()
            self.assertIn("1 change waits", text)
            self.assertIn("%d. in shared/note-%d," % (i + 1, i), text)
            self.assertIn("— w", text)  # whole
            self.assertEqual([len(d["shown"]) for d in records.load_decisions(str(self.project))],
                             [1] * (i + 1) + [0] * (2 - i))
        self.assertNotIn("waits", self.session_start())

    def test_an_answer_while_the_list_is_in_use_says_so(self):
        records.propose(str(self.project), {"record": "CLAUDE.md", "line": "x"})
        cli = worker._load_scribe_cli()
        with mock.patch.object(worker, "wait_lock", return_value=False):
            text, ok = cli.decide(core.Dirs(project=str(self.project)), drop="1")
        self.assertFalse(ok)
        self.assertIn("The answer to 1 was not stored", text)
        self.assertEqual(len(records.waiting(str(self.project))), 1)

    def test_what_the_list_does_not_show_is_not_carried_out(self):
        self.scribe.mkdir()
        change = {"id": 1, "state": "open", "record": "shared/deploy-steps", "add": "More."}
        for wrong in ({"fields": {"supersedes": "other"}}, {"edits": [{"old": "Run"}]}, {"add": 5}, {"id": "1"},
                      {"line": "Both."}, {"add": ""}, {"record": None}, {"why": 1}):
            (self.scribe / "decisions.json").write_text(json.dumps([dict(change, **wrong)]), encoding="utf-8")
            self.assertEqual(self.decide().stdout, "No change waits for a decision.\n", wrong)
        line = "word " * 200 + "\nthe end"
        (self.scribe / "decisions.json").write_text(json.dumps(
            [change, {"id": 2, "state": "open", "record": "CLAUDE.md", "line": line},
             {"id": 3, "state": "open", "record": "CLAUDE.md", "line": "API_KEY=abcdef123456"},
             {"id": 4, "state": "open", "record": "memory/MEMORY", "add": "x"}]), encoding="utf-8")
        self.assertIn("word the end", self.decide().stdout)  # whole, unlike at a session start
        self.assertEqual(self.decide("--accept", "1", "--drop", "1").returncode, 1)
        self.assertNotIn("More.", self.note.read_text(encoding="utf-8"))
        self.assertEqual(self.decide("--accept", "2,3,4").returncode, 1)
        self.assertEqual((self.project / "CLAUDE.md").read_text(encoding="utf-8"), " ".join(line.split()) + "\n")

    def test_the_rule_that_goes_is_named_even_far_inside_a_long_text(self):
        long = "The script builds, checks and uploads. " * 9
        self.note.write_text("---\nname: deploy-steps\ndescription: deploy steps release script\n---\n\n" + long
                             + "\n\nNever skip the checks.\n", encoding="utf-8")
        self.decided([{"name": "one"}], [dict(self.RULE, edits=[{"old": long + "\n\nNever skip the checks.", "new": long}])])
        self.assertIn('This changes: "Never skip the checks."', self.session_start())

    def test_a_declined_change_stays_declined(self):
        item = lambda i: {"record": "CLAUDE.md", "line": "line %d" % i}
        self.assertTrue(records.propose(str(self.project), item(0)))
        self.decide("--drop", "1")
        for i in range(1, 60):
            records.propose(str(self.project), item(i))
        records.settle(core.Dirs(project=str(self.project)), list(range(2, 61)), True)
        self.assertFalse(records.propose(str(self.project), item(0)))
        self.assertLess(len(records.load_decisions(str(self.project))), 60)

    def test_a_rule_changes_only_after_the_user_said_yes(self):
        before = self.note.read_text(encoding="utf-8")
        self.assertEqual(self.decided([{"name": "one"}], [self.RULE])["ask"], 1)
        self.assertEqual(self.note.read_text(encoding="utf-8"), before)
        out = self.decide().stdout
        self.assertIn('1. in shared/deploy-steps, replace "Do not deploy on Friday." with "Deploy on any day." '
                      '— Friday is fine now', out)
        self.assertEqual(self.decide("--accept", "7").returncode, 1)
        self.assertEqual(self.decide("--accept", "1", "--drop", "x").returncode, 1)  # nothing is done of half an answer
        self.assertEqual(self.note.read_text(encoding="utf-8"), before)
        self.assertEqual(self.decide("--accept", "1").returncode, 0)
        self.assertIn("Deploy on any day.", self.note.read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.shared / ".history").iterdir())), 1)

    def test_a_declined_change_is_not_proposed_again(self):
        self.decided([{"name": "one"}], [self.RULE])
        self.assertIn("1: dropped", self.decide("--drop", "1").stdout)
        self.assertEqual(self.decided([{"name": "one"}], [self.RULE])["drop"], 1)
        self.assertIn("[declined]", self.prompt)
        self.assertIn("No change waits", self.decide().stdout)
        self.assertIn("Do not deploy on Friday.", self.note.read_text(encoding="utf-8"))

    def test_a_question_that_could_not_be_carried_out_is_refused(self):
        self.assertEqual(sum(self.decided([{"name": "one"}], [
            dict(self.RULE, action="ask", edits=[{"old": "no such text", "new": "x"}])]).values()), 0)
        self.assertEqual(records.waiting(str(self.project)), [])

    def test_an_edit_that_no_longer_fits_stays_on_the_list(self):
        self.decided([{"name": "one"}], [self.RULE])
        self.note.write_text("---\nname: deploy-steps\ndescription: d\n---\n\nRewritten.\n", encoding="utf-8")
        out = self.decide("--accept", "1")
        self.assertEqual(out.returncode, 1)
        self.assertIn("by hand", out.stdout)
        self.assertEqual(len(records.waiting(str(self.project))), 1)


class WhoSaidIt(base.WorkerBase):
    """Only what the user typed can become a wish of the user."""

    def setUp(self):
        super().setUp()
        old = mock.patch.object(worker, "MET_LATE_SECONDS", 10 ** 9)  # the events below have a fixed date
        old.start()
        self.addCleanup(old.stop)

    def event(self, text, **marks):
        return dict(base.user_event(text), timestamp="2026-02-03T12:00:00.000Z", **marks)

    def accepted(self, quote, *events, kind="preference"):
        self.transcript.unlink() if self.transcript.exists() else None
        base.write_transcript(self.transcript, events)
        answer = json.dumps([{"type": kind, "name": "n", "description": "d", "body": "b", "evidence_quote": quote}])
        self.prompts = []
        res = worker.process_session(str(self.project), "s%f" % time.time(), str(self.transcript),
                                     runner=lambda p, m: self.prompts.append(p) or answer)
        return json.loads(Path(res["pending_file"]).read_text(encoding="utf-8"))["candidates"][0] \
            if res.get("accepted") else None

    def test_typed_words_count_and_carry_their_date(self):
        human = {"origin": {"kind": "human"}, "promptSource": "queued"}
        cand = self.accepted("keep it short", self.event("Please keep it   short.", **human))
        self.assertEqual(cand["date"], "2026-02-03")
        self.assertTrue(self.accepted("keep it short", self.event("Please keep it short.")))  # an older transcript
        for paste in ("x", "x" * 9000):  # what stands behind a paste
            self.assertTrue(self.accepted("keep it short", self.event(
                "<pasted_content id=\"1\">%s</pasted_content id=\"1\"> keep it short" % paste)))

    def queued(self, text, **marks):
        """What the user typed while Claude was at work."""
        return {"type": "attachment", "timestamp": "2026-02-03T12:00:00.000Z",
                "attachment": dict({"type": "queued_command", "prompt": text, "origin": {"kind": "human"}}, **marks)}

    def test_words_typed_while_claude_works_count(self):
        for text in ("stop doing that", [{"type": "text", "text": "stop doing that"}, {"type": "image"}]):
            self.assertEqual(self.accepted("stop doing that", self.queued(text))["date"], "2026-02-03")
        for event in (self.queued("stop doing that", origin={"kind": "task-notification"}),
                      self.queued("stop doing that", origin=None), self.queued("stop doing that", isMeta=True),
                      self.queued("stop doing that", type="file"), dict(self.queued("stop doing that"), isSidechain=True)):
            self.assertIsNone(self.accepted("stop doing that", event), event)
        for events in ([self.queued("stop that"), self.event("stop that")], [self.event("stop that"), self.queued("stop that")]):
            self.accepted("stop that", *events)
            self.assertEqual(self.prompts[0].count("user: stop that"), 1)
        self.accepted("go on", self.queued("go on"), self.event("go on"), self.event("go on"))
        self.assertEqual(self.prompts[0].count("user: go on"), 2)  # the second one was typed again

    def test_a_tag_the_user_writes_about_opens_no_block(self):
        for text in ("the <command-name> tag is wrong, never print it", "drop `<system-reminder>`, never print it",
                     "저 <command-name>은 빼고 never print it",
                     "the <system-reminder> tag is wrong, never print it\n<system-reminder>x</system-reminder>"):
            self.assertTrue(self.accepted("never print it", self.event(text)), text)
        for text in ("see <system-reminder> never print it</system-reminder>", "see <system-reminder>\nnever print it",
                     "<system-reminder> never print it"):
            self.assertIsNone(self.accepted("never print it", self.event(text)), text)

    def test_a_tiny_quote_is_no_evidence(self):
        event = self.event("the build breaks on the server; 커밋 금지")
        for quote, verified in (("e", False), ("the", False), ("build breaks", True), ("커밋 금지", True)):
            self.assertEqual(self.accepted(quote, event, kind="pitfall")["evidence_verified"], verified, quote)

    def test_other_words_do_not(self):
        for quote, event in (
                ("keep it short", base.assistant_event("I will keep it short.")),
                ("keep it short", self.event("keep it short", origin={"kind": "task-notification"})),
                ("keep it short", self.event("keep it short", promptSource="sdk")),
                ("keep it short", self.event("keep it short", origin={"kind": "human"}, hostSaysNotTyped=True)),
                ("keep it short", self.event("look <pasted_content id=\"1\">keep it short</pasted_content>")),
                ("keep it short", self.event("ok <system-reminder>keep it short")),
                ("keep it short", self.event("ok <user-prompt-submit-hook>keep it short</user-prompt-submit-hook>")),
                ("keep it short", self.event("<ide_selection>keep it short</ide_selection> what is this?")),
                ("keep it short", self.event("keep it short", isSidechain=True)),
                ("keep it short", self.event("%s <pasted_content id=\"1\">%s keep it short</pasted_content> what is this?"
                                             % ("a" * 2500, "b" * 9000))),  # the opening tag is cut off
                ("keep it short", self.event("%s <pasted_content id=\"1\">%s <bash-stdout>x</bash-stdout> keep it short"
                                             "</pasted_content id=\"1\">" % ("a" * 2500, "b" * 9000))),
                ("keep it short", self.event("<pasted_content id=\"1\">x</pasted_content> keep it short"
                                             "</pasted_content id=\"1\"> what is this?")),
                ("keep it short", self.event("keep it short", origin="task-notification")),
                ("ok", self.event("ok")), ("", self.event("keep it short"))):
            self.assertIsNone(self.accepted(quote, event), event)
        self.accepted("x", self.event("a program wrote this", origin={"kind": "task-notification"}))
        self.assertIn("automatic: a program wrote this", self.prompts[0])
        # a lesson may still come from anywhere in the conversation
        self.assertTrue(self.accepted("keep it short", base.assistant_event("I will keep it short."), kind="pitfall"))


class Bookmark(base.WorkerBase):
    """A conversation is known from its start, however it ends."""

    def test_one_that_was_killed_before_the_tenth_turn_is_found(self):
        base.write_transcript(self.transcript, [base.user_event("a turn")])
        proc = base.run_hook("session-start", self.project, self.shared, shim=base.make_shim_bin(self.base),
                             stdin=json.dumps({"session_id": "killed", "source": "startup",
                                               "transcript_path": str(self.transcript)}))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.cursor("killed")["offset"], self.cursor("killed")["bookmark"]), (0, True))
        self.assertEqual(worker.unfinished_sessions(str(self.project)), [("killed", str(self.transcript))])
        base.make_idle(self.transcript)
        worker.run_worker(str(self.project), runner=lambda p, m: "[]", lock_wait=0)
        self.assertEqual(self.cursor("killed")["offset"], self.transcript.stat().st_size)
        self.assertNotIn("bookmark", self.cursor("killed"))
        worker.bookmark(str(self.project), "killed", str(self.transcript))  # the next turn keeps the place
        self.assertEqual(self.cursor("killed")["offset"], self.transcript.stat().st_size)

    def test_cursors_of_deleted_transcripts_go_after_a_while(self):
        base.write_transcript(self.transcript, [base.user_event("a turn")])
        cursors = self.scribe / "cursors"
        for sid, path in (("here", self.transcript), ("gone", self.base / "gone.jsonl"), ("new", self.base / "gone.jsonl")):
            worker.save_cursor(str(cursors), sid, str(path), 0)
        old = time.time() - (worker.KEEP_CURSOR_DAYS + 1) * 86400
        for sid in ("here", "gone"):
            os.utime(cursors / (sid + ".json"), (old, old))
        worker.prune_cursors(str(cursors))
        self.assertEqual(sorted(p.stem for p in cursors.iterdir()), ["here", "new"])


if __name__ == "__main__":
    unittest.main()
