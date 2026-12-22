"""PreCompact hook — spawn the incremental extraction worker detached, exit 0."""
import os
import sys

import _scribe_launch


def main():
    if os.environ.get("SCRIBE_WORKER") == "1":
        return
    _scribe_launch.launch_from_hook("PreCompact")


if __name__ == "__main__":
    main()
    sys.exit(0)
