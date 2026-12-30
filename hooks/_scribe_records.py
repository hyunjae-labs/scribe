"""What the background worker may write, and how: notes, this project's auto memory,
and the changes that wait for the user.

Every change to an existing record goes through ``edit_record``, so these limits
hold whatever the model answers:

- it replaces text that occurs exactly once, and the original is copied to a
  history folder first;
- text that forbids something or quotes the user stays as it is, unless the caller
  says that the user ``agreed``: newer words of the user are behind the change
  (_scribe_curator), or their yes (``scribe.py decide``). Every line for CLAUDE.md
  waits for that yes;
- new text in a memory carries the user's words that ask for it;
- nothing that looks like a credential is written.

The global CLAUDE.md is only read, to leave out what it already says.

stdlib only, Python 3.8+.
"""
import codecs
import collections
import json
import os
import re
import shutil
import subprocess
import time
import unicodedata

import _scribe_core as core
import _scribe_worker as worker

KEEP_VERSIONS = 20      # originals kept per record
MAX_INDEX_LINE = 120    # characters of one line in the memory index
LOADED_LINES, LOADED_BYTES = 200, 25000  # how much of the index a session starts with
MAX_QUOTE = 200         # characters of the user's words kept next to a rule
SHOW_AT_ONCE = 3        # waiting changes shown in one session start
SHOW_DAYS = 7           # days a line for CLAUDE.md is shown on; after that it only waits in `scribe.py decide`
TELL_TRIES = 5          # session starts that offer a record left as it is, until one gets to an answer
MEMORY_TYPES = ("feedback", "user", "project", "reference")
INSTRUCTION_FILES = ("CLAUDE.MD", "CLAUDE.LOCAL.MD", "AGENTS.MD", "GEMINI.MD")
SMALL_CHANGE = 200      # characters; a bigger cut may not take more than half of a record

SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:sk|pk|rk)[-_](?=[\w-]*\d)[\w-]{16,}|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[\w-]{30,}|\bxox[abprs]-[\w-]{10,}"
    r"|\b(?:npm|hf)_[A-Za-z0-9]{30,}|\b(?:glpat-|ya29\.|SG\.)[\w.-]{16,}|\beyJ[\w-]{10,}\.[\w-]{10,}\."
    r"|(?i:\bbearer\s+(?=[\w.~+/=-]*\d)[\w.~+/=-]{16,})|://[^\s/:@]+:[!%&()+-.0-;=A-_a-z|~]{3,}@"
    # After a quoted key (JSON, Python, `code`) the value is quoted too or has a digit: "`token`: identifies
    # the session" only describes a field.
    r"|(?i:(?:password|passwd|passphrase|(?:api|access|private)[_-]?key|secret|token)\b|비밀번호)"
    r"(?:\s*[:=]\s*|[\"'`]\s*[:=]\s*(?=[\"'`]|[^\s\"'`<{$]*\d))"
    r"(?![\"'`]?(?i:required|expired|missing|invalid|unknown|optional|refresh|manage[dr]|rejected|revoked|changed|default"
    r"|hidden|redacted|disabled|enabled|stored|needed|string|ed25519)(?![^\s.,;)\"'`}\]]))[\"'`]?[^\s\"'`<{$]{6,}")

# An e-mail address, or a number as long as those of phones, cards, accounts and passports; a date is none.
PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.\w|(?<![\d-])(?!\d{4}-\d\d-\d\d(?!\d))(?:\d[ .-]?){7,}|\b[A-Z]{1,2}\d{6,}")

# Text that forbids something, or that holds the user's own words (a quotation next to a
# date or to a mention of the user), in the common wordings: "the call never returned" is
# a fact that may be corrected, "never call it" is a rule. The prompt asks the model to
# leave both kinds alone in any language; this check does not depend on it.
_START = r"(?:^|[.:;!?>#|+]|-\s|\[[ x]\])\s*"  # of a sentence, a list item, a heading or a table cell
FORBIDS = re.compile(
    r"\b(?:must|should|shall)(?: not| never|n['’]t)\b|\b(?:not allowed|forbidden|prohibited)\b"
    r"|\bunder no circumstances\b|\b(?:or|but) (?:do not|don['’]t)\b|" + _START + r"avoid\b"
    r"|(?:" + _START + r"|[,()\[\"“—–]\s*|\b(?:please|and|then|so)\s*)(?:never|do not|don['’]t)\b"
    r"|금지|절대(?! ?(?:경로|값|좌표|주소|위치|시각|시간|온도|크기|단위|적))|하지 ?(?:마|말)|말 ?것"
    r"|지 마(?![가-힣])|지 ?마(?:라|세요|십시오|시오|요)|지 ?말(?:라|자|아야|아라)"
    r"|지 ?않기(?![가-힣]| 때문)|(?<![화측표정전후단양평장반])면 안 ?(?:된|돼|되|됨)"
    r"|禁止|絶対(?!パス|値|座標|的|位置|アドレス|参照|URL)|しないで|ないこと(?=[。、！!」）（()\s]|$|に(?:する|した|なっ))"
    r"|てはいけない|てはならない|(?:[くつぬむるぐぶ]|(?<!よ)う|(?<!で)す)な(?=[。！!」]|$)"
    r"|严禁|(?<![恨舍巴怪了])不得(?![不已了])|请勿|切勿|不准|不许|不可以|不要(?=[\u4e00-\u9fff])"
    r"|(?:^|[，。；：！\s])别(?![的人名处])"
    r"|\b(?:verboten|interdite?s?|prohibid[oa]s?|proibid[oa]s?|vietat[oa]|запрещ\w+|нельзя)\b"
    r"|" + _START + r"(?:niemals|nie|ne (?:pas|jamais)|nunca|jamais|никогда)\b", re.I)
_EMPHASIS = re.compile(r"\*+|(?<!\w)_+|_+(?!\w)")


def forbids(text):
    return bool(FORBIDS.search(_EMPHASIS.sub("", text)))


def _quotation(start, inside, end):
    """Four characters between the marks, or two when none is ASCII ("짧게")."""
    return r"%s(?:%s{4,}|[^\n\x00-\x7f”’」』»“]{2,3})%s" % (start, inside, end)


_QUOTATION = "(?:%s)" % "|".join(_quotation(*marks) for marks in (
    ('"', r'[^"\n]', '"'), ("“", r"[^”\n]", "”"), (r"(?<!\w)'", r"(?:[^'\n]|\b'\b)", r"'(?!\w)"),
    ("‘", r"[^’\n]", "’"), ("「", r"[^」\n]", "」"), ("『", r"[^』\n]", "』"), ("«", r"[^»\n]", "»"),
    ("„", r"[^“”\n]", "[“”]")))
_DATE = r"\d{4}-\d{2}-\d{2}"
QUOTED = re.compile(r"^\s*>|" + _QUOTATION)
SAID = re.compile(r"\b(?:user|owner|(?:be)?nutzer(?:in)?|usuari[oa]|utilisat(?:eur|rice)|utente)\b|пользовател"
                  r"|사용자|원문|ユーザー|用户|用戶", re.I)
DATED_QUOTE = re.compile(r"%s[\s:,)]{1,3}%s|%s[\s,(]{1,3}%s|\(user, %s:"  # the last one: _backing
                         % (_DATE, _QUOTATION, _QUOTATION, _DATE, _DATE))
_SAID_ON = re.compile(r"(%s)[\s:,)]{1,3}%s|%s[\s,(]{1,3}(%s)|\(user, (%s):"  # the same, with the date apart
                      % (_DATE, _QUOTATION, _QUOTATION, _DATE, _DATE))
_LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s")
_FENCE = re.compile(r"(?:```|~~~)[^`]*$")
_SENTENCE_END = re.compile(r"[.!?。！？][\"”'’)\]*_`]*$")


class NeedsUser(Exception):
    """The change is allowed only when the user is behind it. ``rules`` are the passages
    it would change that forbid something or quote the user, ``bans`` the headings that
    forbid something and that new text would stand under."""

    def __init__(self, rules=(), bans=()):
        super().__init__("new text would stand under \"%s\" and read as forbidden: put it elsewhere"
                         % "\", \"".join(bans) if bans else "changes %s" % " / ".join(rules) if rules
                         else "removes more than half of the text")
        self.rules, self.bans = list(rules), list(bans)


# ---------------------------------------------------------------- where things are

def _repo_root(project):
    """The main checkout of the project's repository, since Claude Code keeps one
    memory for its worktrees and subfolders; outside git, the folder itself."""
    project = os.path.realpath(project)
    try:
        proc = subprocess.run(["git", "-C", project, "rev-parse", "--git-common-dir", "--show-toplevel"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              encoding="utf-8", errors="replace", timeout=10,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return project
    lines = proc.stdout.splitlines()
    if proc.returncode or len(lines) != 2:
        return project
    common = os.path.realpath(os.path.join(project, lines[0]))
    return os.path.dirname(common) if os.path.basename(common) == ".git" else os.path.realpath(lines[1])


def _folder_name(path):
    """Claude Code's name for a path under projects/: every UTF-16 unit that is not
    an ASCII letter or digit becomes a hyphen."""
    return "".join(c if c.isascii() and c.isalnum() else "-" * (len(c.encode("utf-16-le")) // 2)
                   for c in path)


def _settings(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def memory_dir(project):
    """The folder of Claude Code's auto memory for this project, or "" when memory is
    off or the folder is not there: nothing would read what is written then."""
    if os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "").strip().lower() in ("1", "true", "yes", "on"):
        return ""
    project, config = str(project), core.config_dir()
    enabled, custom = True, ""
    for i, path in enumerate((os.path.join(config, "settings.json"),
                              os.path.join(project, ".claude", "settings.json"),
                              os.path.join(project, ".claude", "settings.local.json"))):
        data = _settings(path)
        if isinstance(data.get("autoMemoryEnabled"), bool):
            enabled = data["autoMemoryEnabled"]
        folder = data.get("autoMemoryDirectory")
        folder = os.path.expanduser(folder.strip()) if isinstance(folder, str) else ""
        # Claude Code takes only absolute paths. A repository's own settings may only
        # point at a folder that already is a memory.
        if os.path.isabs(folder) and (i == 0 or os.path.isfile(os.path.join(folder, "MEMORY.md"))):
            custom = folder
    if not enabled:
        return ""
    if custom:
        return custom if os.path.isdir(custom) else ""
    name = os.environ.get("CLAUDE_CODE_PROJECT_DIR_NAME", "").strip()
    root = _repo_root(project)
    names = [name] if name else [_folder_name(unicodedata.normalize(form, root) if form else root)
                                 for form in ("", "NFC", "NFD")]
    for name in names:
        folder = os.path.join(config, "projects", name, "memory")
        if os.path.isdir(folder):
            return folder
    return ""


def global_rules():
    return os.path.join(core.config_dir(), "CLAUDE.md")


def _same_file(a, b):
    """Also when a path is written in another case, which most Macs and Windows ignore."""
    try:
        return os.path.samefile(a, b)
    except OSError:  # one of them does not exist
        return os.path.realpath(a).lower() == os.path.realpath(b).lower()


def _project_rule_files(project):
    """The instruction files of the project itself; never the global one, which is
    also .claude/CLAUDE.md of the home folder."""
    paths = [os.path.join(str(project), *rel) for rel in
             (("CLAUDE.md",), (".claude", "CLAUDE.md"), ("AGENTS.md",), ("CLAUDE.local.md",))]
    return [p for p in paths if not _same_file(p, global_rules())]


def rule_file(project):
    """Where a line for every session of this project goes."""
    files = _project_rule_files(project)
    shared = [p for p in files if not p.endswith("CLAUDE.local.md")]
    return next((p for p in shared if os.path.isfile(p)), files[0])


def rule_texts(project):
    """[(label, text)] of the instruction files every session here already reads. What
    an earlier one says word for word (AGENTS.md is often a copy) is left out."""
    out, seen, said_before = [], set(), set()
    dirs = core.Dirs(project=str(project))
    for path in _project_rule_files(project) + [global_rules()]:
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        try:
            with open(path, encoding="utf-8-sig") as f:
                lines = f.read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        out.append((dirs.label(path), "\n".join(l for l in lines if not l.strip() or l.strip() not in said_before)))
        said_before.update(l.strip() for l in lines)
    return out


def history_dir(dirs, scope):
    """Where originals are kept. Not among the notes: a search must not find them."""
    return os.path.join(dirs.shared, ".history") if scope == "shared" \
        else os.path.join(dirs.scribe, "history", scope)


# ---------------------------------------------------------------- files

def _leaves(path, folder):
    """Whether a path is a link to a file outside a folder. One that came with a
    repository can point anywhere."""
    real, folder = os.path.realpath(path), os.path.realpath(folder)
    return os.path.normcase(real) != os.path.normcase(folder) and not core._under(real, folder)


def write_text(path, text):
    """Replace a file in one step. A link keeps pointing at the changed file, and the
    file keeps its line ends and its byte order mark."""
    path = os.path.realpath(path)
    try:
        with open(path, "rb") as f:
            first = f.readline()
    except FileNotFoundError:
        first = b""
    newline = "\r\n" if first.endswith(b"\r\n") else "\n"
    encoding = "utf-8-sig" if first.startswith(codecs.BOM_UTF8) else "utf-8"
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding=encoding, newline=newline) as f:
        f.write(text)
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)


def keep_original(path, folder):
    """Copy a record to its history folder before it changes. Returns the copy."""
    os.makedirs(folder, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    base, n = "%s.%s" % (stem, time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())), 0
    while os.path.exists(os.path.join(folder, "%s-%02d.bak" % (base, n))):
        n += 1
    copy = os.path.join(folder, "%s-%02d.bak" % (base, n))  # the names sort by age
    shutil.copyfile(path, copy)
    versions = sorted(name for name in os.listdir(folder) if name.startswith(stem + ".2") and name.endswith(".bak"))
    for old in versions[:-KEEP_VERSIONS]:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:  # the worker of another project was faster
            pass
    return copy


def known_since(path, folder, rule):
    """The day since which a record says something: the ``updated:`` of its oldest version, back
    from now without a gap, that has the passage or description ``rule``. An edit of something
    else does not make a rule newer."""
    stem = os.path.splitext(os.path.basename(path))[0]
    kept = sorted((n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
                   if n.startswith(stem + ".2") and n.endswith(".bak")), reverse=True)
    since = ""
    for name in [""] + kept:
        version = os.path.join(folder, name) if name else path
        with open(version, encoding="utf-8-sig") as f:
            head, body = _split(f.read())
        meta = core.parse(head)[0]
        if plain(rule) not in map(plain, passages(body) + [meta.get("description") or ""]):
            break
        day = re.match(_DATE, meta.get("updated") or "")
        stamp = name[len(stem) + 1:]
        if name:
            since = day.group() if day else "-".join((stamp[:4], stamp[4:6], stamp[6:8]))
        else:  # a rule written by hand may have left ``updated:`` as it was
            since = max(day.group() if day else "", time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path))))
    return since or time.strftime("%Y-%m-%d")


def one_line(text):
    return " ".join(str(text or "").split())


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")[:80].strip("-")


def is_reserved(stem):
    """Whether a file of this name is no note: the map, an index, a log, an instruction file.
    Most Macs and Windows take map.md for MAP.md."""
    return (stem + ".md").upper() in core.SKIP or (stem + ".md").upper() in INSTRUCTION_FILES


def scalar(value):
    """A one-line front matter value, quoted when plain text would read back wrong."""
    value = one_line(value)
    if re.search(r":(?: |$)| #", value) or value[:1] in tuple("\"'[]{}&*!|>%@`#,?-"):
        return '"%s"' % value.replace("\\", "\\\\").replace('"', '\\"')
    return value


def _split(text):
    """(front matter with its closing ---, the rest); ("", text) without one."""
    lines = text.splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                return "".join(lines[:i + 1]), "".join(lines[i + 1:])
    return "", text


def _set_fields(head, fields):
    """Front matter with these top-level keys set; none stays none."""
    if not head:
        return head
    lines = head.splitlines(keepends=True)
    for key, value in fields.items():
        row = "%s: %s\n" % (key, scalar(value))
        at = next((i for i, line in enumerate(lines[1:-1], 1) if line.partition(":")[0].rstrip() == key), None)
        if at is None:
            lines.insert(len(lines) - 1, row)
            continue
        end = at + 1
        for i in range(end, len(lines) - 1):  # a folded value goes with its key
            if lines[i][:1] in (" ", "\t") and lines[i].strip():
                end = i + 1
            elif lines[i].strip():
                break
        lines[at:end] = [row]
    return "".join(lines)


# ---------------------------------------------------------------- changing a record

def plain(passage):
    return one_line(passage).strip("-*+> ")


def says_the_same(short, passage):
    """Whether a title or a description is the short form of a passage."""
    words, others = (set(re.findall(r"\w{2,}", text.lower())) for text in (short, passage))
    return bool(words) and 2 * len(words & others) > len(words)


def quotations(text):
    return re.findall(_QUOTATION, text)


def quotes_user(text):
    return bool(DATED_QUOTE.search(text) or (SAID.search(text) and QUOTED.search(text)))


def said_on(text):
    """The newest date next to a quotation in a passage, or "": another date in it, such as a
    deadline, does not tell when the user said it."""
    return max([date for found in _SAID_ON.finditer(text) for date in found.groups() if date] or [""])


def is_protected(text):
    return forbids(text) or quotes_user(text)


def _open_quotation(text):
    return text.count('"') % 2 == 1 or any(text.count(a) > text.count(b) for a, b in ("“”", "「」", "«»"))


def _passages(text):
    """[(headings, leads, passage)]: the lines of a text, a hard-wrapped sentence or
    quotation put together again, since a rule runs over all of its lines. ``headings``
    are the ones it stands under and ``leads`` the lines ending in ":" that opened the
    lists around it, or the block right after them: under "Never:" the same words are
    another rule."""
    rows, goes_on, code, was_quote = [], False, False, False
    for raw in text.splitlines():
        line = raw.strip()
        inner = line if code else line.lstrip("> ")  # what stands in a block quote
        fence, quote = bool(_FENCE.match(inner)), inner != line
        if goes_on and inner and not fence and not _LIST_ITEM.match(inner) and inner[0] not in "#|" \
                and (was_quote or not quote):
            rows[-1][0] += " " + inner
        elif line:
            rows.append([line, inner or line, len(raw) - len(raw.lstrip()), code or fence])
        code, was_quote = code != fence, quote
        goes_on = bool(inner) and not code and not fence and inner[0] not in "#|" \
            and not (_SENTENCE_END.search(inner) and not _open_quotation(rows[-1][0]))
    out, headings, leads, just_opened = [], [], [], False  # leads: (indent, line)
    for passage, inner, indent, in_code in rows:
        is_item = not in_code and bool(_LIST_ITEM.match(inner))
        if inner[0] == "#" and not in_code:
            level = len(inner) - len(inner.lstrip("#"))
            headings, leads, just_opened = [h for h in headings if h[0] < level] + [(level, passage)], [], False
            out.append(("", "", passage))
            continue
        while is_item and leads and leads[-1][0] >= indent:
            leads.pop()
        if not is_item and not in_code and not indent and not just_opened:
            leads = []
        out.append((" ".join(h for _, h in headings), " ".join(lead for _, lead in leads), passage))
        just_opened = not in_code and passage.rstrip("*_ ").endswith(":")
        if just_opened:
            leads.append((indent if is_item else -1, passage))
    return out


def passages(text):
    return [passage for _, _, passage in _passages(text)]


def lost_protected(old, new):
    """The passages of ``old`` that forbid something or quote the user and that ``new``
    does not have as often, in the same place, any more."""
    def is_rule(headings, leads, passage):  # also what stands under "Never:" or "## Do not"
        return is_protected(passage) or forbids(leads) or forbids(headings)

    kept = collections.Counter(_passages(new))
    return [place[2] for place, times in collections.Counter(_passages(old)).items()
            if kept[place] < times and is_rule(*place)]


def _under_a_ban(old, new):
    """The headings and leads of ``old`` that forbid something and that new text would stand
    under: there a plain fact would read as one more thing not to do."""
    before = _passages(old)
    kept, bans = collections.Counter(before), [passage for _, _, passage in before if forbids(passage)]
    if before and before[0][2].startswith("# ") and before[0][2] in bans:  # the title: nothing stands elsewhere
        bans.remove(before[0][2])
    added = [place for place, times in collections.Counter(_passages(new)).items() if times > kept[place]]
    return [ban for ban in dict.fromkeys(bans) if any(ban in place[0] or ban in place[1] for place in added)]


def _removes_most(old, new, besides=()):
    """Whether more than half of a text goes, not counting the passages ``besides``."""
    def size(words):
        return sum(len(word) * times for word, times in words.items())

    old, new = collections.Counter(old.split()), collections.Counter(new.split())
    old -= collections.Counter(" ".join(besides).split())
    return size(old - new) > max(SMALL_CHANGE, size(old) / 2)


def _backing(quote, date):
    """The user's words, as they stand behind a rule on the same line; without a quote, only that
    the user said it. Both keep the rule from giving way to anything but newer words of the user."""
    if not quote:
        return " (user, %s: asked for this)" % date
    quote = one_line(quote)
    if len(quote) > MAX_QUOTE:
        quote = quote[:MAX_QUOTE - 1].rstrip() + "…"
    return ' (user, %s: "%s")' % (date, quote)


def has_words(text, words):
    if not words[0]:
        return _backing(*words).strip() in one_line(text)
    return '"%s' % one_line(words[0])[:MAX_QUOTE - 1] in one_line(text)


def put_words(text, before, words):
    """The text with the user's (quote, date) behind its first line that is not in ``before``
    and can hold them, or "" when there is none."""
    lines, before, code = text.split("\n"), {line.strip() for line in before.split("\n")}, False
    for i, line in enumerate(lines):
        fence = bool(_FENCE.match(line.strip()))
        if line.strip() and not fence and not code and line.strip() not in before and line.strip()[0] not in "|#":
            lines[i] = line.rstrip() + _backing(*words)
            return "\n".join(lines)
        code = code != fence
    return ""


def _edited(body, edits, add, words=None):
    """The body with each ``old`` (which must occur exactly once; white space may
    differ) replaced by its ``new``, and ``add`` as a paragraph at its end. ``words``,
    the user's (quote, date), go to the end of the first new line that can hold them."""
    changes = []
    for edit in edits:
        old, new = str(edit.get("old") or ""), str(edit.get("new") or "")
        indent = old[:len(old) - len(old.lstrip())]  # stays in the body, before the match
        new = (new[len(indent):] if new.startswith(indent) else new.lstrip()).rstrip()
        pattern = r"\s+".join(re.escape(word) for word in old.split())
        found = [m.span(1) for m in re.finditer("(?=(%s))" % pattern, body)] if pattern else []  # also overlapping
        if len(found) != 1:
            raise ValueError("the text to replace occurs %d times" % len(found))
        start, end = found[0]
        if not new and not body[:start].rpartition("\n")[2].strip() and body[end:end + 1] == "\n":
            start, end = body.rfind("\n", 0, start) + 1, end + 1  # whole lines go with their break
        changes.append((start, end, new))
    out, at = "", 0
    for start, end, new in sorted(changes):
        if start < at:
            raise ValueError("two edits change the same text")
        out, at = out + body[at:start] + new, end
    out += body[at:]
    if add:
        out = out.rstrip() + "\n\n" + add + "\n"
    if not words or not (add or any(new for _, _, new in changes)) \
            or has_words(out, words):
        return out
    return put_words(out, body, words) \
        or out.rstrip() + "\n\n" + _backing(*words).strip() + "\n"  # only a table, code or a heading is new


def clean_edits(edits):
    """The model's edits as [{"old", "new"}]; raises ValueError on another shape."""
    if edits in (None, ""):
        return []
    if not isinstance(edits, list) or not all(isinstance(e, dict) and str(e.get("old") or "").strip()
                                              for e in edits):
        raise ValueError("edits must be a list of {old, new}")
    return [{"old": str(e["old"]), "new": str(e.get("new") or "")} for e in edits]


def edit_record(path, history, edits, add="", fields=None, words=None, agreed=False, dry_run=False,
                project="", replaces=()):
    """Change one record in place, and its line in the memory index with it. ``fields``
    are front matter keys to set, ``words`` the user's (quote, date) behind the change,
    ``project`` whose log says when the index could not follow, ``replaces`` the protected
    passages (the description may be one) that may go because the user said something newer.

    Raises ValueError when the change does not fit, NeedsUser when it touches a
    protected passage, puts text under a heading that forbids something or removes more
    than half of the text and the user has not ``agreed``; a protected description only keeps its text then, as the rest of the
    change does not need it. Returns the path of the kept original ("" on a dry run).
    """
    path = os.path.realpath(path)
    if os.path.basename(path).upper() in INSTRUCTION_FILES:  # a note may be a link to one
        raise ValueError("an instruction file, not a record")
    with open(path, encoding="utf-8-sig") as f:
        head, body = _split(f.read())
    add, fields = str(add or "").strip(), dict(fields or {})
    if not edits and not add:
        raise ValueError("nothing to change")
    if SECRET.search("\n".join([e["new"] for e in edits] + [add] + [str(v) for v in fields.values()]
                               + [str(words[0] or "") if words else ""])):
        raise ValueError("looks like it holds a credential")
    new = _edited(body, edits, add, words)
    if not new.strip():
        raise ValueError("nothing would be left")
    if not agreed:
        rules = lost_protected(body, new)
        bans = _under_a_ban(body, new)
        kept = [rule for rule in rules if rule not in replaces]
        if kept or bans or _removes_most(body, new, [rule for rule in rules if rule in replaces]):
            raise NeedsUser(kept and rules, bans)
        described = core.parse(head)[0].get("description") or ""
        if is_protected(described) and one_line(described) not in replaces:
            fields.pop("description", None)
    if dry_run:
        return ""
    copy = keep_original(path, history)
    write_text(path, _set_fields(head, fields) + new)
    if fields.get("description") or replaces:  # the index line may state a rule that goes
        try:
            _retitle(path, fields.get("description"), history, agreed, replaces)
        except (OSError, ValueError) as e:  # the record is written: an error here would have it written again
            if project:
                worker.log_event(project, "records: the memory index line of %s was not changed: %s"
                                 % (os.path.basename(path), e))
    return copy


# ---------------------------------------------------------------- memory

def index_line(title, name, hook):
    head = "- [%s](%s)" % (one_line(title).replace("[", "(").replace("]", ")"), name)
    hook, room = one_line(hook), MAX_INDEX_LINE - len(head) - 3
    if len(hook) > room:
        hook = hook[:max(0, room - 1)].rstrip() + "…"
    return "%s — %s" % (head, hook) if room > 10 else head


def _index_row(text, name):
    """(start, end) of the index line whose first link is to a memory file, or None."""
    found = re.search(r"^(?:(?!\]\().)*\]\(%s\).*$" % re.escape(name), text, re.M)
    return found.span() if found else None


def write_memory(folder, history, name, kind, title, description, body, words):
    """Add one memory file, with the user's ``words`` (quote, date), and its index line;
    never overwrites. Returns its path."""
    stem, description, body = slug(name), one_line(description), str(body or "").strip()
    if len(stem) < 3 or stem == "memory" or is_reserved(stem) or not description or not body:  # memory.md may be MEMORY.md
        raise ValueError("a memory needs a name, a description and a body")
    if SECRET.search("\n".join((one_line(title), description, body, words[0]))):
        raise ValueError("looks like it holds a credential")
    index = os.path.join(folder, "MEMORY.md")
    try:
        with open(index, encoding="utf-8-sig") as f:
            before = f.read()
    except FileNotFoundError:
        before = ""
    first, _, rest = body.partition("\n")
    text = "---\nname: %s\ndescription: %s\nmetadata:\n  type: %s\n---\n\n%s\n" % (
        stem, scalar(description[:300]), kind if kind in MEMORY_TYPES else "feedback",
        (first.rstrip() + _backing(*words) + "\n" + rest).strip())
    path = os.path.join(folder, stem + ".md")
    if os.path.exists(path):
        raise ValueError("a memory named %s exists" % stem)
    with open(path, "x", encoding="utf-8") as f:
        f.write(text)
    if _index_row(before, stem + ".md"):
        return path
    line = index_line(title or stem.replace("-", " "), stem + ".md", description) + "\n"
    if before.count("\n") < LOADED_LINES and len((before + line).encode("utf-8")) <= LOADED_BYTES:
        with open(index, "a", encoding="utf-8") as f:  # only appended: a session may be editing it
            f.write(("# Memory Index\n" if not before else "" if before.endswith("\n") else "\n") + line)
    else:  # no session gets to the end of an index this long: the new line goes first
        rows = before.splitlines(keepends=True)
        at = next((i for i, row in enumerate(rows) if re.match(r"\s*[-*] \[", row)), len(rows))
        if at and not rows[at - 1].endswith("\n"):
            line = "\n" + line
        keep_original(index, history)
        write_text(index, "".join(rows[:at] + [line] + rows[at:]))
    return path


def _retitle(path, description, history, agreed, replaces=()):
    """Bring the index line of a changed memory file in step with it (a note has none);
    a line that forbids something or quotes the user only when the user ``agreed``, or when
    it only repeats a passage that ``replaces`` lets go. Without a new ``description`` only
    what repeats such a passage changes."""
    folder, name = os.path.split(path)
    index = os.path.join(folder, "MEMORY.md")
    try:
        with open(index, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError:
        return
    row = _index_row(text, name)
    if not row:
        return
    old = text[row[0]:row[1]]
    title = old.partition("[")[2].partition("](")[0]
    hook = one_line(old.partition("](")[2].partition(")")[2]).strip("—–:- …")

    def goes(part):
        return any(says_the_same(part, passage) for passage in replaces)

    if is_protected(old) and not agreed and (not (goes(title) or goes(hook)) or any(
            is_protected(part) and not goes(part) for part in (title, hook))):
        return
    stem = os.path.splitext(name)[0].replace("-", " ")
    if not description:
        if not any(is_protected(part) and goes(part) for part in (title, hook)):
            return
        description = "" if is_protected(hook) and goes(hook) else hook
    if is_protected(title) and goes(title):
        title = stem if not is_protected(stem) else _cut(description, 40) or "changed rule"
    new = index_line(title, name, description)
    if new != old.strip():
        keep_original(index, history)
        write_text(index, text[:row[0]] + new + text[row[1]:])


# ---------------------------------------------------------------- changes that wait for the user

def decisions_file(project):
    return os.path.join(str(project), ".scribe", "decisions.json")


def _is_change(d):
    """Whether an entry has the shape that propose() writes. The file can come with a
    repository or be edited by hand; what describe() does not show is refused here."""
    def texts(*values):
        return all(isinstance(v, str) for v in values)

    fields, edits = d.get("fields") or {}, d.get("edits") or []
    return type(d.get("id")) is int and texts(d.get("record"), d.get("line") or "", d.get("add") or "") \
        and isinstance(fields, dict) and set(fields) <= {"description", "updated", "verified"} \
        and texts(*fields.values()) and isinstance(edits, list) \
        and all(isinstance(e, dict) and texts(e.get("old"), e.get("new")) and e["old"].strip() for e in edits) \
        and texts(d.get("quote") or "", d.get("date") or "", d.get("why") or "") \
        and isinstance(d.get("rules") or [], list) and bool(d.get("line")) != bool(edits or d.get("add"))


def load_decisions(project):
    try:
        with open(decisions_file(project), encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [d for d in data if isinstance(d, dict) and _is_change(d)] if isinstance(data, list) else []


def _update_decisions(project, change):
    """Rewrite the list under its own lock; ``change(items)`` edits it in place."""
    lock = decisions_file(project)[:-len(".json")] + ".lock"
    if not worker.wait_lock(lock):
        raise OSError("the list of waiting changes is in use")
    try:
        items = load_decisions(project)
        result = change(items)
        old = [d for d in items if d.get("state") in ("accepted", "outdated")][:-50]  # declined ones stay: never asked again
        items = [d for d in items if d not in old]
        if os.path.islink(decisions_file(project)):  # came with a repository: not written through
            os.remove(decisions_file(project))
        write_text(decisions_file(project), json.dumps(items, ensure_ascii=False, indent=2) + "\n")
        return result
    finally:
        worker.release_lock(lock)


def _same(a, b):
    return all((a.get(k) or "") == (b.get(k) or "") for k in ("record", "line", "edits", "add"))


def was_declined(project, item, said):
    """Whether the user declined this change, and not before the day (``said``) of the words
    that speak for it now."""
    return any(d.get("state") == "declined" and _same(d, item) and said <= str(d.get("settled") or d.get("t") or "")[:10]
               for d in load_decisions(project))


def close_outdated(dirs, record):
    """Close changes that were left once their record was changed and they no longer fit or
    already stand there: there is nothing to tell or to decide any more."""
    def is_moot(item):
        edits, add = item.get("edits") or [], one_line(item.get("add"))
        try:
            _edited(body, edits, "")
        except ValueError:
            return True
        return (not add or add in one_line(body)) and all(
            one_line(e["new"]) not in one_line(e["old"]) and one_line(e["new"]) in one_line(body) for e in edits)

    def change(items):
        for d in items:
            if is_left(d) and is_moot(d):
                d["state"] = "outdated"  # its number is not given to another change

    def is_left(item):
        return item.get("state") == "open" and item.get("record") == record and not item.get("line")

    if any(is_left(d) for d in load_decisions(dirs.project)):
        with open(record_path(dirs, record)[1], encoding="utf-8-sig") as f:
            body = _split(f.read())[1]
        _update_decisions(dirs.project, change)


def propose(project, item):
    """Put a change on the user's list. False when it is already there or was declined."""
    def change(items):
        if any(_same(d, item) and d.get("state") != "outdated" for d in items):
            return False
        number = 1 + max([d["id"] for d in items if type(d.get("id")) is int] or [0])
        items.append(dict(item, id=number, t=worker._now_iso(), state="open", shown=[]))
        return True
    return _update_decisions(project, change)


def _cut(text, width):
    text = one_line(text)
    return text if width is None or len(text) <= width else text[:width - 1].rstrip() + "…"


def describe(item, width=160):
    """One waiting change in one line, whole when ``width`` is None."""
    if item.get("line"):
        what = "add to %s: %s" % (item.get("record"), _cut(item["line"], width))
    else:
        steps = ["replace \"%s\" with \"%s\"" % (_cut(e.get("old"), width), _cut(e.get("new"), width))
                 if one_line(e.get("new")) else "remove \"%s\"" % _cut(e.get("old"), width)
                 for e in item.get("edits") or []]
        if item.get("add"):
            steps.append("add \"%s\"" % _cut(item["add"], width))
        if (item.get("fields") or {}).get("description"):
            steps.append("describe it as \"%s\"" % _cut(item["fields"]["description"], width))
        what = "in %s, %s" % (item.get("record"), "; ".join(steps))
        rules = [r for r in (_cut(r, width) for r in item.get("rules") or []) if r not in what]
        if rules:  # what goes may stand far inside a long text
            what += ". This changes: \"%s\"%s" % ("\", \"".join(rules[:3]),
                                              " and %d more" % (len(rules) - 3) if len(rules) > 3 else "")
    said_by = " (user, %s: \"%s\")" % (item.get("date") or "?", _cut(item["quote"], 80)) if item.get("quote") else ""
    return "%s. %s — %s%s" % (item.get("id"), what, _cut(item.get("why"), width) or "no reason given", said_by)


def waiting(project):
    return [d for d in load_decisions(project) if d.get("state") == "open"]


def due_decisions(project, today, fits=lambda due: True, session=""):
    """The waiting changes this session start shows: a line for CLAUDE.md once a day on SHOW_DAYS
    days, a record that was left as it is until ``told`` says that one ``session`` got to an
    answer with it. One
    that ``fits`` says has no room beside the others is not counted as shown: its turn comes
    at the next session start."""
    def is_due(item):
        shown = item.get("shown") if isinstance(item.get("shown"), list) else []
        if item.get("state") != "open":
            return False
        if item.get("line"):
            return today not in shown and len(shown) < SHOW_DAYS
        return not shown and len(offered(item)) < TELL_TRIES

    def offered(item):
        return item.get("offered") if isinstance(item.get("offered"), list) else []

    if not any(is_due(d) for d in load_decisions(project)):
        return []

    def change(items):
        due = []
        for d in filter(is_due, items):
            if len(due) < SHOW_AT_ONCE and (not due or fits(due + [d])):
                due.append(d)
        for d in due:
            if d.get("line"):
                d["shown"] = (d.get("shown") if isinstance(d.get("shown"), list) else []) + [today]
            else:
                d["offered"] = offered(d) + [str(session)]
        return [dict(d) for d in due]
    return _update_decisions(project, change)


def told(project, session, today):
    """A turn of this session is over: the records it was given to tell of count as shown."""
    def is_told(item):
        return item.get("state") == "open" and not item.get("line") and not item.get("shown") \
            and isinstance(item.get("offered"), list) and str(session) in item["offered"]

    def change(items):
        for d in filter(is_told, items):
            d["shown"] = [today]

    if any(is_told(d) for d in load_decisions(project)):
        _update_decisions(project, change)


def record_path(dirs, record):
    """(scope, path) of a record's "scope/slug" label. What the user is told is what
    changes, so no other path is stored or believed."""
    scope, _, stem = str(record or "").partition("/")
    folder = memory_dir(dirs.project) if scope == "memory" else dirs.folder(scope)
    if scope not in ("memory", "shared", "project") or not folder or not stem \
            or os.path.basename(stem) != stem or (scope, stem.lower()) == ("memory", "memory"):  # the index
        raise ValueError("no such record")
    path = os.path.join(folder, stem + ".md")
    if scope == "project" and _leaves(path, dirs.project) and _leaves(path, folder):
        raise ValueError("a link out of the project")
    return scope, path


def change_record(dirs, item, agreed=False, dry_run=False, replaces=(), words=None):
    """Carry out one change of a record, as the curator puts it. Returns the kept original.
    ``words``, the user's (quote, date), are for a note; a memory gets the quote of the item."""
    scope, path = record_path(dirs, item.get("record"))
    if scope == "memory":
        words = (item["quote"], item.get("date") or "?") if item.get("quote") else None
    return edit_record(path, history_dir(dirs, scope), item.get("edits") or [], item.get("add") or "",
                       item.get("fields"), words, agreed, dry_run, dirs.project, replaces)


def _carry_out(dirs, item):
    """What the user agreed to; returns the changed file."""
    if not item.get("line"):
        fields = item.get("fields") or {}
        if "updated" in fields:  # a rule is as old as the user's yes
            fields = dict(fields, updated=time.strftime("%Y-%m-%d"))
        change_record(dirs, dict(item, fields=fields), agreed=True)
        return record_path(dirs, item.get("record"))[1]
    path = next((p for p in _project_rule_files(dirs.project) if dirs.label(p) == item.get("record")), "")
    if not path:
        raise ValueError("not an instruction file of this project")
    line = one_line(item["line"])
    if _leaves(path, dirs.project):
        raise ValueError("a link out of the project")
    if SECRET.search(line):
        raise ValueError("looks like it holds a credential")
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
        keep_original(path, history_dir(dirs, "rules"))
    except FileNotFoundError:
        text = ""
        os.makedirs(os.path.dirname(path), exist_ok=True)
    write_text(path, text + ("" if text.endswith("\n") or not text else "\n") + line + "\n")
    return path


def settle(dirs, numbers, accept):
    """The user's answer to waiting changes: carry them out, or decline them for good.
    Returns (message lines, all done)."""
    out, ok = [], True

    def change(items):
        nonlocal ok
        for number in numbers:
            item = next((d for d in items if d.get("id") == number and d.get("state") == "open"), None)
            if item is None:
                out.append("%s: no such change is waiting." % number)
                ok = False
                continue
            if accept:
                try:
                    out.append("%s: done, %s" % (number, dirs.label(_carry_out(dirs, item))))
                except (OSError, ValueError) as e:
                    out.append("%s: not changed (%s). Edit %s by hand, then --drop %s."
                               % (number, e, item.get("record"), number))
                    ok = False
                    continue
            else:
                out.append("%s: dropped, will not be proposed again." % number)
            item["state"], item["settled"] = "accepted" if accept else "declined", time.strftime("%Y-%m-%d")
    _update_decisions(dirs.project, change)
    return out, ok
