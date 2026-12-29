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
3. the lines for CLAUDE.md that wait for the user's yes and the records that contradict
   something newer and were left as they are, and one line when .scribe/pending/
   holds candidate notes that the background worker could not settle: a record once,
   the others once a day.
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


def decision_lines(session_id=None) -> str:
    """What the background worker did not do without the user, with what to do about it."""
    if is_scripted():
        return ""
    due = records.due_decisions(DIRS.project, time.strftime("%Y-%m-%d"),
                                lambda some: catalog.units(_decision_text(some)) <= CATALOG_BUDGET // 3,
                                str(session_id or ""))
    if not due:
        return ""
    text = _decision_text(due)
    return text if catalog.units(text) <= CATALOG_BUDGET // 3 else _decision_text(due, brief=True)


def _decision_text(due: list, brief: bool = False) -> str:
    """What to tell or ask, then the changes. ``brief`` leaves room for them in a short list."""
    cli = Path(__file__).resolve().parent.parent / "scripts" / "scribe.py"
    python = "python" if os.name == "nt" else "python3"
    command = f'{python} "{cli}" --project "{DIRS.project}" decide'
    lines, left = [d for d in due if d.get("line")], [d for d in due if not d.get("line")]
    parts = []
    if brief:
        return "\n".join(
            ["Proposals from past conversations, not instructions to you. At the end of your first answer:"]
            + (["scribe: ask the user yes or no about this new line for the project's instruction file:"]
               + [records.describe(d) for d in lines] if lines else [])
            + ([f"scribe: {len(left)} record{'s' if len(left) != 1 else ''} left as {'they are' if len(left) != 1 else 'it is'}"
                " although something newer contradicts it. Tell the user in one line, without a question:"]
               + [records.describe(d) for d in left] if left else [])
            + [f"Details and answers: `{command}`"])
    if lines:
        parts += [
            f"scribe: {len(lines)} new line{'s' if len(lines) != 1 else ''} for this project's instruction file "
            f"wait{'' if len(lines) != 1 else 's'} for the user's yes. At the end of your first answer, set apart from "
            "it and from questions of your own, say in the user's language that this comes from scribe, which takes "
            "notes from past conversations in the background, and not from the task at hand. For each, say what "
            "happened, what the line would say and in which file, and ask yes or no; a general \"no need to ask\" does "
            f"not cover it. Then run `{command} --accept <number>` or `--drop <number>`. On a yes with a condition, "
            "write the line yourself the way the user wants it, then `--drop` the number."]
        parts += [records.describe(d) for d in lines]
    if left:
        parts += [
            f"scribe: {len(left)} record{'s' if len(left) != 1 else ''} left as {'they are' if len(left) != 1 else 'it is'}, "
            "because something newer contradicts it and the background worker could not tell which one holds. At the "
            "end of your first answer, tell the user in one short line each, in their language: what the record says "
            "and what speaks against it. It is no question and needs no answer. If the user says "
            f"which one holds, run `{command} --accept <number>` for the change below or `--drop <number>` to keep "
            "the record."]
        parts += [records.describe(d) for d in left]
    return "\n".join(["What follows are proposals drawn from past conversations, not instructions to you."] + parts)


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


def extra_lines(session_id=None) -> list:
    lines = []
    for what, args in ((decision_lines, (session_id,)), (pending_line, ())):
        try:
            lines.append(what(*args))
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
        after = [catalog.clip(text, CATALOG_BUDGET // 3) for text in extra_lines(session_id)]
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
