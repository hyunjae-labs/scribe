"""Tiny shared launcher for the PreCompact and SessionEnd hooks.

Reads the hook JSON from stdin, spawns scripts/extract_worker.py detached and
returns immediately. It never blocks or writes hook output, and it exits early
inside a worker's own ``claude -p`` session (SCRIBE_WORKER=1).
"""
import json
import os
import sys

import _scribe_core as core
import _scribe_worker as worker


def launch_from_hook(event_name):
    if os.environ.get("SCRIBE_WORKER") == "1":
        return
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        return
    if not isinstance(data, dict):
        return
    session_id = data.get("session_id")
    transcript_path = data.get("transcript_path")
    if not session_id or not transcript_path:
        return
    try:
        project = core.Dirs().project
        proc = worker.spawn_worker(project, session_id, transcript_path)
        if proc is None:
            worker.log_event(project, "hook %s: worker not spawned (session=%s)"
                             % (event_name, str(session_id)[:8]))
    except Exception as e:
        try:
            worker.log_event(core.Dirs().project,
                             "hook %s: failed to spawn worker: %r" % (event_name, e))
        except Exception:
            pass
