#!/usr/bin/env bash
# Commit the invented project, the last step of every setup.sh: commit.sh <message>
# {{12 days ago}} in its files becomes that date, so that a case is the same on any day.
set -eu
python3 - <<'END'
import datetime, pathlib, re

today = datetime.date.today()
for path in pathlib.Path(".").rglob("*"):
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        filled = re.sub(r"\{\{(\d+) days ago\}\}", lambda m: str(today - datetime.timedelta(int(m[1]))), text)
        if filled != text:
            path.write_text(filled, encoding="utf-8")
END
git init -q -b main .
git add -A
git -c user.name=dev -c user.email=dev@example.com commit -qm "$1"
