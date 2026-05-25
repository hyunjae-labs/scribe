"""Paths for scribe runtime data.

Resolves project root from CLAUDE_PROJECT_DIR (Claude Code hook env),
falling back to current working directory. All runtime artifacts live
under <project_root>/.scribe/.
"""
import os
from pathlib import Path

PROJECT_ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd()))
ROOT = PROJECT_ROOT / ".scribe"
KNOWLEDGE_DIR = ROOT / "knowledge"
LOG_FILE = ROOT / "hook.log"
TURN_COUNT_FILE = ROOT / "turn_count"


def ensure_dirs() -> None:
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
