"""Detached incremental extraction worker for scribe.

Spawned by hooks/pre_compact.py, hooks/session_end.py and the SessionStart
crash-recovery sweep. Reads new transcript bytes since the session cursor,
asks ``claude -p --model $SCRIBE_WORKER_MODEL`` (default ``sonnet``) for strict
JSON candidate notes, verifies evidence_quote and source: deterministically,
writes verified candidates to .scribe/pending/, and lets _scribe_curator decide
where each belongs (unless SCRIBE_AUTO_NOTES is off).
Without --session it only works through the sessions left behind.
Always exits 0 so it can never break a Claude Code session.

Manual smoke test (one run, real model if `claude` is on PATH):
  python3 scripts/extract_worker.py --project . --session <sid> --transcript <file.jsonl>
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "hooks"))
import _scribe_worker as worker  # noqa: E402


def main(argv=None):
    if os.environ.get("SCRIBE_WORKER") == "1":
        return 0  # recursion guard: never run inside a worker's own claude -p session
    ap = argparse.ArgumentParser(prog="extract_worker.py",
                                 description="scribe incremental extraction worker")
    ap.add_argument("--project", default="")
    ap.add_argument("--session", default="")
    ap.add_argument("--transcript", default="")
    ap.add_argument("--running", action="store_true",
                    help="the session goes on: read it only when enough is new")
    args = ap.parse_args(argv)
    project = args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        worker.run_worker(project, args.session, args.transcript, running=args.running)
    except Exception as e:  # detached: log and exit quietly
        worker.log_event(project, "worker: unexpected error: %r" % (e,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
