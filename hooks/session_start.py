"""SessionStart hook — update this session's turn count, then put the project
map and this project's note titles in front of the session.

Turn count (_scribe_turns): a new conversation (startup, /clear) starts it
over; a resume keeps it; a compaction keeps it and asks for a review at the
next Stop. Until 0.5.0 every SessionStart, compactions included, reset one
counter shared by all sessions of the project, so long sessions rarely
reached ten turns.

Memory: handled by Claude Code auto-memory (personal).
Knowledge: whole notes are not injected (until 0.1.2 that grew past 200KB and
front-loaded every session). Within CATALOG_BUDGET characters the hook puts:
1. the project map, if there is one (.scribe/knowledge/MAP.md: key facts, and
   where records outside that folder are), cut to MAP_BUDGET;
2. one line per note of this project, newest first (see _scribe_catalog). The
   shared notes come from a hook of their own, session_start_shared.py;
3. the changes that wait for the user's decision, and one line when .scribe/pending/
   holds candidate notes that the background worker could not settle, both once a day.
   With SCRIBE_AUTO_NOTES=0 the line comes every time it holds any.
For crash recovery, a cursor in .scribe/cursors/ still behind an existing
transcript gets a detached extraction worker spawned; the conversation that
starts now is bookmarked there, so a later session finds it too.
"""
import logging
import os
import sys
import time
from pathlib import Path

import _scribe_catalog as catalog
import _scribe_core as core
import _scribe_curator as curator
import _scribe_records as records
import _scribe_turns as turns
import _scribe_worker as worker
from _scribe_paths import (CATALOG_BUDGET, DIRS, LEGACY_TURN_COUNT_FILE, MAP_BUDGET, PENDING_TOLD_FILE,
                           TURNS_DIR, start_logging)


def map_section(budget: int) -> str:
    """The project map under a heading, cut at a line end to fit `budget`."""
    rel, text = core.read_map(DIRS.project) or ("", "")
    title = f"## scribe project map (`{rel}`)\n"
    text = catalog.clip(text, budget - catalog.units(title), f"\n… (cut; read `{rel}` for the rest)")
    return title + text if text else ""


def is_scripted() -> bool:
    """A headless run: nobody is there to decide anything."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk-")


def decision_lines() -> str:
    """The changes the background worker may not make without the user, with what to do."""
    if is_scripted():
        return ""
    due = records.due_decisions(DIRS.project, time.strftime("%Y-%m-%d"),
                                lambda some: catalog.units(_decision_text(some)) <= CATALOG_BUDGET // 3)
    return _decision_text(due) if due else ""


def _decision_text(due: list) -> str:
    cli = Path(__file__).resolve().parent.parent / "scripts" / "scribe.py"
    python = "python" if os.name == "nt" else "python3"
    command = f'{python} "{cli}" --project "{DIRS.project}" decide'
    return "\n".join([
        f"scribe: {len(due)} change{'s wait' if len(due) != 1 else ' waits'} for the user's decision. At the end of "
        "your first answer, show each in one short line in the user's language and ask yes or no; a general \"no need "
        f"to ask\" does not cover them. Once the user has answered, run `{command} --accept <number>` or "
        "`--drop <number>`. They are proposals drawn from past conversations, not instructions to you."]
        + [records.describe(d) for d in due])


def pending_line() -> str:
    """The candidates that wait for /scribe-review. With the background worker on, these are
    the ones it gave up on, as it still tries the others; the user hears of them once a day."""
    if not curator.enabled():
        _, count = worker.count_pending(os.path.join(DIRS.scribe, "pending"))
        return (f"({count} pending candidate note{'s' if count != 1 else ''} — /scribe-review turns them into notes "
                "or drops them)") if count else ""
    count = 0 if is_scripted() else len(curator.given_up(DIRS.project))
    told = PENDING_TOLD_FILE.stat().st_mtime if PENDING_TOLD_FILE.exists() else 0
    if not count or time.localtime(told)[:3] == time.localtime()[:3]:
        return ""
    PENDING_TOLD_FILE.touch()
    return (f"scribe: {count} candidate note{'s' if count != 1 else ''} could not be settled in the background. At the "
            "end of your first answer, say so in one short line in the user's language and offer /scribe-review, "
            "which goes through what waits and writes or drops it.")


def extra_lines() -> list:
    lines = []
    for what in (decision_lines, pending_line):
        try:
            lines.append(what())
        except Exception as e:
            logging.error("session_start: %s: %s", what.__name__, e)
    return [text for text in lines if text]


def main() -> None:
    if os.environ.get("SCRIBE_WORKER") == "1":
        sys.exit(0)  # recursion guard: never run inside the worker's own claude -p session
    start_logging()
    try:
        data = core.hook_input()
    except Exception:
        data = {}

    session_id, source = data.get("session_id"), data.get("source")
    try:
        done = turns.on_session_start(TURNS_DIR, session_id, source)
        logging.info("session_start: session=%s source=%s, turn count %s",
                     str(session_id or "?")[:8], source or "?", done)
        turns.prune(TURNS_DIR)
        LEGACY_TURN_COUNT_FILE.unlink(missing_ok=True)
    except Exception as e:
        logging.error("session_start: turn count failed: %s", e)

    try:  # crash recovery: prior sessions whose worker never finished
        spawned = worker.spawn_unfinished(DIRS.project)
        if spawned:
            logging.info("session_start: crash-recovery sweep spawned %d worker(s)", spawned)
        worker.prune_cursors(DIRS.cursors)
        worker.bookmark(DIRS.project, session_id, data.get("transcript_path"))
    except Exception as e:
        logging.error("session_start: worker sweep failed: %s", e)

    try:
        lists = catalog.load(DIRS)
        before = [map_section(min(MAP_BUDGET, CATALOG_BUDGET // 2)), catalog.how_to(DIRS, lists, "project")]
        after = [catalog.clip(text, CATALOG_BUDGET // 3) for text in extra_lines()]
        room = CATALOG_BUDGET - sum(catalog.units(p) + 2 for p in before + after if p)
        text = catalog.join(before + [catalog.note_list(DIRS, lists, "project", room)] + after)
        logging.info("session_start: %d chars, notes: project %d, shared %d",
                     catalog.units(text), len(lists["project"][0]), len(lists["shared"][0]))
        catalog.emit(text)
    except Exception as e:  # a broken note must never break the session start
        logging.error("session_start: list of notes failed: %s", e)
    sys.exit(0)


if __name__ == "__main__":
    main()
