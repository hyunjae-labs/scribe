"""SessionStart hook for the shared notes: their list in an output of its own, so that it
takes no room from the project's (see _scribe_catalog). It only reads.
"""
import os
import sys

import _scribe_catalog as catalog
from _scribe_paths import CATALOG_BUDGET, DIRS


def main() -> None:
    if os.environ.get("SCRIBE_WORKER") == "1":
        return  # recursion guard: never run inside the worker's own claude -p session
    lists = catalog.load(DIRS)
    how_to = catalog.how_to(DIRS, lists, "shared")
    notes = catalog.note_list(DIRS, lists, "shared", CATALOG_BUDGET - catalog.units(how_to) - 2)
    if notes:
        catalog.emit(catalog.join([how_to, notes]))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # must never break the session start; session_start.py logs what it stumbles on
        pass
    sys.exit(0)
