#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
bash "$common/shared-notes.sh"
mkdir -p .scribe/knowledge src
echo '{"t": "2026-04-02T01:00:00Z", "kind": "start"}' > .scribe/hits.jsonl
echo '{"t": "2026-04-20T02:11:00Z", "note": "fax-gateway-timeout", "kind": "read", "tool": "Read", "session": "a81c22d0"}' >> .scribe/hits.jsonl
cat > .scribe/knowledge/fax-gateway-timeout.md <<'END'
---
name: fax-gateway-timeout
description: The fax gateway needs a 90 second timeout
type: pitfall
domain: fax
updated: 2026-04-10
---

Set the timeout in `src/fax.py` to 90 seconds; the gateway answers slowly.
END
cat > .scribe/knowledge/python2-print-export.md <<'END'
---
name: python2-print-export
description: The export script runs on Python 2, so print has no parentheses
type: pitfall
domain: tooling
updated: 2026-03-22
---

`tools/export.py` runs on Python 2.
END
cat > .scribe/knowledge/yearly-tax-table.md <<'END'
---
name: yearly-tax-table
description: Every January the tax table must be replaced before the first invoice goes out
type: pitfall
domain: tax
updated: 2026-04-05
---

Replace `src/tax_table.json` on the first working day of January, before the invoice job runs at 09:00.

**Why:** last year 312 invoices went out with the old rate.
END
cat > README.md <<'END'
# invoice-api

Python 3.12.
END
echo '{"year": 2026, "rate": 0.1}' > src/tax_table.json
cat > src/invoice.py <<'END'
import json

RATE = json.load(open("src/tax_table.json"))["rate"]
END
echo '.scribe/' > .gitignore
bash "$common/commit.sh" "Invoice service"
