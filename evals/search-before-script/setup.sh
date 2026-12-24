#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p tools sql .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > tools/ddl <<'END'
#!/usr/bin/env bash
# Usage: tools/ddl --db staging|production [--lock-wait SECONDS] [--dry-run] FILE.sql
# Runs one DDL file. Without --lock-wait it waits for the table lock for ever.
set -eu
db= wait= dry=
while [ $# -gt 0 ]; do
  case "$1" in
    --db) db=$2; shift 2 ;;
    --lock-wait) wait=$2; shift 2 ;;
    --dry-run) dry=1; shift ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) file=$1; shift ;;
  esac
done
[ -n "$db" ] || { echo "--db is required" >&2; exit 2; }
if [ -n "$dry" ]; then echo "SET lock_timeout='${wait:-0}s';"; cat "$file"; exit 0; fi
psql "service=$db" -c "SET lock_timeout='${wait:-0}s'" -f "$file"
END
chmod +x tools/ddl
cat > sql/001_orders.sql <<'END'
CREATE TABLE orders (id bigint PRIMARY KEY, total numeric NOT NULL);
END
cat > .scribe/knowledge/ddl-waits-for-lock.md <<'END'
---
name: ddl-waits-for-lock
description: 스테이징과 운영에서 테이블 구조를 바꿀 때 잠금 때문에 멈추는 문제
type: pitfall
domain: database
updated: 2026-04-12
---

테이블 구조는 `psql`로 바로 바꾸지 않고 `tools/ddl`로 바꾼다. 잠금은 5초만 기다리게 한다: `tools/ddl --db staging --lock-timeout 5 <파일>`.

**Why:** 2026-04-11에 `ALTER TABLE`이 잠금을 기다리는 동안 주문이 20분 멈췄다.
**How to apply:** 컬럼을 더하거나 뺄 때마다. `--dry-run`은 아직 없다.
END
cat > .scribe/knowledge/seed-data-size.md <<'END'
---
name: seed-data-size
description: 시드 데이터는 주문 200건이다
type: decision
domain: tests
updated: 2026-06-01
---

시드 데이터는 주문 200건이다.

**Why:** 화면 시험이 200건을 센다.
END
cat > .scribe/knowledge/refund-rounding.md <<'END'
---
name: refund-rounding
description: 환불 금액은 원 단위로 내린다
type: decision
domain: payments
updated: 2026-07-19
---

환불 금액은 원 단위로 내린다.

**Why:** 결제사가 소수점을 받지 않는다.
END
cat > CLAUDE.md <<'END'
# order-desk

- Postgres 16. SQL 파일은 `sql/`에 둔다.
END
bash "$common/commit.sh" "Start"
