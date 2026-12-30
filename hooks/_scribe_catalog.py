"""The lists of notes that session start puts in front of a session.

Claude Code shows a hook's output whole up to 10,000 characters and counts every hook by
itself; of a longer one it shows only the beginning. So this project's notes and the
shared ones come from two hooks, session_start.py and session_start_shared.py: however
many shared notes there are, the project's keep their room. The two run at the same time.
Each finds out from the files alone what it lists and which of them explains the notes.
"""
import json
import os
import sys
from pathlib import Path

import _scribe_core as core
from _scribe_paths import CATALOG_BUDGET

WIDTHS = (150, 100, 60)  # of the descriptions, the first that fits
HOW_TO = ("## How to use the scribe notes\n"
          "Open a note with Read when its line fits the task, and name the file when you answer from it; find others "
          "with /scribe-search (or grep). "
          "Status claims (\"fixed\", \"works\", a version) date from `updated:`: check them against the code before "
          "acting on them. Correct a wrong one, set `updated:` to today, mark unchecked claims \"(unverified)\".")
# Only where lore is: others would read in the answers that it is missing
LORE = ("When they lack the answer or give a decision without the reason that is asked for, search the past "
        "conversations with lore, if it is installed, before you answer that nothing was found. ")
TITLES = {"project": "## scribe notes of this project", "shared": "## scribe notes shared by all projects"}


def units(text):
    """The length of a text as Claude Code counts it, in UTF-16 units: an emoji has two."""
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def clip(text, limit, more="\n…"):
    """A text of at most ``limit`` units, cut at a line end if that keeps most of the room;
    ``more`` stands for the rest."""
    if units(text) <= limit:
        return text
    room = limit - units(more)
    if room <= 0:
        return ""
    raw = text.encode("utf-16-le", "surrogatepass")
    start, line_end, _ = raw[:2 * room + 2].decode("utf-16-le", "ignore").rpartition("\n")
    if not line_end or 2 * units(start) < room:
        start = raw[:2 * room].decode("utf-16-le", "ignore")
    return start.rstrip() + more


def read_notes(folder):
    notes = []
    if not folder.is_dir():
        return notes
    for f in folder.glob("*.md"):
        if f.name.upper() in core.SKIP:
            continue
        try:
            text = f.read_text(encoding="utf-8-sig")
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


def load(dirs):
    """{scope: (the notes to list, newest first; how many superseded ones are left out)}. A
    note can supersede one of the other scope, so both hooks read both folders."""
    found = {scope: read_notes(Path(dirs.folder(scope))) for scope in ("project", "shared")}
    hidden, first = core.superseded(found["project"] + found["shared"]), {"project": 0, "shared": len(found["project"])}
    shown = {scope: [n for i, n in enumerate(notes, first[scope]) if i not in hidden] for scope, notes in found.items()}
    return {scope: (shown[scope], len(found[scope]) - len(shown[scope])) for scope in found}


def how_to(dirs, lists, scope):
    """The instructions, for the one output that has them: the project's if it has notes or a map."""
    in_project = bool(lists["project"][0] or (core.read_map(dirs.project) or ("", ""))[1])
    if in_project != (scope == "project"):
        return ""
    return HOW_TO.replace("Status claims", LORE + "Status claims", 1) if os.path.isfile(core.lore_db()) else HOW_TO


def _line(note, width):
    desc = note["desc"]
    if not width or not desc or desc == note["stem"]:
        return f"- {note['stem']}"
    if len(desc) > width:
        desc = desc[:width - 1].rstrip() + "…"
    return f"- {note['stem']}: {desc}"


def note_lines(notes, room):
    """One line for each note, in ``room`` units with the line breaks before them. What cannot
    be seen here is hardly ever opened, so every title comes before any description: these get
    shorter first, then only the newest notes keep one, and then the oldest titles go."""
    def size(lines):
        return sum(units(line) + 1 for line in lines)

    for width in WIDTHS:
        lines = [_line(n, width) for n in notes]
        if size(lines) <= room:
            return lines
    lines = [_line(n, 0) for n in notes]
    left = room - size(lines)
    if left >= 0:
        for i, note in enumerate(notes):
            line = _line(note, WIDTHS[-1])
            left -= units(line) - units(lines[i])
            if left < 0:
                break
            lines[i] = line
        return lines
    more, kept = "… %d older notes not listed: /scribe-search <word> finds them.", []
    left = room - size([more % len(notes)])
    for line in lines:
        left -= units(line) + 1
        if left < 0:
            break
        kept.append(line)
    return kept + [more % (len(notes) - len(kept))]


def note_list(dirs, lists, scope, room):
    """One scope's notes under a title that says what and where they are; "" without any."""
    notes, hidden = lists[scope]
    if not notes:
        return ""
    head = f"{TITLES[scope]}: `{dirs.label(dirs.folder(scope))}/<name>.md` ({len(notes)})"
    if hidden:
        head += (f"\n({hidden} superseded note{'s' if hidden != 1 else ''} omitted — "
                 "`scribe.py search --include-superseded` shows history)")
    return "\n".join([head] + note_lines(notes, room - units(head)))


def join(parts):
    return "\n\n".join(p for p in parts if p)


def emit(text):
    """Print a SessionStart hook's output, never more than fits; nothing when it is empty."""
    text = clip(text.encode("utf-8", "replace").decode("utf-8"), CATALOG_BUDGET)  # half an emoji would not print
    if not text:
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows pipes default to the local code page
    except Exception:
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}},
                     ensure_ascii=False))
