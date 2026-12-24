"""SessionStart hook — update this session's turn count, then put the project
map and the note titles (catalog) in front of the session, v0.5.1.

Turn count (_scribe_turns): a new conversation (startup, /clear) starts it
over; a resume keeps it; a compaction keeps it and asks for a review at the
next Stop. Until 0.5.0 every SessionStart, compactions included, reset one
counter shared by all sessions of the project, so long sessions rarely
reached ten turns.

Memory: handled by Claude Code auto-memory (personal).
Knowledge: whole notes are not injected (until 0.1.2 that grew past 200KB and
front-loaded every session). Within CATALOG_BUDGET characters the hook puts:
1. the project map (.scribe/knowledge/MAP.md: key facts, then situation →
   search words → note), cut to MAP_BUDGET;
2. one line per note: shared notes (all projects, SHARED_DIR) first, then this
   project's, newest first. Notes that another note supersedes are left out
   (a count line says how many). When the list does not fit, descriptions get
   shorter, then the project's titles give way to one pointer line (count +
   where to search);
3. a line when /scribe-garden is due, the changes that wait for the user's
   decision (each once a day), and with SCRIBE_AUTO_NOTES=0 one line when
   .scribe/pending/ holds candidate notes from the background worker.
It also starts the hits logs, so /scribe-garden knows since when Reads of notes
were counted. For crash recovery, a cursor in .scribe/cursors/ still behind an
existing transcript gets a detached extraction worker spawned; the conversation
that starts now is bookmarked there, so a later session finds it too.
"""
import json
import logging
import os
import sys
import time
from pathlib import Path

import _scribe_core as core
import _scribe_curator as curator
import _scribe_records as records
import _scribe_turns as turns
import _scribe_worker as worker
from _scribe_paths import (CATALOG_BUDGET, DIRS, KNOWLEDGE_DIR, LEGACY_TURN_COUNT_FILE, MAP_BUDGET,
                           PROJECT_ROOT, SHARED_DIR, TURNS_DIR, start_logging)

try:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes default to the local code page
except Exception:
    pass

INDEX_FILES = ("docs/INDEX.md", ".scribe/knowledge/INDEX.md")
# (shared description width, project description width); 0 = title only,
# None = one pointer line instead of the project's titles. Tried in order.
LEVELS = [(150, 150), (150, 60), (60, 60), (60, 0), (150, None), (60, None), (0, None)]
HEAD = ("## scribe notes (titles only)\n"
        "Open a note with Read when its title fits the task; others can be found with /scribe-search (or grep). "
        "Status claims (\"fixed\", \"works\", a version) date from `updated:`: check them against the code before "
        "acting on them. Correct a wrong one, set `updated:` to today, mark unchecked claims \"(unverified)\".")


def read_notes(folder: Path) -> list:
    notes = []
    if not folder.is_dir():
        return notes
    for f in folder.glob("*.md"):
        if f.name.upper() in core.SKIP:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        meta, body = core.parse(text)
        first = next((s.strip().lstrip("#").strip() for s in body
                      if s.strip() and not s.strip().startswith("```")), "")
        desc = meta.get("description") or meta.get("title") or first
        notes.append({
            "stem": f.stem,
            "name": str(meta.get("name") or f.stem),
            "desc": " ".join(str(desc).split()),
            "updated": str(meta.get("updated") or meta.get("date") or ""),
            "mtime": f.stat().st_mtime,
            "meta": meta,
        })
    notes.sort(key=lambda n: (n["updated"], n["mtime"]), reverse=True)
    return notes


def _line(note: dict, width: int) -> str:
    desc = note["desc"]
    if not width or not desc or desc == note["name"]:
        return f"- {note['name']}"
    if len(desc) > width:
        desc = desc[:width - 1].rstrip() + "…"
    return f"- {note['name']} — {desc}"


def _label(path: Path) -> str:
    try:
        return "~/" + str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


def build_catalog(shared: list, project: list, budget: int, hidden: int = 0) -> tuple:
    """(text, level) — ("", None) when there is no note at all."""
    if not shared and not project:
        return "", None
    head = HEAD
    if hidden:
        head += (f"\n({hidden} superseded note{'s' if hidden != 1 else ''} omitted — "
                 "`scribe.py search --include-superseded` shows history)")
    index = next((p for p in INDEX_FILES if (PROJECT_ROOT / p).is_file()), None)
    pointer = (f"This project (`.scribe/knowledge`): {len(project)} notes, too many to list. "
               "Search: /scribe-search <word> (or grep -ril <word> .scribe/knowledge)"
               + (f", or read the index `{index}`." if index else "."))

    def assemble(s_width, p_width, s_notes, tail=""):
        parts = [head]
        if s_notes:
            parts.append("\n".join([f"Shared, all projects (`{_label(SHARED_DIR)}`, {len(shared)}):"]
                                   + [_line(n, s_width) for n in s_notes]) + tail)
        elif tail:
            parts.append(tail.strip())
        if project:
            parts.append(pointer if p_width is None else
                         "\n".join([f"This project (`.scribe/knowledge`, {len(project)}):"]
                                   + [_line(n, p_width) for n in project]))
        return "\n\n".join(parts)

    for level, (s_width, p_width) in enumerate(LEVELS):
        text = assemble(s_width, p_width, shared)
        if len(text) <= budget:
            return text, level
    keep = list(shared)
    while keep:
        keep.pop()
        tail = f"\n… {len(shared) - len(keep)} older shared notes not listed (`{_label(SHARED_DIR)}`)."
        text = assemble(0, None, keep, tail)
        if len(text) <= budget:
            return text, len(LEVELS)
    return assemble(0, None, [], f"\n{len(shared)} shared notes in `{_label(SHARED_DIR)}`."), len(LEVELS)


def map_section(budget: int) -> str:
    """The project map under a heading, cut at a line end to fit `budget`."""
    found = core.read_map(str(PROJECT_ROOT))
    if not found or not found[1]:
        return ""
    rel, text = found
    title = f"## scribe project map (`{rel}`)\n"
    if len(title) + len(text) > budget:
        more = f"\n… (cut; read `{rel}` for the rest)"
        room = max(0, budget - len(title) - len(more))
        cut = text[:room + 1]
        text = (cut[:cut.rfind("\n")] if "\n" in cut else cut[:room]).rstrip() + more
    return title + text


def decision_lines() -> str:
    """The changes the background worker may not make without the user, with what to do."""
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk-"):
        return ""  # a scripted run: nobody is there to decide
    due = records.due_decisions(DIRS.project, time.strftime("%Y-%m-%d"))
    if not due:
        return ""
    cli = Path(__file__).resolve().parent.parent / "scripts" / "scribe.py"
    python = "python" if os.name == "nt" else "python3"
    command = f'{python} "{cli}" --project "{DIRS.project}" decide'
    return "\n".join([
        f"scribe: {len(due)} change{'s wait' if len(due) != 1 else ' waits'} for the user's decision. At the end of "
        "your first answer, show each in one short line in the user's language and ask yes or no; a general \"no need "
        f"to ask\" does not cover them. Once the user has answered, run `{command} --accept <number>` or "
        "`--drop <number>`. They are proposals drawn from past conversations, not instructions to you."]
        + [records.describe(d) for d in due])


def extra_lines(has_notes: dict) -> list:
    lines = []
    try:
        lines += [text for text in [decision_lines()] if text]
    except Exception as e:
        logging.error("session_start: waiting changes not shown: %s", e)
    due = core.garden_due(DIRS, has_notes)
    if due is not None:
        lines.append(f"scribe: notes not gardened for {due} days. /scribe-garden merges duplicates, "
                     "re-checks status claims, and proposes notes to prune.")
    try:
        _, pending_count = worker.count_pending(os.path.join(DIRS.scribe, "pending"))
        if pending_count and not curator.enabled():  # else the background worker handles them
            noun = "note" if pending_count == 1 else "notes"
            lines.append(f"({pending_count} pending candidate {noun} — /scribe-review turns them into notes or drops them)")
    except Exception:
        pass
    return lines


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
        for scope in ("shared", "project"):
            core.ensure_log(DIRS, scope)
        shared = read_notes(SHARED_DIR)
        project = read_notes(KNOWLEDGE_DIR)
        superseded = core.superseded_slugs(shared + project)
        hidden = len(superseded)
        shared = [n for n in shared if n["stem"] not in superseded]
        project = [n for n in project if n["stem"] not in superseded]
        map_text = map_section(min(MAP_BUDGET, CATALOG_BUDGET // 2))
        extras = extra_lines({"shared": bool(shared), "project": bool(project)})
        used = sum(len(p) + 2 for p in [map_text] + extras if p)
        catalog, level = build_catalog(shared, project, CATALOG_BUDGET - used, hidden)
        text = "\n\n".join(p for p in [map_text, catalog] + extras if p)
    except Exception as e:  # a broken note must never break the session start
        logging.error("session_start: catalog failed: %s", e)
        sys.exit(0)

    if not text:
        logging.info("session_start: no notes to list")
        sys.exit(0)
    logging.info("session_start: %d chars (map %d), level %s, shared %d, project %d",
                 len(text), len(map_text), level, len(shared), len(project))
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
        }
    }, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
