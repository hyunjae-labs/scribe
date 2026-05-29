"""SessionStart hook — reset turn_count. (Knowledge injection DISABLED, v0.1.2.)

Memory: handled by Claude Code auto-memory (personal).
Knowledge: previously bulk-injected here, but that grew unbounded (~200KB+) and
front-loaded too much context at every session start. Knowledge is now meant to
be pulled on demand via an LLM-wiki catalog/index (e.g. docs/INDEX.md), not pushed
in full. The startup injection is commented out below (preserved for easy re-enable);
the Stop-hook reflection that RECORDS knowledge is unchanged.
"""
import json
import logging
import sys

from _scribe_paths import LOG_FILE, TURN_COUNT_FILE, KNOWLEDGE_DIR, ensure_dirs

ensure_dirs()
logging.basicConfig(filename=str(LOG_FILE), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")


def build_knowledge_context() -> str:
    if not KNOWLEDGE_DIR.exists():
        return ""
    md_files = sorted(KNOWLEDGE_DIR.glob("*.md"))
    parts = []
    for f in md_files:
        content = f.read_text(encoding="utf-8").strip()
        if content:
            parts.append(f"### {f.stem}\n{content}")
    return "\n\n".join(parts)


def main() -> None:
    try:
        sys.stdin.read()
    except Exception:
        pass

    try:
        TURN_COUNT_FILE.write_text("0", encoding="utf-8")
    except Exception:
        pass

    # --- SessionStart knowledge injection DISABLED (v0.1.2) ---
    # Bulk-injecting all knowledge at session start front-loaded too much context.
    # Knowledge is now accessed on demand via an LLM-wiki catalog (e.g. docs/INDEX.md):
    # pull-on-demand, not push-everything. Commented out (NOT deleted) for easy
    # re-enable; build_knowledge_context() is kept above for the same reason.
    logging.info("session_start: knowledge injection disabled (LLM-wiki pull-on-demand)")
    # knowledge = build_knowledge_context()
    # if knowledge:
    #     context = (
    #         f"## Team Knowledge\n\n"
    #         f"{knowledge}\n\n"
    #         f"---\n"
    #         f"[SCRIBE] Always respond to the user in their language."
    #     )
    #     logging.info("session_start: knowledge injected (%d chars)", len(context))
    #     print(json.dumps({
    #         "hookSpecificOutput": {
    #             "hookEventName": "SessionStart",
    #             "additionalContext": context,
    #         }
    #     }, ensure_ascii=False))
    # else:
    #     logging.info("session_start: no knowledge found")

    sys.exit(0)


if __name__ == "__main__":
    main()
