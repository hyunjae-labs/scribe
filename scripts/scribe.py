"""scribe command line, used by the /scribe-search and /scribe-garden skills.

  python3 scripts/scribe.py search [--top 3] [--dir DIR]... TERM [TERM...]
  python3 scripts/scribe.py garden [--days 60] [--stale 30] [--status-words RE]
  python3 scripts/scribe.py garden --done
  python3 scripts/scribe.py lint

The project is --project, else CLAUDE_PROJECT_DIR, else the current directory;
shared notes are SCRIBE_SHARED_DIR, else ~/.claude/scribe/shared. Search, garden
and lint only read, except `garden --done`, which records the date of the run
and drops hit lines older than a year. `lint` exits 1 when a note has a schema
problem.
"""
import argparse
import datetime
import difflib
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "hooks"))
import _scribe_core as core  # noqa: E402

STATUS = (r"\b(fixed|works?|working|broken|not yet|no longer|still|deprecated|TODO|currently|"
          r"as of|latest|v\d+\.\d+(?:\.\d+)?|\d+\.\d+\.\d+)\b")
STOP = {"the", "and", "for", "with", "that", "this", "when", "from", "not", "are", "its", "into",
        "only", "then", "than", "you", "your", "one", "all", "but", "use", "via", "out", "has"}

# Conservative fuzzy fallback: only close spelling neighbours count (difflib ratio).
# Latin words shorter than 6 letters are skipped: short words differ by too few
# edits for a ratio threshold to separate typos from unrelated words.
FUZZY_THRESHOLD = 0.8
FUZZY_MIN_LATIN = 6
FUZZY_MIN_OTHER = 2

# Optional provenance/trust fields (all optional; notes without them stay valid).
CONFIDENCE_VALUES = ("high", "medium", "low")
VERIFIED_VALUES = ("true", "false", "yes", "no")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def squash(text):
    """Lower case, NFC, without spaces, hyphens or underscores: 'Test-Server',
    'test server' and 'testserver' all become 'testserver'."""
    return re.sub(r"[\s\-_]+", "", unicodedata.normalize("NFC", text).lower())


def load(dirs, extra=()):
    """Every note as a dict: scope, stem, path, name, desc, updated, lines."""
    paths = [("shared", os.path.join(dirs.shared, n)) for n in core.note_files(dirs.shared)]
    paths += [("project", os.path.join(dirs.knowledge, n)) for n in core.note_files(dirs.knowledge)]
    for folder in extra:
        for root, subdirs, files in os.walk(folder):
            subdirs[:] = sorted(s for s in subdirs if not s.startswith("."))
            paths += [(dirs.label(folder), os.path.join(root, f))
                      for f in sorted(files) if f.endswith(".md") and f.upper() not in core.SKIP]
    notes, seen = [], set()
    for scope, path in paths:
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        try:
            meta, body = core.read_note(path)
        except (OSError, UnicodeDecodeError):
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        notes.append({
            "scope": scope, "stem": stem, "path": path,
            "name": str(meta.get("name") or stem),
            "desc": " ".join(str(meta.get("description") or meta.get("title") or "").split()),
            "updated": str(meta.get("updated") or meta.get("date") or ""),
            "lines": body,
        })
    return notes


# ---------------------------------------------------------------- search

def usable(term):
    s = squash(term)
    return len(s) >= 2 or (len(s) == 1 and not s.isascii())


def score(note, terms, map_hits):
    """(score, matched terms). Name 6, description 3, body lines 1 each (at most
    5) per term; +4 for each further term matched; +5 per map line that names
    the note and matches a term."""
    name, desc = squash(note["name"] + " " + note["stem"]), squash(note["desc"])
    body = [squash(line) for line in note["lines"]]
    total, matched = 0, []
    for term in terms:
        t = squash(term)
        s = 6 * (t in name) + 3 * (t in desc) + min(5, sum(t in b for b in body))
        if s:
            total += s
            matched.append(term)
    if matched:
        total += 4 * (len(matched) - 1)
    total += 5 * map_hits.get(note["stem"], 0)
    return total, matched


def map_hits(dirs, notes, terms):
    """{stem: number of map lines that match a term and name the note}."""
    found = core.read_map(dirs.project)
    if not found:
        return {}
    out = {}
    for line in found[1].splitlines():
        s = squash(line)
        if not any(squash(t) in s for t in terms):
            continue
        for note in notes:
            if note["stem"] in line:
                out[note["stem"]] = out.get(note["stem"], 0) + 1
    return out


def search(dirs, terms, top, extra):
    terms = [t for t in dict.fromkeys(terms) if usable(t)]
    if not terms:
        return "Give at least one search word (two letters or more, or one letter of a non-Latin script)."
    notes = load(dirs, extra)
    hits = map_hits(dirs, notes, terms)
    entries = []
    exactly_matched = set()
    for n in notes:
        s, matched = score(n, terms, hits)
        exactly_matched.update(matched)
        entries.append({"score": s, "matched": matched, "note": n, "fuzzy": {}})

    # Conservative fuzzy fallback: a term with no exact/substring match anywhere is
    # retried against note words with a strict similarity threshold. Negative
    # queries stay unmatched and strong exact matches are never changed.
    fuzzy_terms = [t for t in terms if t not in exactly_matched]
    if fuzzy_terms:
        lexicons = [_note_words(e["note"]) for e in entries]
        vocab = set()
        for lex in lexicons:
            vocab.update(lex)
        for term in fuzzy_terms:
            close = _fuzzy_vocab(term, vocab)
            if not close:
                continue
            for entry, lex in zip(entries, lexicons):
                best_score, best_word = 0, ""
                for word, ratio in close.items():
                    weight = lex.get(word, 0)
                    if weight:
                        fs = int(round(weight * ratio))
                        if fs > best_score:
                            best_score, best_word = fs, word
                if best_score > 0:
                    if entry["matched"]:
                        entry["score"] += 4  # further matched term, same as score()
                    entry["score"] += best_score
                    entry["matched"].append(term)
                    entry["fuzzy"][term] = best_word

    ranked = sorted((e for e in entries if e["score"] > 0), key=lambda e: -e["score"])
    if not ranked:
        return (f"No note matches any of: {', '.join(terms)}. Try more variants (the user's language "
                "and English, a shorter stem, an abbreviation), then grep the project's record folders.")
    out = [f"Top {min(top, len(ranked))} of {len(ranked)} matching notes "
           f"(searched {len(notes)}; terms: {', '.join(terms)}):"]
    for i, e in enumerate(ranked[:top], 1):
        n = e["note"]
        matched_text = ", ".join(
            f"{m} (fuzzy ≈ {e['fuzzy'][m]})" if m in e["fuzzy"] else m for m in e["matched"]
        )
        out.append(f"{i}. {n['name']} — {n['scope']}, updated {n['updated'] or '?'}, score {e['score']}, "
                   f"matched: {matched_text}")
        out.append(f"   {n['path']}")
        if n["desc"]:
            out.append(f"   {n['desc'][:300]}")
    rest = ranked[top:top + 7]
    if rest:
        out.append("Also matching: " + ", ".join(f"{e['note']['name']} ({e['score']})" for e in rest))
    out.append("Status claims (\"fixed\", \"works\", a version) date from each note's `updated:`; "
               "check them against the code before acting on them.")
    return "\n".join(out)


def _fuzzy_tokens(text):
    """Squashed words for fuzzy matching: Latin 6+ letters, other scripts 2+."""
    out = []
    for raw in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).lower()):
        word = squash(raw)
        if word.isascii():
            if len(word) >= FUZZY_MIN_LATIN:
                out.append(word)
        elif len(word) >= FUZZY_MIN_OTHER:
            out.append(word)
    return out


def _note_words(note):
    """{squashed word: strongest field weight} for fuzzy matching a note."""
    weights = {}
    for word in _fuzzy_tokens(note["name"] + " " + note["stem"]):
        weights[word] = max(weights.get(word, 0), 6)
    for word in _fuzzy_tokens(note["desc"]):
        weights[word] = max(weights.get(word, 0), 3)
    for line in note["lines"]:
        for word in _fuzzy_tokens(line):
            weights[word] = max(weights.get(word, 0), 1)
    return weights


def _fuzzy_vocab(term, vocab):
    """{word: ratio} of vocabulary words whose similarity to term reaches the threshold."""
    t = squash(term)
    min_len = FUZZY_MIN_LATIN if t.isascii() else FUZZY_MIN_OTHER
    if len(t) < min_len:
        return {}
    hits = {}
    for word in vocab:
        if abs(len(t) - len(word)) > max(2, len(t) // 3):
            continue
        sm = difflib.SequenceMatcher(None, t, word)
        if sm.real_quick_ratio() < FUZZY_THRESHOLD or sm.quick_ratio() < FUZZY_THRESHOLD:
            continue
        ratio = sm.ratio()
        if ratio >= FUZZY_THRESHOLD:
            hits[word] = ratio
    return hits


# ---------------------------------------------------------------- garden

def words(text):
    """Words worth comparing: Latin ones of 3+ letters (not stop words), and words
    of 2+ letters in other scripts, where words are shorter."""
    return {w for w in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).lower())
            if (len(w) >= 3 and w not in STOP) or (len(w) >= 2 and not w.isascii())}


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def duplicates(notes):
    pairs = []
    for i, a in enumerate(notes):
        for b in notes[i + 1:]:
            why = []
            na, nb =words(a["stem"].replace("-", " ").replace("_", " ")), \
                words(b["stem"].replace("-", " ").replace("_", " "))
            if len(na & nb) >= 2 and jaccard(na, nb) >= 0.5:
                why.append(f"names share {', '.join(sorted(na & nb))}")
            da, db = words(a["desc"]), words(b["desc"])
            if len(da & db) >= 4 and jaccard(da, db) >= 0.3:
                why.append(f"descriptions overlap {jaccard(da, db):.0%}")
            if why:
                pairs.append((len(why), a, b, why))
    pairs.sort(key=lambda p: -p[0])
    return pairs


def map_report(dirs, notes):
    project = [n for n in notes if n["scope"] == "project"]
    found = core.read_map(dirs.project)
    if not found:
        return [f"- No project map. {len(project)} project notes; draft `.scribe/knowledge/MAP.md` "
                "from the scribe-review template."] if project else []
    rel, text = found
    stems = {n["stem"] for n in notes} | {n["name"] for n in notes}
    out, named = [], set()
    for line in text.splitlines():
        if "→" not in line:
            continue
        tail = line.rsplit("→", 1)[1]  # situation → search words → note
        named |= {n["stem"] for n in notes if n["stem"] in tail or n["name"] in tail}
        for ref in re.findall(r"[A-Za-z0-9][\w.]*[-_][\w.\-]*", tail):
            if ref not in stems:
                out.append(f"- `{rel}` names `{ref}`, which is not a note.")
    missing = [n["stem"] for n in project if n["stem"] not in named]
    if missing:
        out.append(f"- Not on the map: {', '.join(missing[:20])}" + (" …" if len(missing) > 20 else ""))
    return out


def garden(dirs, days, stale, status_words=""):
    notes = load(dirs)
    status = re.compile(STATUS + (f"|{status_words}" if status_words else ""), re.I)
    by_scope = {s: core.read_hits(dirs, s) for s in ("shared", "project")}
    used = {s: core.count(e, days=days) for s, e in by_scope.items()}
    started = {s: next((e.get("t") for e in by_scope[s] if e.get("t")), None) for s in by_scope}
    stale_before = core.now_iso(stale * 86400)[:10]
    old_before = core.now_iso(days * 86400)[:10]
    out = [f"# scribe garden — {core.now_iso()[:10]}",
           f"Notes: shared {sum(n['scope'] == 'shared' for n in notes)} (`{dirs.label(dirs.shared)}`), "
           f"project {sum(n['scope'] == 'project' for n in notes)} (`.scribe/knowledge`)."]

    out.append("\n## 1. Possible duplicates (merge?)")
    pairs = duplicates(notes)
    out += [f"- {a['scope']}/{a['stem']} ↔ {b['scope']}/{b['stem']}: {'; '.join(why)}"
            for _, a, b, why in pairs[:15]] or ["- none found"]

    out.append(f"\n## 2. Status claims to re-check (notes not updated since {stale_before})")
    claims = []
    for n in notes:
        if n["updated"] and n["updated"] >= stale_before:
            continue
        lines = [line.strip() for line in [n["desc"]] + n["lines"] if status.search(line)]
        for line in lines[:3]:
            claims.append(f"- {n['scope']}/{n['stem']} ({n['updated'] or 'no date'}): "
                          f"{line[:140]}{'…' if len(line) > 140 else ''}")
    out += claims[:40] or ["- none"]
    if len(claims) > 40:
        out.append(f"- … {len(claims) - 40} more lines")

    out.append(f"\n## 3. Prune candidates (not opened or updated in {days} days)")
    for scope in ("shared", "project"):
        since = core.days_since(started[scope]) if started[scope] else None
        if since is None or since < days:
            ready = core.now_iso(-(days - (since or 0)) * 86400)[:10]
            out.append(f"- {scope}: not judged yet; Reads are logged since "
                       f"{(started[scope] or core.now_iso())[:10]}, enough from {ready}.")
            continue
        cands = [n for n in notes if n["scope"] == scope and not used[scope].get(n["stem"])
                 and (not n["updated"] or n["updated"] < old_before)]
        out += [f"- {scope}/{n['stem']} (updated {n['updated'] or '?'})" for n in cands] \
            or [f"- {scope}: none"]

    out.append("\n## 4. Project map")
    out += map_report(dirs, notes) or ["- fine"]
    return "\n".join(out)


def _keep(line, first, cut):
    """Keep the log's `start` line and every event from the last year."""
    try:
        e = json.loads(line)
    except ValueError:
        return False
    return isinstance(e, dict) and ((first and e.get("kind") == "start") or str(e.get("t")) >= cut)


def garden_done(dirs):
    cut = core.now_iso(365 * 86400)
    dropped = 0
    for scope in ("shared", "project"):
        folder = dirs.shared if scope == "shared" else dirs.scribe
        if not os.path.isdir(folder):
            continue
        with open(dirs.garden_stamp(scope), "w", encoding="utf-8") as f:
            f.write(core.now_iso() + "\n")
        path = dirs.hits_file(scope)
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            continue
        keep = [line for i, line in enumerate(lines) if _keep(line, i == 0, cut)]
        if len(keep) < len(lines):
            dropped += len(lines) - len(keep)
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(keep)
    return f"Recorded the garden run ({core.now_iso()[:10]}); dropped {dropped} hit lines older than a year."


def _frontmatter_problems(text):
    """Malformed front matter that core.parse would silently skip."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []  # notes without front matter stay valid
    problems, keys, closed = [], set(), False
    for i, line in enumerate(lines[1:], 2):
        if line.strip() == "---":
            closed = True
            break
        if not line.strip() or line[:1] in (" ", "\t"):
            continue  # indented continuation or a legacy triggers block
        if line.startswith("#"):
            continue
        key, sep, _ = line.partition(":")
        if not sep:
            problems.append(f"front matter line {i} has no `key: value` colon")
            continue
        key = key.strip()
        if not key:
            problems.append(f"front matter line {i} has an empty key")
        elif key in keys:
            problems.append(f"front matter key `{key}` is duplicated")
        else:
            keys.add(key)
    if not closed:
        problems.append("front matter has no closing `---`")
    return problems


def _schema_problems(meta, own_names, known_names):
    problems = []
    if "confidence" in meta:
        value = str(meta["confidence"]).strip()
        if value.lower() not in CONFIDENCE_VALUES:
            problems.append(f"confidence `{value}` must be high, medium or low")
    if "verified" in meta:
        value = str(meta["verified"]).strip()
        valid = value.lower() in VERIFIED_VALUES
        if not valid and DATE_PATTERN.match(value):
            try:
                datetime.date.fromisoformat(value)
                valid = True
            except ValueError:
                valid = False
        if not valid:
            problems.append(f"verified `{value}` must be true, false, yes, no or a YYYY-MM-DD date")
    if "source" in meta and not str(meta["source"]).strip():
        problems.append("source is present but empty")
    if "supersedes" in meta:
        raw = str(meta["supersedes"]).strip()
        if raw.startswith("[") and raw.endswith("]"):
            raw = raw[1:-1]
        targets = [t.strip().strip("`") for t in raw.split(",") if t.strip()]
        if not targets:
            problems.append("supersedes is present but empty")
        for target in targets:
            if target in own_names:
                problems.append(f"supersedes `{target}` points to the note itself")
            elif target not in known_names:
                problems.append(f"supersedes target `{target}` is not a known note")
    return problems


def lint(dirs):
    """Check malformed front matter and the optional provenance fields.

    Every note is valid without `source`, `verified`, `confidence` or
    `supersedes`; notes that use them are checked for sane values and for
    `supersedes` targets that exist. Returns (report text, problem count).
    """
    records = []
    paths = [("shared", os.path.join(dirs.shared, n)) for n in core.note_files(dirs.shared)]
    paths += [("project", os.path.join(dirs.knowledge, n)) for n in core.note_files(dirs.knowledge)]
    for scope, path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        meta, _ = core.parse(text)
        records.append({
            "scope": scope, "stem": os.path.splitext(os.path.basename(path))[0],
            "meta": meta, "problems": _frontmatter_problems(text),
        })
    known = set()
    for record in records:
        known.add(record["stem"])
        name = record["meta"].get("name")
        if name:
            known.add(str(name).strip())

    lines = [f"scribe schema lint — {len(records)} notes checked"]
    count = 0
    for record in records:
        own = {record["stem"]}
        name = record["meta"].get("name")
        if name:
            own.add(str(name).strip())
        problems = list(record["problems"])
        if not any("no closing" in p for p in record["problems"]):
            problems += _schema_problems(record["meta"], own, known)
        for problem in problems:
            lines.append(f"- {record['scope']}/{record['stem']}: {problem}")
            count += 1
    if count:
        lines.append(f"{count} schema problem(s) found.")
    else:
        lines.append("No schema problems.")
    return "\n".join(lines), count


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="scribe.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--project", default="")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="rank notes by spelling variants of a topic")
    s.add_argument("terms", nargs="+")
    s.add_argument("--top", type=int, default=3)
    s.add_argument("--dir", action="append", default=[], help="another record folder (recursive)")
    g = sub.add_parser("garden", help="monthly report: duplicates, status claims, prune, project map")
    g.add_argument("--days", type=int, default=60)
    g.add_argument("--stale", type=int, default=30)
    g.add_argument("--status-words", default="",
                   help="regex of more status words, e.g. in the language the notes are written in")
    g.add_argument("--done", action="store_true", help="record the run and trim old hit lines")
    sub.add_parser("lint", help="check front matter and the optional provenance fields")
    args = ap.parse_args(argv)
    dirs = core.Dirs(project=args.project or None)
    if args.cmd == "search":
        print(search(dirs, args.terms, args.top, [os.path.join(dirs.project, d) for d in args.dir]))
    elif args.cmd == "lint":
        report, count = lint(dirs)
        print(report)
        if count:
            sys.exit(1)
    elif args.done:
        print(garden_done(dirs))
    else:
        print(garden(dirs, args.days, args.stale, args.status_words))


if __name__ == "__main__":
    main()
