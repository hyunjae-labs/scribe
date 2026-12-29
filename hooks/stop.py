"""Stop hook — every 10th turn of this session, and at the first Stop after a
compaction, start the background worker, without a word in the conversation. The
worker reads what is new once that is enough to be worth a model call. With
SCRIBE_AUTO_NOTES=0, inject the SCRIBE review prompt instead.
Every turn also makes sure the conversation is bookmarked for the worker, in case
it is killed before a worker ran (session_start bookmarks it first).

stdin JSON: hook_event_name, session_id, stop_hook_active
The count is kept per session in .scribe/turns/ (see _scribe_turns).
"""
import json
import logging
import os
import sys

from datetime import date
import _scribe_core as core
import _scribe_curator as curator
import _scribe_records as records
import _scribe_turns as turns
import _scribe_worker as worker
from _scribe_paths import PROJECT_ROOT, ROOT, TURNS_DIR, KNOWLEDGE_DIR, SHARED_DIR, start_logging

try:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes default to the local code page
except Exception:
    pass

REVIEW_INTERVAL = 10


AFTER_COMPACT = """\
The conversation was compacted since the last review: the earlier turns are in
the summary above, so read its list of user messages too.
"""


def _closing(pending: int) -> str:
    """What to do with the result; waiting candidates make the review due anyway."""
    if not pending:
        return 'If nothing → respond "Nothing to record." only.'
    return f"""\
{pending} candidate(s) from earlier sessions wait in `.scribe/pending/`: run
/scribe-review for them even if these turns hold nothing to record. If the user
already said to leave them for now, respond "Nothing to record." only."""


def _build_prompt(after_compact: bool = False, pending: int = 0) -> str:
    today = date.today().isoformat()
    compact_note = ("\n" + AFTER_COMPACT) if after_compact else ""
    return f"""\
[SCRIBE] Reflect on the last turns (respond in the user's language). Today: {today}
{compact_note}
Route each finding to one place — do NOT duplicate, link instead:

→ Claude Code MEMORY (personal, auto-managed):
  - User corrected how you work, report or ask
  - User preferences or working style you observed
  - Project context not derivable from code or docs

→ Project KNOWLEDGE (git): the folders the project's CLAUDE.md or AGENTS.md
  names for records; default `{KNOWLEDGE_DIR}`.
  - Domain pitfalls the whole team will hit (non-obvious, not in docs)
  - Techniques that save significant time
  - Architectural decisions worth explaining to future team members

→ SHARED notes, all projects `{SHARED_DIR}`:
  - Lessons that hold outside this project: shell and OS traps, tools, APIs,
    data vendors, Claude Code behavior
  - If the full record belongs to a project (with its commit or test), keep it
    there and write a short shared note that links to it.

Session start shows one line per note, its file name and description, so say
there when it matters. If every session must know the rule itself, also add one
line to this project's own CLAUDE.md (and AGENTS.md) that points to the note.
Never to the global CLAUDE.md.

→ TEST: a technical mistake that recurred although a note existed
  → a repo test that fails on the pattern, plus the note and the CLAUDE.md line.

→ SKILL FILE: a skill gave a wrong result and a better way was found
  → fix that skill's SKILL.md.

When writing a note:
- Search what is recorded first. Same meaning in other words → edit that item;
  rules with a different condition, scope or exception stay apart.
- When a decision changed, replace the old text with what holds now; leave no
  history of the change. On a conflict, the code and the user's latest
  instruction win; if you cannot tell, leave the text and say so in one line.
- Record only what a future session would otherwise get wrong (skip trivia
  derivable from code or git log, and one-time task state).
- Include `source:` (file path or `lore://<session_id>/<chunk_id>`) when known,
  so `scribe.py verify` can check it deterministically.
- When a finding replaces an older decision or note, write `supersedes: <old-slug>`
  in the new note instead of leaving conflicting notes active.

If anything fits → run /scribe-review. Ask the user first, unless the user or
the project instructions say records need no approval; then write and report
in one line.
{_closing(pending)}"""


def main() -> None:
    if os.environ.get("SCRIBE_WORKER") == "1":
        sys.exit(0)  # recursion guard: never run inside the worker's own claude -p session
    if not start_logging():
        sys.exit(0)
    try:
        data = core.hook_input()
    except Exception as e:
        logging.error("stop stdin parse error: %s", e)
        sys.exit(0)

    if data.get("stop_hook_active"):
        sys.exit(0)

    sid = data.get("session_id")
    label = str(sid or "?")[:8]
    try:
        worker.bookmark(PROJECT_ROOT, sid, data.get("transcript_path"))
    except Exception as e:
        logging.error("stop hook: session=%s bookmark failed: %s", label, e)
    try:  # what session start gave Claude to tell has been told
        records.told(PROJECT_ROOT, str(sid or ""), date.today().isoformat())
    except Exception as e:
        logging.error("stop hook: session=%s list of open changes failed: %s", label, e)
    try:
        state = turns.load(TURNS_DIR, sid)
        state["count"] += 1
        after_compact = state["review_next"]
        due = after_compact or state["count"] >= REVIEW_INTERVAL
        turns.save(TURNS_DIR, sid, {"count": 0, "review_next": False} if due else state)
    except Exception as e:  # a full disk or a locked file must never break a turn
        logging.error("stop hook: session=%s turn count failed: %s", label, e)
        sys.exit(0)

    if due:
        logging.info("stop hook: session=%s turn=%d → review%s", label, state["count"],
                     " (after compact)" if after_compact else "")
        if curator.enabled():  # the background worker records; the conversation goes on
            worker.spawn_worker(PROJECT_ROOT, sid, data.get("transcript_path"), running=True)
            sys.exit(0)
        _, waiting = worker.count_pending(str(ROOT / "pending"))
        print(json.dumps({"decision": "block", "reason": _build_prompt(after_compact, waiting)},
                         ensure_ascii=False))
    else:
        logging.info("stop hook: session=%s turn=%d → skip (next in %d)",
                     label, state["count"], REVIEW_INTERVAL - state["count"])

    sys.exit(0)


if __name__ == "__main__":
    main()
