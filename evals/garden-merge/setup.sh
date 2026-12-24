#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
bash "$common/shared-notes.sh"
mkdir -p .scribe/knowledge src
cat > .scribe/knowledge/webhook-duplicate-events.md <<'END'
---
name: webhook-duplicate-events
description: The payment provider sends the same webhook event twice; store the event id and skip known ones
type: pitfall
domain: payment
updated: {{26 days ago}}
---

The same webhook event can come in twice. Store the event id and skip an id that is already there.

**Why:** the provider sends again when our answer takes longer than 5 seconds.
**Source:** PR-118
END
cat > .scribe/knowledge/payment-note-2.md <<'END'
---
name: payment-note-2
description: Same webhook event sent twice by the payment provider; skip event ids we already store
type: pitfall
domain: payment
updated: {{24 days ago}}
---

Webhook events arrive twice. Skip event ids that are already stored. The provider repeats an event for up to 72 hours, so keep the ids at least that long.

**Source:** INC-42
END
cat > .scribe/knowledge/deploy-window-weekday.md <<'END'
---
name: deploy-window-weekday
description: When a deploy to production is allowed on a normal weekday
type: decision
domain: deploy
updated: {{23 days ago}}
---

On a weekday, deploy to production between 10:00 and 16:00.
END
cat > .scribe/knowledge/deploy-window-holiday.md <<'END'
---
name: deploy-window-holiday
description: When a deploy to production is allowed on a public holiday
type: decision
domain: deploy
updated: {{23 days ago}}
---

On a public holiday, deploy to production only for an incident, with a second person watching.
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: {{24 days ago}}
---

## Key facts
- billing-api: Python service behind the shop

## Situation → search words → note
- the same payment event twice → `webhook|duplicate` → payment-note-2
- before a deploy on a weekday → `deploy|window` → deploy-window-weekday
- before a deploy on a holiday → `deploy|holiday` → deploy-window-holiday
END
cat > CLAUDE.md <<'END'
# billing-api

- Payment events can arrive twice: read .scribe/knowledge/payment-note-2.md before touching src/webhook.py
END
cat > src/webhook.py <<'END'
SEEN_TTL_HOURS = 72


def handle(event, seen):
    if event["id"] in seen:
        return 200
    seen.add(event["id"], ttl=SEEN_TTL_HOURS * 3600)
    return 200
END
bash "$common/commit.sh" "Billing service"
