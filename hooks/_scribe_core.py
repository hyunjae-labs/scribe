"""Core shared by the hooks and scripts/scribe.py: where things live, and reading
notes."""
import json
import os
import re
import sys

SKIP = {"INDEX.MD", "LOG.MD", "MAP.MD"}
FOLDED = (">", ">-", ">+", "|", "|-", "|+")
MAP_FILES = (".scribe/knowledge/MAP.md", ".scribe/MAP.md")


class Dirs:
    """Where scribe keeps things: the project from CLAUDE_PROJECT_DIR (else the
    current directory), shared notes from SCRIBE_SHARED_DIR (else
    ~/.claude/scribe/shared)."""

    def __init__(self, project=None, shared=None):
        self.project = project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        self.scribe = os.path.join(self.project, ".scribe")
        self.knowledge = os.path.join(self.scribe, "knowledge")
        self.cursors = os.path.join(self.scribe, "cursors")    # extraction worker cursor per session
        self.pending = os.path.join(self.scribe, "pending")    # verified candidate notes to review
        self.shared = os.path.expanduser(shared or os.environ.get("SCRIBE_SHARED_DIR")
                                         or os.path.join("~", ".claude", "scribe", "shared"))

    def folder(self, scope):
        return self.shared if scope == "shared" else self.knowledge

    def label(self, path):
        """A short way to show a path: project-relative, ~/..., or as is."""
        for base, prefix in ((self.project, ""), (os.path.expanduser("~"), "~/")):
            rel = os.path.relpath(path, base) if _under(path, base) else None
            if rel:
                return prefix + rel.replace(os.sep, "/")
        return path


def is_throwaway(project):
    """Whether the Claude app made this folder for a single session that was started without one,
    such as a thread of a Claude project. It is deleted with the session, and no other session
    reads the notes or the memory of it."""
    parts = os.path.realpath(str(project)).replace("\\", "/").split("/")
    return ("Claude", "scratch-workspaces") in zip(parts, parts[1:])


def config_dir():
    """Claude Code's own folder."""
    return os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))


def lore_db():
    """Where lore keeps the past conversations of this computer. Without lore there is no such file."""
    return os.path.expanduser(os.environ.get("LORE_DB") or os.path.join("~", ".lore", "lore.db"))


def _under(path, base):
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(base)]) \
            == os.path.abspath(base)
    except ValueError:  # different drives on Windows
        return False


def own_file(path):
    """A path in .scribe/ that is about to be appended to. A link there may have come with a
    repository and can point at any file of the user, so it goes, and its target stays."""
    if os.path.islink(path):
        os.remove(path)
    return path


def hook_input():
    """The JSON object Claude Code hands a hook, UTF-8 on every platform. Raises
    ValueError on broken JSON."""
    raw = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
    data = json.loads(raw) if raw.strip() else {}
    return data if isinstance(data, dict) else {}


# ---------------------------------------------------------------- notes

def unquote(value):
    """A one-line YAML scalar: 'single' ('' is a quote), "double" (only \\" and
    \\\\ unescape), or plain, kept whole (notes' descriptions keep their " #").
    A quoted scalar may end in a # comment. Text after a closing quote that is
    not a comment means the value was never quoted, and it is kept whole."""
    v = value.strip()
    q = v[:1]
    if q in ("'", '"') and len(v) >= 2:
        i = 1
        while i < len(v):
            if q == '"' and v[i] == "\\":
                i += 2
                continue
            if v[i] == q:
                if q == "'" and v[i + 1:i + 2] == "'":
                    i += 2
                    continue
                rest = v[i + 1:].strip()
                if rest and not rest.startswith("#"):
                    return v
                inner = v[1:i]
                return inner.replace("''", "'") if q == "'" else re.sub(r'\\(["\\])', r"\1", inner)
            i += 1
    return v


def parse(text):
    """(meta, body lines). meta maps top-level front matter keys to strings;
    an indented line only continues a folded value (> or |) and is skipped
    otherwise. So a note from before 0.5 still reads: its `triggers:` block is
    skipped, and its `enforce:` and `fix:` keys are kept but nothing uses them."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, lines
    meta, folded = {}, None
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            break
        if not line.strip():
            continue
        if line[:1] in (" ", "\t"):
            if folded:
                meta[folded] = (meta[folded] + " " + line.strip()).strip()
            continue
        folded = None
        if line.startswith("#"):
            continue
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip(), value.strip()
        if value in FOLDED:
            meta[key], folded = "", key
        else:
            meta[key] = unquote(value)
    else:
        return {}, lines
    return meta, lines[i + 1:]


def read_note(path):
    with open(path, encoding="utf-8-sig") as f:  # some Windows editors put a byte order mark first
        return parse(f.read())


def note_files(folder):
    """File names of the notes in a folder (not INDEX, LOG or MAP)."""
    try:
        with os.scandir(folder) as entries:
            return sorted(e.name for e in entries if e.name.endswith(".md")
                          and e.name.upper() not in SKIP and e.is_file())
    except OSError:
        return []


def read_map(project):
    """(relative path, text without front matter) of the project map, or None."""
    for rel in MAP_FILES:
        path = os.path.join(project, *rel.split("/"))
        if os.path.isfile(path):
            try:
                _, body = read_note(path)
            except (OSError, UnicodeDecodeError):
                return None
            return rel, "\n".join(body).strip()
    return None


def supersedes_targets(meta):
    """The note slugs a note's `supersedes:` field names: one slug, a
    comma-separated list, or [a, b]. Blank entries, quotes and backticks are dropped."""
    raw = str(meta.get("supersedes") or "").strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    targets = [t.strip().strip("`\"'").strip() for t in raw.split(",")]
    return [t for t in targets if t]


def superseded(notes):
    """The indexes of the notes that another note supersedes, so callers can hide them.
    Not their stems: a note of the other scope may have the same one.

    Each note is a dict with `stem`, `name` and `meta`. A target is hidden when
    it is reachable through `supersedes:` from a note that nothing supersedes,
    so a chain (a supersedes b, b supersedes c) hides b and c. A cycle (a ↔ b),
    a self-reference or an unknown target hides nothing, so bad input never
    silently removes a note from view.
    """
    by_key = {}
    for i, n in enumerate(notes):
        keys = {n["stem"], str(n.get("name") or "").strip()} - {""}
        for key in keys:
            if key not in by_key:
                by_key[key] = i
            elif by_key[key] != i:
                by_key[key] = None  # two notes answer to this slug: do not guess
    edges = [set() for _ in notes]
    indegree = [0] * len(notes)
    for i, n in enumerate(notes):
        for target in supersedes_targets(n.get("meta") or {}):
            j = by_key.get(target)
            if j is None or j == i or j in edges[i]:
                continue
            edges[i].add(j)
            indegree[j] += 1
    hidden = set()
    stack = [i for i in range(len(notes)) if indegree[i] == 0]
    while stack:
        i = stack.pop()
        for j in edges[i]:
            if j not in hidden:
                hidden.add(j)
                stack.append(j)
    return hidden
