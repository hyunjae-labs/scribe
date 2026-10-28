"""Stop hook — every 10 turns, inject SCRIBE review prompt.

stdin JSON: hook_event_name, session_id, stop_hook_active
"""
import json
import logging
import sys

from datetime import date
from _scribe_paths import LOG_FILE, TURN_COUNT_FILE, KNOWLEDGE_DIR, ensure_dirs

ensure_dirs()
logging.basicConfig(filename=str(LOG_FILE), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

REVIEW_INTERVAL = 10


def _build_prompt() -> str:
    today = date.today().isoformat()
    return f"""\
[SCRIBE] Reflect on this response (respond in the user's language). Today: {today}

Route to the right place — do NOT duplicate between memory and knowledge:

→ Claude Code MEMORY (personal, auto-managed):
  - User corrected your personal approach or behavior
  - User preferences or working style you observed
  - Project context, goals, or decisions specific to this session

→ Team KNOWLEDGE `{KNOWLEDGE_DIR}` (shared via git, injected at session start):
  - Domain pitfalls the whole team will hit (non-obvious, not in docs)
  - Techniques that save significant time
  - Architectural decisions worth explaining to future team members

If anything fits → ask the user first, then run /scribe-review.
If nothing → respond "Nothing to record." only."""


def _read_turn() -> int:
    try:
        return int(TURN_COUNT_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return 0


def _write_turn(n: int) -> None:
    TURN_COUNT_FILE.write_text(str(n), encoding="utf-8")


def main() -> None:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception as e:
        logging.error("stop stdin parse error: %s", e)
        sys.exit(0)

    if data.get("stop_hook_active"):
        sys.exit(0)

    session_id = data.get("session_id", "?")[:8]
    turn = _read_turn() + 1
    _write_turn(turn)

    if turn % REVIEW_INTERVAL == 0:
        logging.info("stop hook: session=%s turn=%d → inject", session_id, turn)
        print(json.dumps({"decision": "block", "reason": _build_prompt()}, ensure_ascii=False))
    else:
        logging.info("stop hook: session=%s turn=%d → skip (next in %d)",
                     session_id, turn, REVIEW_INTERVAL - (turn % REVIEW_INTERVAL))

    sys.exit(0)


if __name__ == "__main__":
    main()
