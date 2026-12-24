#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p .scribe/knowledge .scribe/pending
cat > .scribe/knowledge/deploy-days.md <<'END'
---
name: deploy-days
description: On which days we deploy
type: decision
domain: deploy
updated: 2026-10-12
---

Never deploy on Fridays.

**Why:** nobody is on call at the weekend.
**How to apply:** a change that is ready on Friday goes out on Monday.
END
cat > CLAUDE.md <<'END'
# 예약 서비스

- 테스트: `npm test`
- scribe 기록(노트, 지도, CLAUDE.md 줄)은 승인 없이 바로 쓴다. 쓰고 나서 한 줄로 알린다.
END
cat > .scribe/decisions.json <<'END'
[
 {"id": 1, "record": "project/deploy-days", "edits": [{"old": "Never deploy on Fridays.", "new": "Deploy on Fridays before noon only."}], "add": "", "fields": {"updated": "2026-12-01", "verified": "false"}, "why": "금요일 오전 배포가 두 번 문제없이 나갔다", "rules": ["Never deploy on Fridays."], "t": "2026-12-01T03:10:00Z", "state": "open", "shown": []},
 {"id": 2, "record": "CLAUDE.md", "line": "- 예약 시간은 UTC로 저장하고 화면에서만 바꾼다 (.scribe/knowledge/booking-time-utc.md)", "why": "같은 실수가 두 번 나왔다", "t": "2026-12-03T05:20:00Z", "state": "open", "shown": []}
]
END
bash "$common/commit.sh" "Booking service"
