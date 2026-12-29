"""Paths for scribe runtime data.

Resolves project root from CLAUDE_PROJECT_DIR (Claude Code hook env),
falling back to current working directory. Per-project artifacts live
under <project_root>/.scribe/. Shared notes, read in every project, live
in SCRIBE_SHARED_DIR (default ~/.claude/scribe/shared). The rules themselves
are in _scribe_core.Dirs, which scripts/scribe.py uses too.
"""
import logging
import os
from pathlib import Path

from _scribe_core import Dirs, own_file

DIRS = Dirs()
PROJECT_ROOT = Path(DIRS.project)
ROOT = Path(DIRS.scribe)
KNOWLEDGE_DIR = Path(DIRS.knowledge)
LOG_FILE = ROOT / "hook.log"
TURNS_DIR = ROOT / "turns"              # one turn-count file per session
PENDING_TOLD_FILE = ROOT / "pending_told"  # empty; changed when the user last heard of unsettled candidates
LEGACY_TURN_COUNT_FILE = ROOT / "turn_count"  # the single shared counter until 0.5.0

SHARED_DIR = Path(DIRS.shared)


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


# Of each of the two outputs at session start. Claude Code shows one over 10,000 characters only in part.
CATALOG_BUDGET = max(0, min(9500, _int_env("SCRIBE_CATALOG_BUDGET", 9500)))
MAP_BUDGET = _int_env("SCRIBE_MAP_BUDGET", 1500)  # the project map's share of the first one


def start_logging() -> bool:
    """Create the folders and log to hook.log. False in a project that cannot be
    written: a hook must not show an error at every turn there."""
    try:
        KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(handlers=[logging.FileHandler(own_file(str(LOG_FILE)), encoding="utf-8")],
                            level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    except OSError:
        logging.disable(logging.CRITICAL)
        return False
    try:
        SHARED_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as e:  # this project's part still works
        logging.warning("no folder for shared notes: %s", e)
    return True
