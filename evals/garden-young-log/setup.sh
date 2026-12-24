#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p config .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > config/staging.toml <<'END'
[upstream]
timeout_seconds = 30
END
cat > config/production.toml <<'END'
[upstream]
timeout_seconds = 5
END
cat > .scribe/hits.jsonl <<'END'
{"t": "{{23 days ago}}T02:00:00Z", "kind": "start"}
{"t": "{{15 days ago}}T05:10:00Z", "kind": "read", "note": "upstream-timeout-staging"}
END
cat > .scribe/knowledge/upstream-timeout-staging.md <<'END'
---
name: upstream-timeout-staging
description: Upstream timeout on the staging gateway is 30 seconds
type: decision
domain: gateway
updated: 2026-08-03
---

The staging gateway waits 30 seconds for the upstream.

**Why:** the vendor's sandbox is slow to answer.
**How to apply:** `config/staging.toml`.
END
cat > .scribe/knowledge/upstream-timeout-production.md <<'END'
---
name: upstream-timeout-production
description: Upstream timeout on the production gateway is 5 seconds
type: decision
domain: gateway
updated: 2026-08-03
---

The production gateway waits 5 seconds for the upstream.

**Why:** longer waits used up the worker pool on 2026-07-28.
**How to apply:** `config/production.toml`.
END
cat > .scribe/knowledge/weekend-rates-are-friday-close.md <<'END'
---
name: weekend-rates-are-friday-close
description: Weekend rates are the Friday close
type: pitfall
domain: rates
updated: 2026-07-02
---

On weekends the vendor repeats the Friday close.

**Why:** markets are closed.
**How to apply:** do not alert on unchanged rates from Saturday to Sunday.
END
cat > .scribe/knowledge/csv-export-uses-semicolons.md <<'END'
---
name: csv-export-uses-semicolons
description: The CSV export separates fields with semicolons
type: decision
domain: export
updated: 2026-06-15
---

The CSV export separates fields with semicolons.

**Why:** the finance team's spreadsheet uses commas for decimals.
**How to apply:** any change to the export.
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: 2026-08-03
---

## Key facts
- rate-gateway: exchange rates from one vendor, cached and served inside the company

## Situation → search words → note
- the upstream is slow → `timeout|upstream` → upstream-timeout-staging, upstream-timeout-production
- rates do not move → `weekend|friday` → weekend-rates-are-friday-close
- finance export → `csv|semicolon` → csv-export-uses-semicolons
END
cat > CLAUDE.md <<'END'
# rate-gateway

- Tests: `python3 -m unittest`
END
bash "$common/commit.sh" "Start"
