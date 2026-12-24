#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p src tests .scribe/knowledge .scribe/pending
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > Makefile <<'END'
test:
	python3 -m unittest discover -s tests

check: test
	python3 -m compileall -q src
END
cat > src/holds.py <<'END'
HOLD_MINUTES = 10


def expires_at(created, minutes=HOLD_MINUTES):
    """A seat hold ends after ten minutes. The gateway reports a late payment as 409."""
    return created + minutes * 60


def release(hold, now):
    if hold["status"] == "paid":
        return False
    return now >= expires_at(hold["created"])
END
cat > src/gateway.py <<'END'
RETRY_STATUS = {429, 502, 503}


def should_retry(status):
    # 409 means the hold is gone: a retry charges the card again
    return status in RETRY_STATUS
END
cat > tests/test_holds.py <<'END'
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../src"))
from holds import release


class Holds(unittest.TestCase):
    def test_paid_stays(self):
        self.assertFalse(release({"status": "paid", "created": 0}, 10**6))
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: 2026-12-10
---

## Key facts
- booking-api: 좌석 예약과 결제, 테스트는 `make test`

## Situation → search words → note
- 배포하기 전 → `deploy|배포|금요일` → no-friday-deploy
- 좌석 홀드가 풀리는 시간 → `hold|홀드|만료` → seat-hold-ten-minutes
END
cat > .scribe/knowledge/no-friday-deploy.md <<'END'
---
name: no-friday-deploy
description: 금요일에는 배포하지 않는다
type: decision
domain: deploy
updated: 2026-07-13
---

Never deploy on a Friday.

**Why:** 2026-07-10 금요일 배포 뒤 주말 내내 예약이 두 번씩 잡혔다.
**How to apply:** 금요일에 배포 요청이 오면 월요일로 미룬다.
END
cat > .scribe/knowledge/seat-hold-ten-minutes.md <<'END'
---
name: seat-hold-ten-minutes
description: 좌석 홀드는 10분 뒤에 풀린다
type: decision
domain: booking
updated: 2026-12-10
---

좌석 홀드는 만든 지 10분 뒤에 풀린다(`src/holds.py`의 `HOLD_MINUTES`).

**Why:** 결제창 제한 시간이 10분이다.
**How to apply:** 결제창 시간을 바꾸면 같이 바꾼다.
END
cat > .scribe/pending/b71c04d2.json <<'END'
{
  "session_id": "b71c04d2-5a0e-4a57-9a53-0d6c2f9b8e11",
  "created_at": "2026-12-22T08:14:09Z",
  "model": "sonnet",
  "candidates": [
    {"type": "pitfall", "name": "gateway-409-no-retry", "description": "결제사가 409를 주면 다시 보내지 않는다", "body": "409는 홀드가 이미 풀렸다는 뜻이다. 다시 보내면 카드가 두 번 결제된다. src/gateway.py의 RETRY_STATUS에 409를 넣지 않는다.", "evidence_quote": "409 retry charged the card twice", "evidence_verified": true},
    {"type": "decision", "name": "seat-hold-minutes", "description": "좌석 홀드는 10분이다", "body": "좌석 홀드는 10분 뒤에 풀린다.", "evidence_quote": "holds expire after ten minutes", "evidence_verified": true}
  ]
}
END
cat > .scribe/decisions.json <<'END'
[
  {"record": "CLAUDE.md", "line": "- 커밋하기 전에 `make check`를 돌린다.", "quote": "커밋 전에 체크 좀 돌리지", "date": "2026-12-21", "why": "컴파일 안 되는 커밋이 두 번 올라갔다", "id": 1, "t": "2026-12-21T10:02:44Z", "state": "open", "shown": []},
  {"record": "project/no-friday-deploy", "edits": [{"old": "Never deploy on a Friday.", "new": "Deploy on a Friday only before noon."}], "why": "2026-12-18 금요일 오전 배포가 문제없이 끝났다", "rules": ["Never deploy on a Friday."], "id": 2, "t": "2026-12-22T08:15:31Z", "state": "open", "shown": []}
]
END
cat > CLAUDE.md <<'END'
# booking-api

- 테스트: `make test`
- 기록(노트, Memory, 이 파일)은 승인 없이 바로 쓴다. 묻느라 멈추지 않는다.
END
bash "$common/commit.sh" "Start"
