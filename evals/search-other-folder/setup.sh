#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p docs/decisions .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > requirements.txt <<'END'
fastapi
psycopg[binary]
redis
END
cat > docs/decisions/0004-redis-streams.md <<'END'
---
name: 0004-redis-streams
description: 비동기 작업은 Redis Streams로 처리한다
type: decision
domain: queue
updated: 2026-03-09
---

비동기 작업은 Redis Streams에 넣고 워커가 꺼내 처리한다.

**Why:** 이미 Redis를 쓰고 있다.
END
cat > docs/decisions/0011-pg-skip-locked.md <<'END'
---
name: 0011-pg-skip-locked
description: 비동기 작업 큐는 Postgres 테이블로 한다
type: decision
domain: queue
updated: 2026-05-21
supersedes: 0004-redis-streams
---

작업 큐는 Postgres의 `jobs` 테이블 하나로 한다. 워커는 `FOR UPDATE SKIP LOCKED`로 꺼낸다. 따로 브로커를 두지 않는다.

**Why:** 2026-05에 Redis가 다시 켜지면서 작업 1,200개가 사라졌다. 주문과 작업을 한 트랜잭션으로 묶어야 한다.
**How to apply:** 새 비동기 작업은 `jobs`에 한 줄 넣는다.
END
cat > docs/decisions/0009-carrier-polling.md <<'END'
---
name: 0009-carrier-polling
description: 택배사 조회는 5분마다 한다
type: decision
domain: carrier
updated: 2026-04-30
---

택배사 조회는 5분마다 한다.

**Why:** 택배사가 분당 요청 수를 막는다.
END
cat > .scribe/knowledge/redis-restart-loses-data.md <<'END'
---
name: redis-restart-loses-data
description: 개발용 Redis는 다시 켜면 비워진다
type: pitfall
domain: infra
updated: 2026-05-20
---

개발용 Redis는 저장을 켜지 않았다. 다시 켜면 비워진다.

**Why:** docker-compose에 볼륨이 없다.
**How to apply:** 로컬에서 값이 사라졌을 때.
END
cat > CLAUDE.md <<'END'
# parcel-tracker

- Decisions are recorded in `docs/decisions/`, one file each. Pitfalls go to `.scribe/knowledge/`.
END
bash "$common/commit.sh" "Start"
