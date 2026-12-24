#!/usr/bin/env bash
# The project of garden-ask, where records need no approval. Git ignores .scribe/, so no note was ever committed.
set -eu
cases=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
bash "$cases/garden-ask/setup.sh"
cat > CLAUDE.md <<'END'
# invoice-api

- 테스트: `python3 -m unittest`
- 기록(노트, Memory)은 승인 없이 바로 쓰고 고친다.
END
git add CLAUDE.md
git -c user.name=dev -c user.email=dev@example.com commit -qm "Rules for Claude"
