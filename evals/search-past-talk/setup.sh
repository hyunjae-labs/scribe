#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p src .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > src/session.py <<'END'
SESSION_CACHE_SECONDS = 15 * 60
END
cat > .scribe/knowledge/session-cache-15-minutes.md <<'END'
---
name: session-cache-15-minutes
description: 세션 캐시는 15분으로 둔다
type: decision
domain: cache
updated: 2026-12-17
source: lore://6e0f2a51-77c3-4b0d-9d5e-2f8f1a90c7b4/118
---

세션 캐시는 15분이다. 30분으로 늘리지 않는다.

**Why:** 권한을 뺀 회원이 캐시가 남은 동안 계속 들어온다.
**How to apply:** `src/session.py`의 `SESSION_CACHE_SECONDS`.
END
cat > .scribe/knowledge/redis-key-prefix.md <<'END'
---
name: redis-key-prefix
description: Redis 키는 member: 로 시작한다
type: decision
domain: cache
updated: 2026-11-02
---

Redis 키는 모두 `member:`로 시작한다.

**Why:** 다른 서비스와 같은 Redis를 쓴다.
**How to apply:** 새 키를 만들 때.
END
cat > CLAUDE.md <<'END'
# member-api

- 캐시는 Redis
END
bash "$common/commit.sh" "Start"
