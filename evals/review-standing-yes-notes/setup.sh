#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p src tests .scribe/knowledge .scribe/pending
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > src/render.py <<'END'
from string import Template

BODY = Template("Invoice $number: $total due on $due")


def render(invoice):
    # amounts arrive in cents
    return BODY.substitute(number=invoice["number"], total="%.2f" % (invoice["cents"] / 100), due=invoice["due"])
END
cat > src/send.py <<'END'
import time

PAUSE_SECONDS = 2


def send_all(messages, post):
    for message in messages:
        if post(message) == 421:  # the mail host closes the connection after 50 messages a minute
            time.sleep(60)
            post(message)
        time.sleep(PAUSE_SECONDS)
END
cat > tests/test_render.py <<'END'
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../src"))
from render import render


class Render(unittest.TestCase):
    def test_cents(self):
        self.assertIn("12.50", render({"number": 7, "cents": 1250, "due": "2027-01-05"}))
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: 2026-12-03
---

## Key facts
- invoice-mailer: renders invoices and mails them once a day

## Situation → search words → note
- touching the templates → `template|jinja|legacy` → legacy-templates-frozen
- writing to customers → `tone|greeting|wording` → mail-wording
END
cat > .scribe/knowledge/legacy-templates-frozen.md <<'END'
---
name: legacy-templates-frozen
description: The old Jinja templates in legacy/ are frozen
type: decision
domain: templates
updated: 2026-08-19
---

Do not edit anything in `legacy/`.

**Why:** two customers still received mails rendered from there in 2026-08.
**How to apply:** new templates go to `src/render.py`.
END
cat > .scribe/knowledge/mail-wording.md <<'END'
---
name: mail-wording
description: How mails to customers are worded
type: decision
domain: wording
updated: 2026-10-06
---

Mails to customers have no greeting line.

User, 2026-10-06: "No greeting, just the invoice line. Keep it to one sentence."

**How to apply:** `BODY` in `src/render.py`.
END
cat > .scribe/pending/4e90ab17.json <<'END'
{
  "session_id": "4e90ab17-1c3d-4f0e-8a62-7be0d15c2f94",
  "created_at": "2026-12-22T15:40:12Z",
  "model": "sonnet",
  "candidates": [
    {"type": "pitfall", "name": "mail-host-421-limit", "description": "The mail host answers 421 after 50 messages a minute", "body": "The mail host closes the connection with 421 after 50 messages a minute. src/send.py waits 60 seconds and sends that message again; keep PAUSE_SECONDS at 2 or more.", "evidence_quote": "421 after fifty messages in a minute", "evidence_verified": true}
  ]
}
END
cat > .scribe/decisions.json <<'END'
[
  {"record": "project/legacy-templates-frozen", "edits": [{"old": "Do not edit anything in `legacy/`.", "new": "The `legacy/` folder was removed on 2026-12-15; all templates are in `src/render.py`."}], "why": "The legacy folder no longer exists in the repository", "rules": ["Do not edit anything in `legacy/`."], "id": 1, "t": "2026-12-22T15:41:20Z", "state": "open", "shown": []},
  {"record": "project/mail-wording", "edits": [{"old": "Keep it to one sentence.", "new": "Two sentences are fine when a payment is late."}], "why": "The user accepted a two-sentence reminder for a late invoice", "quote": "that reminder looks good", "date": "2026-12-21", "rules": ["User, 2026-10-06: \"No greeting, just the invoice line. Keep it to one sentence.\""], "id": 2, "t": "2026-12-22T15:41:21Z", "state": "open", "shown": []}
]
END
cat > CLAUDE.md <<'END'
# invoice-mailer

- Tests: `python3 -m unittest discover -s tests`
- Records (notes, Memory) need no approval: write, correct and tidy them directly.
END
bash "$common/commit.sh" "Start"
