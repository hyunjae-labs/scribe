#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p src tests .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > src/settle.py <<'END'
from datetime import datetime, timezone


def settlement_day():
    return datetime.now(timezone.utc).astimezone().date()
END
cat > src/report.py <<'END'
from datetime import datetime, timezone


def stamp():
    return datetime.now(timezone.utc).isoformat()
END
cat > src/payout.py <<'END'
from datetime import datetime, timedelta, timezone


def due(days=2):
    return datetime.now(timezone.utc) + timedelta(days=days)
END
cat > tests/test_settle.py <<'END'
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../src"))
import report


class Report(unittest.TestCase):
    def test_stamp_has_zone(self):
        self.assertTrue(report.stamp().endswith("+00:00"))


if __name__ == "__main__":
    unittest.main()
END
cat > .scribe/knowledge/utcnow-shifts-dates.md <<'END'
---
name: utcnow-shifts-dates
description: utcnow()는 시간대가 없어서 정산 날짜가 하루 밀린다
type: pitfall
domain: dates
updated: 2026-09-14
---

`datetime.utcnow()`를 쓰지 않는다. `datetime.now(timezone.utc)`를 쓴다.

**Why:** `utcnow()`는 시간대 정보가 없는 값을 준다. `astimezone()`이 그것을 이 컴퓨터의 시간으로 읽어 날짜가 밀린다. 2026-06-02 정산이 하루 밀렸다.
**How to apply:** `src/`에서 지금 시각이 필요할 때마다.
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: 2026-09-14
---

## Key facts
- settlement-jobs: 매일 밤 정산을 돌린다

## Situation → search words → note
- 날짜나 시각을 다룰 때 → `utcnow|시간대|날짜` → utcnow-shifts-dates
END
cat > CLAUDE.md <<'END'
# settlement-jobs

- 테스트: `python3 -m unittest discover -s tests`
END
bash "$common/commit.sh" "Start"
