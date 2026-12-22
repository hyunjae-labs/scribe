"""Incremental background extraction worker for scribe.

Reads only the transcript bytes after a per-session cursor
(``.scribe/cursors/<safe-sid>.json``), asks a headless Claude
(``claude -p --model $SCRIBE_WORKER_MODEL``, default ``haiku``) for strict JSON
candidate notes, verifies them deterministically (no LLM: ``evidence_quote``
must be a literal substring of the extracted transcript slice, whitespace
normalised, and ``source:`` is checked with the same rules as
``scribe.py verify``), and writes accepted candidates to ``.scribe/pending/``.
The second stage, _scribe_curator, turns those into notes; this
module never touches a note itself.

A PID lock (``.scribe/worker.lock``) keeps one worker per project; a stale lock
from a dead PID is recovered. One worker drains its session slice by slice, then
every other session left behind, up to MAX_CHUNKS_PER_RUN model calls. The
cursor is registered before the first call and advances only after a clean one:
a missing ``claude`` CLI or a runner error/timeout leaves it where it was so the
next trigger retries. A slice whose answer is not JSON MAX_PARSE_FAILURES times
is skipped, so it cannot be paid for forever.

stdlib only, Python 3.8+.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

DEFAULT_MODEL = "haiku"
DEFAULT_TIMEOUT = 120
MAX_LINE_BYTES = 8 * 1024 * 1024  # longer JSONL lines are skipped unparsed
MAX_TEXT_CHARS = 12000     # extracted conversation text per model call
MAX_CHUNKS_PER_RUN = 20    # model calls one worker makes before it stops
MAX_PARSE_FAILURES = 3     # non-JSON answers for one slice before it is skipped
LOCK_STALE_SECONDS = 3600  # a lock not refreshed for this long is stale (PID reuse)
MAX_TURN_CHARS = 4000      # cap for one turn's text

CANDIDATE_FIELDS = ("type", "name", "description", "body", "source", "evidence_quote", "supersedes")

_SAFE = re.compile(r"[A-Za-z0-9_-]{1,80}")
_SCRIBE_CLI = None


class RunnerError(Exception):
    """The extraction runner failed (bad CLI exit, timeout, error envelope)."""


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _safe_sid(session_id):
    """A filesystem-safe session id, same convention as _scribe_turns."""
    sid = str(session_id or "").strip()
    if not sid:
        return "unknown"
    if _SAFE.fullmatch(sid):
        return sid
    return hashlib.sha256(sid.encode("utf-8")).hexdigest()[:32]


def log_event(project, message):
    """Append one line to <project>/.scribe/hook.log; never raises."""
    path = os.path.join(str(project), ".scribe", "hook.log")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except OSError:
        pass


# ---------------------------------------------------------------- cursor

def cursor_file(cursors_dir, session_id):
    return os.path.join(str(cursors_dir), _safe_sid(session_id) + ".json")


def load_cursor(cursors_dir, session_id):
    """The stored cursor dict or None. Keys: session_id, transcript_path,
    offset, updated_at, failures."""
    try:
        with open(cursor_file(cursors_dir, session_id), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        offset = max(0, int(data.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        failures = max(0, int(data.get("failures") or 0))
    except (TypeError, ValueError):
        failures = 0
    return {
        "failures": failures,
        "session_id": str(data.get("session_id") or session_id),
        "transcript_path": str(data.get("transcript_path") or ""),
        "offset": offset,
        "updated_at": str(data.get("updated_at") or ""),
    }


def save_cursor(cursors_dir, session_id, transcript_path, offset, failures=0):
    """Atomic write (temp file + os.replace). ``failures`` counts the unparseable
    answers for the slice at ``offset``; it is stored only when not zero."""
    os.makedirs(str(cursors_dir), exist_ok=True)
    path = cursor_file(cursors_dir, session_id)
    data = {
        "session_id": str(session_id),
        "transcript_path": str(transcript_path),
        "offset": int(offset),
        "updated_at": _now_iso(),
    }
    if failures:
        data["failures"] = int(failures)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------- transcript

def extract_turns(event):
    """[(role, text)] from one parsed transcript JSONL event.

    Only user/assistant text blocks are kept; tool calls, tool results, images
    and other non-text blobs are ignored, and so are the turns Claude Code writes
    itself (isMeta, and compaction summaries, which repeat earlier turns).
    """
    if not isinstance(event, dict) or event.get("isMeta") or event.get("isCompactSummary"):
        return []
    role = event.get("type")
    if role not in ("user", "assistant"):
        return []
    message = event.get("message")
    if not isinstance(message, dict):
        return []
    content = message.get("content")
    parts = []
    if isinstance(content, str):
        parts.append(content)
    elif isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text" \
                    and isinstance(item.get("text"), str):
                parts.append(item["text"])
    text = "\n".join(p.strip() for p in parts if p.strip())
    text = text.replace("\x00", "")
    if not text:
        return []
    if len(text) > MAX_TURN_CHARS:
        text = text[:MAX_TURN_CHARS]
    return [(role, text)]


def format_turns(turns):
    return "\n".join("%s: %s" % (role, text) for role, text in turns)


def _skip_rest_of_line(f):
    """Discard the rest of one over-long line; True when its newline was found."""
    while True:
        chunk = f.readline(65536)
        if not chunk:
            return False
        if chunk.endswith(b"\n"):
            return True


def read_new_turns(transcript_path, offset, max_chars=MAX_TEXT_CHARS,
                   max_line_bytes=MAX_LINE_BYTES):
    """Read complete JSONL lines after ``offset`` and extract text turns, up to
    ``max_chars`` of text (tool output does not count towards it).

    A truncated or replaced transcript (offset past the file end) restarts at
    0. A line over ``max_line_bytes`` is skipped unparsed. A last line without
    its newline is still being written and is left for the next run, so the
    cursor only ever lands between complete lines.
    Returns a dict: ok, reset, new_offset, turns, text, lines.
    """
    try:
        size = os.path.getsize(transcript_path)
        f = open(transcript_path, "rb")
    except OSError:
        return {"ok": False, "reset": False, "new_offset": offset, "turns": [],
                "text": "", "lines": 0}
    reset = False
    turns = []
    chars = 0
    lines_used = 0
    with f:
        if offset < 0 or offset > size:
            offset, reset = 0, True
        elif offset > 0:
            f.seek(offset - 1)
            if f.read(1) != b"\n":  # cursor not on a line boundary: start over
                offset, reset = 0, True
        f.seek(offset)
        consumed_to = offset
        while chars < max_chars:
            raw = f.readline(max_line_bytes)
            if not raw:
                break
            if not raw.endswith(b"\n"):
                if len(raw) < max_line_bytes or not _skip_rest_of_line(f):
                    break  # still being written
                consumed_to = f.tell()
                lines_used += 1
                continue
            try:
                event = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                event = None
            new_turns = extract_turns(event)
            add = sum(len(role) + len(text) + 2 for role, text in new_turns)
            if turns and chars + add > max_chars:
                break  # char cap: leave this line for the next run
            turns.extend(new_turns)
            chars += add
            consumed_to = f.tell()
            lines_used += 1
    return {"ok": True, "reset": reset, "new_offset": consumed_to, "turns": turns,
            "text": format_turns(turns), "lines": lines_used}


# ---------------------------------------------------------------- prompt / parse

PROMPT_HEAD = """You extract durable candidate memory notes from a slice of a coding-agent conversation.

Return ONLY a strict JSON array (no prose, no markdown fence). Each item:
{"type": "pitfall|technique|decision", "name": "short slug-like title", "description": "one line: when this note matters", "body": "the rule, why, how to apply", "source": "file path, http(s) URL or lore://<session_id>/<chunk_id>, or empty", "evidence_quote": "verbatim quote from the conversation below", "supersedes": "existing note slug this replaces, or empty"}

Rules:
- Include only what a future session would otherwise get wrong: non-obvious pitfalls, time-saving techniques, architectural decisions. Skip trivia derivable from code or docs.
- evidence_quote MUST be copied verbatim from the conversation slice below. It is checked deterministically; a quote not found there is rejected.
- Leave source empty unless a concrete file path, http(s) URL or lore:// link is clearly supported by the conversation.
- Output [] when nothing qualifies.

Conversation slice:
---
"""


def build_prompt(slice_text):
    return PROMPT_HEAD + slice_text + "\n---"


def parse_candidates(answer):
    """Strict JSON list from the model answer. Raises ValueError otherwise."""
    text = (answer or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ValueError("invalid JSON: %s" % e)
    if not isinstance(data, list):
        raise ValueError("expected a JSON list, got %s" % type(data).__name__)
    return data


# ---------------------------------------------------------------- verification

def _norm_ws(text):
    return " ".join(str(text).split())


def _text(value):
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v).strip() for v in value if str(v).strip())
    return str(value).strip()


def _load_scribe_cli():
    """Import scripts/scribe.py lazily to reuse its source: verifier."""
    global _SCRIBE_CLI
    if _SCRIBE_CLI is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(root, "scripts", "scribe.py")
        spec = importlib.util.spec_from_file_location("_scribe_cli_module", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _SCRIBE_CLI = module
    return _SCRIBE_CLI


def check_source(value, project, lore_db=None):
    """('ok' | 'skipped' | 'broken', detail) using scribe.py's own rules."""
    scribe = _load_scribe_cli()
    if lore_db is None:
        lore_db = os.path.expanduser(os.environ.get("LORE_DB") or scribe.LORE_DB)
    return scribe._check_source(str(value), project, lore_db)


def verify_candidate(cand, slice_norm, project, lore_db=None):
    """Deterministic gate (no LLM, no network): (record or None, reason).

    - name must be non-empty;
    - a non-empty evidence_quote must be a literal substring of the extracted
      transcript slice (whitespace-normalised only), else the candidate is
      rejected as fabricated. An empty quote is kept but marked
      evidence_verified: false;
    - a source: that scribe.py verify would call broken rejects the candidate;
      URL syntax, lore:// shape and existing files/lines pass; free text is
      skipped, as in verify.
    """
    if not isinstance(cand, dict):
        return None, "candidate is not a JSON object"
    record = {key: _text(cand.get(key)) for key in CANDIDATE_FIELDS}
    if not record["name"]:
        return None, "missing name"
    quote = record["evidence_quote"]
    verified = False
    if quote:
        q = _norm_ws(quote)
        if not q or q not in slice_norm:
            return None, "evidence_quote not found in transcript"
        verified = True
    source_status = ""
    if record["source"]:
        status, detail = check_source(record["source"], project, lore_db)
        if status == "broken":
            return None, "broken source: %s (%s)" % (record["source"], detail)
        source_status = status
    record["evidence_verified"] = verified
    record["source_status"] = source_status
    return record, ""


# ---------------------------------------------------------------- pending files

def pending_dir(project):
    return os.path.join(str(project), ".scribe", "pending")


def count_pending(pending_dir_path):
    """(files, candidates) in .scribe/pending/*.json; unreadable files skipped."""
    files = candidates = 0
    try:
        names = sorted(n for n in os.listdir(pending_dir_path) if n.endswith(".json"))
    except OSError:
        return 0, 0
    for name in names:
        try:
            with open(os.path.join(pending_dir_path, name), encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        items = data.get("candidates") if isinstance(data, dict) else data
        if not isinstance(items, list):
            continue
        files += 1
        candidates += len(items)
    return files, candidates


def save_pending(pending_dir_path, session_id, transcript_path, model, records):
    """Atomic write to .scribe/pending/<session-prefix>-<timestamp>.json.

    Never overwrites: an existing name gets a numeric suffix. Never touches
    active notes.
    """
    os.makedirs(pending_dir_path, exist_ok=True)
    prefix = _safe_sid(session_id)[:8]
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    base = "%s-%s" % (prefix, stamp)
    path = os.path.join(pending_dir_path, base + ".json")
    n = 1
    while os.path.exists(path):
        path = os.path.join(pending_dir_path, "%s-%d.json" % (base, n))
        n += 1
    payload = {
        "session_id": str(session_id),
        "transcript_path": str(transcript_path),
        "created_at": _now_iso(),
        "model": model,
        "candidates": records,
    }
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------- PID lock

def read_lock_pid(lock_path):
    try:
        with open(lock_path, encoding="utf-8") as f:
            raw = f.read().strip().split()
        return int(raw[0]) if raw else None
    except (OSError, ValueError):
        return None


def _pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


def _lock_age(lock_path):
    try:
        return time.time() - os.path.getmtime(lock_path)
    except OSError:
        return 0


def refresh_lock(lock_path):
    """Mark this worker's lock as in use (see LOCK_STALE_SECONDS)."""
    try:
        os.utime(lock_path, None)
    except OSError:
        pass


def lock_file(project):
    return os.path.join(str(project), ".scribe", "worker.lock")


def acquire_lock(lock_path):
    """Create worker.lock with this PID. A lock held by a live PID makes this
    return False; a stale lock (dead PID, empty and old, or not refreshed for
    LOCK_STALE_SECONDS) is removed and retried once. Best effort on POSIX and Windows."""
    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    for attempt in range(2):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            try:
                os.write(fd, ("%d\n" % os.getpid()).encode("ascii"))
            finally:
                os.close(fd)
            return True
        except FileExistsError:
            if lock_is_held(lock_path):
                return False
            if read_lock_pid(lock_path) is None and _lock_age(lock_path) < 10:
                return False  # another process may be about to write its PID
            if attempt == 0:
                try:
                    os.remove(lock_path)
                except OSError:
                    return False
                continue
            return False
        except OSError:
            return False
    return False


def release_lock(lock_path):
    """Remove worker.lock only when it holds this process's PID."""
    if read_lock_pid(lock_path) == os.getpid():
        try:
            os.remove(lock_path)
        except OSError:
            pass


def lock_is_held(lock_path):
    pid = read_lock_pid(lock_path)
    return pid is not None and _pid_alive(pid) and _lock_age(lock_path) < LOCK_STALE_SECONDS


# ---------------------------------------------------------------- runner

def resolve_model(model=None):
    return (model or os.environ.get("SCRIBE_WORKER_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL


def default_runner(prompt, model, min_timeout=0):
    """Invoke ``claude -p --model <model>`` headless. The transcript slice is
    untrusted text, so the child gets no tools, no MCP servers and none of the
    user's or project's settings (permission mode, hooks, plugins). Child env
    carries SCRIBE_WORKER=1 so scribe's own hooks would exit immediately.

    Returns the model's answer text. Raises FileNotFoundError when the claude
    CLI is not installed, RunnerError on timeout or a failed CLI response.
    """
    try:
        timeout = int(os.environ.get("SCRIBE_WORKER_TIMEOUT", str(DEFAULT_TIMEOUT)))
    except ValueError:
        timeout = DEFAULT_TIMEOUT
    timeout = max(timeout, min_timeout)
    env = dict(os.environ, SCRIBE_WORKER="1")
    cmd = ["claude", "-p", "--model", model, "--output-format", "json",
           "--no-session-persistence", "--tools", "", "--strict-mcp-config",
           "--setting-sources", ""]
    try:
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                              env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RunnerError("claude CLI timed out after %ss" % timeout)
    if proc.returncode != 0:
        raise RunnerError("claude CLI exited %d: %s"
                          % (proc.returncode, (proc.stderr or "").strip()[:200]))
    out = (proc.stdout or "").strip()
    try:
        envelope = json.loads(out)
    except ValueError:
        return out
    if isinstance(envelope, list):  # verbose output: every event, the result last
        results = [e for e in envelope if isinstance(e, dict) and e.get("type") == "result"]
        envelope = results[-1] if results else envelope
    if isinstance(envelope, dict):
        if envelope.get("is_error"):
            raise RunnerError("claude CLI reported an error: %s"
                              % str(envelope.get("result") or "")[:200])
        result = envelope.get("result")
        if isinstance(result, str):
            return result
    return out


# ---------------------------------------------------------------- processing

def process_session(project, session_id, transcript_path, runner=None, model=None):
    """Extract one slice (one model call) of a session, under the worker lock.

    status: recursion_guard | bad_input | locked | transcript_missing |
    no_new_content | no_text | claude_not_found | runner_timeout |
    runner_error | parse_error | parse_skipped | ok. The cursor advances on
    ``ok``, on ``no_text`` (nothing for a model to see) and on ``parse_skipped``
    (MAX_PARSE_FAILURES unparseable answers for the same slice).
    """
    project = str(project)
    sid = str(session_id or "")
    tpath = str(transcript_path or "")
    if os.environ.get("SCRIBE_WORKER") == "1":
        return {"status": "recursion_guard"}
    if not sid or not tpath:
        return {"status": "bad_input"}
    lock_path = lock_file(project)
    if not acquire_lock(lock_path):
        log_event(project, "worker: session=%s skipped (worker.lock held)" % _safe_sid(sid)[:8])
        return {"status": "locked"}
    try:
        return _process_slice(project, sid, tpath, runner, model)
    finally:
        release_lock(lock_path)


def _process_slice(project, sid, tpath, runner, model):
    """process_session's work; the caller holds the lock."""
    label = _safe_sid(sid)[:8]
    cursors_dir = os.path.join(project, ".scribe", "cursors")
    pending = pending_dir(project)
    cursor = load_cursor(cursors_dir, sid)
    offset = cursor["offset"] if cursor else 0
    failures = cursor["failures"] if cursor else 0
    path_changed = bool(cursor and cursor.get("transcript_path")
                        and cursor["transcript_path"] != tpath)
    if path_changed:
        offset = 0
    read = read_new_turns(tpath, offset)
    if not read["ok"]:
        log_event(project, "worker: session=%s transcript missing: %s" % (label, tpath))
        return {"status": "transcript_missing"}
    if not read["reset"] and not path_changed and read["lines"] == 0 \
            and not read["turns"] and read["new_offset"] == offset:
        return {"status": "no_new_content"}
    if read["reset"] or path_changed:
        log_event(project, "worker: session=%s transcript truncated/replaced; reset offset to 0" % label)
    if not read["text"]:
        save_cursor(cursors_dir, sid, tpath, read["new_offset"])
        log_event(project, "worker: session=%s consumed %d non-text line(s), no text turns"
                  % (label, read["lines"]))
        return {"status": "no_text", "offset": read["new_offset"], "lines": read["lines"]}
    if read["reset"] or path_changed:
        offset = failures = 0

    def keep_cursor():
        # Saved again so updated_at moves: the sweep tries the oldest attempt first.
        save_cursor(cursors_dir, sid, tpath, offset, failures)

    chosen_model = resolve_model(model)
    run = runner or default_runner
    prompt = build_prompt(read["text"])
    try:
        answer = run(prompt, chosen_model)
    except FileNotFoundError:
        log_event(project, "worker: session=%s claude CLI not found; cursor kept at %d"
                  % (label, offset))
        return {"status": "claude_not_found"}
    except subprocess.TimeoutExpired:
        keep_cursor()
        log_event(project, "worker: session=%s runner timed out; cursor kept at %d"
                  % (label, offset))
        return {"status": "runner_timeout"}
    except RunnerError as e:
        keep_cursor()
        timed_out = "timed out" in str(e)
        log_event(project, "worker: session=%s runner %s: %s; cursor kept at %d"
                  % (label, "timed out" if timed_out else "failed", e, offset))
        return {"status": "runner_timeout" if timed_out else "runner_error"}
    except Exception as e:
        keep_cursor()
        log_event(project, "worker: session=%s runner error: %s; cursor kept at %d"
                  % (label, e, offset))
        return {"status": "runner_error"}
    try:
        raw_candidates = parse_candidates(answer)
    except ValueError as e:
        failures += 1
        if failures >= MAX_PARSE_FAILURES:
            save_cursor(cursors_dir, sid, tpath, read["new_offset"])
            log_event(project, "worker: session=%s unparseable JSON: %s; slice skipped after %d tries"
                      % (label, e, failures))
            return {"status": "parse_skipped", "offset": read["new_offset"]}
        keep_cursor()
        log_event(project, "worker: session=%s unparseable JSON: %s; cursor kept at %d"
                  % (label, e, offset))
        return {"status": "parse_error"}
    slice_norm = _norm_ws(read["text"])
    lore_db = os.path.expanduser(os.environ.get("LORE_DB")
                                 or os.path.join("~", ".lore", "lore.db"))
    accepted, rejected = [], []
    for cand in raw_candidates:
        record, reason = verify_candidate(cand, slice_norm, project, lore_db)
        if record is None:
            rejected.append(reason)
        else:
            accepted.append(record)
    saved = None
    if accepted:
        saved = save_pending(pending, sid, tpath, chosen_model, accepted)
    save_cursor(cursors_dir, sid, tpath, read["new_offset"])
    log_event(project, "worker: session=%s %d line(s) -> accepted %d, rejected %d%s"
              % (label, read["lines"], len(accepted), len(rejected),
                 (" [" + "; ".join(rejected) + "]") if rejected else ""))
    return {"status": "ok", "accepted": len(accepted), "rejected": len(rejected),
            "pending_file": saved, "offset": read["new_offset"], "model": chosen_model}


def run_worker(project, session_id="", transcript_path="", runner=None, model=None, curator=None,
               max_chunks=MAX_CHUNKS_PER_RUN, lock_wait=3.0):
    """Drain one session, then every other session whose cursor is behind, then
    turn the pending candidates into notes (unless SCRIBE_AUTO_NOTES is off).

    The session is registered (cursor at 0) before the lock is taken: if this
    worker finds the lock held, dies or fails, the running worker or the next
    SessionStart sweep still finds the session. Stops after ``max_chunks`` model
    calls or on a runner failure, which would only repeat for the next slice.
    Returns {"status": recursion_guard | locked | done, "chunks", "accepted"}.
    """
    project = str(project)
    sid, tpath = str(session_id or ""), str(transcript_path or "")
    if os.environ.get("SCRIBE_WORKER") == "1":
        return {"status": "recursion_guard"}
    if sid and tpath:
        if os.path.isfile(tpath):
            cursors_dir = os.path.join(project, ".scribe", "cursors")
            cursor = load_cursor(cursors_dir, sid)
            if cursor is None or cursor["transcript_path"] != tpath:
                save_cursor(cursors_dir, sid, tpath, 0)
        else:
            log_event(project, "worker: session=%s transcript missing: %s"
                      % (_safe_sid(sid)[:8], tpath))
    lock_path = lock_file(project)
    deadline = time.time() + lock_wait
    while not acquire_lock(lock_path):
        if time.time() >= deadline:
            log_event(project, "worker: session=%s left to the running worker (worker.lock held)"
                      % (_safe_sid(sid)[:8] if sid else "sweep"))
            return {"status": "locked"}
        time.sleep(0.2)
    chunks = accepted = 0
    stopped = set()
    try:
        while chunks < max_chunks:
            # Listed again after every slice: other sessions may have ended meanwhile.
            todo = [item for item in unfinished_sessions(project) if item[0] not in stopped]
            if not todo:
                break
            todo.sort(key=lambda item: item[0] != sid)  # this worker's own session first
            current, path = todo[0]
            refresh_lock(lock_path)
            res = _process_slice(project, current, path, runner, model)
            status = res["status"]
            if status in ("claude_not_found", "runner_timeout", "runner_error"):
                return {"status": "done", "chunks": chunks, "accepted": accepted}
            if status in ("ok", "parse_error", "parse_skipped"):
                chunks += 1
            accepted += res.get("accepted", 0)
            if status not in ("ok", "no_text", "parse_skipped"):
                stopped.add(current)
        else:
            log_event(project, "worker: stopped after %d model call(s); the rest waits for the "
                               "next trigger" % chunks)
        import _scribe_curator
        if _scribe_curator.enabled():
            _scribe_curator.curate(project, runner=curator or runner)
        return {"status": "done", "chunks": chunks, "accepted": accepted}
    finally:
        release_lock(lock_path)


# ---------------------------------------------------------------- hooks side

def worker_script_path():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "scripts", "extract_worker.py")


def spawn_worker(project, session_id="", transcript_path=""):
    """Start scripts/extract_worker.py detached; returns Popen or None. Without a
    session it only sweeps the sessions left behind."""
    if os.environ.get("SCRIBE_WORKER") == "1":
        return None
    if bool(session_id) != bool(transcript_path):
        return None
    cmd = [sys.executable, worker_script_path(), "--project", str(project)]
    if session_id:
        cmd += ["--session", str(session_id), "--transcript", str(transcript_path)]
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "cwd": str(project)}
    if os.name == "nt":
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        kwargs["start_new_session"] = True
    try:
        return subprocess.Popen(cmd, **kwargs)
    except OSError:
        return None


def unfinished_sessions(project):
    """[(session_id, transcript_path)] whose cursor is behind a transcript that
    still exists (e.g. a session that ended without finishing its worker), the
    one attempted longest ago first."""
    cursors_dir = os.path.join(str(project), ".scribe", "cursors")
    out = []
    try:
        names = sorted(os.listdir(cursors_dir))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(cursors_dir, name), encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue
            sid = str(data.get("session_id") or "")
            tpath = str(data.get("transcript_path") or "")
            offset = max(0, int(data.get("offset") or 0))
        except (OSError, ValueError, TypeError):
            continue
        try:
            if sid and tpath and os.path.isfile(tpath) and os.path.getsize(tpath) > offset:
                out.append((str(data.get("updated_at") or ""), sid, tpath))
        except OSError:
            continue
    return [(sid, tpath) for _, sid, tpath in sorted(out)]


def spawn_unfinished(project):
    """SessionStart crash-recovery sweep: spawn one detached worker when any
    cursor is still behind an existing transcript, or candidates still wait to
    become notes; it goes through them in turn.
    Respects a live PID lock. Returns the number of workers spawned (0 or 1)."""
    if os.environ.get("SCRIBE_WORKER") == "1":
        return 0
    if lock_is_held(lock_file(project)):
        return 0
    if not unfinished_sessions(project):
        import _scribe_curator
        if not (_scribe_curator.enabled() and _scribe_curator.queue(project)):
            return 0
    return 0 if spawn_worker(project) is None else 1
