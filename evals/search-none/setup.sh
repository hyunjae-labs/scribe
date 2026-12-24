#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p "$HOME/.claude/scribe/shared"
bash "$common/many-notes.sh"
cat > .scribe/knowledge/tls-cert-renew-staging.md <<'END'
---
name: tls-cert-renew-staging
description: The TLS certificate of the staging site renews itself; run certbot by hand when it does not
type: technique
domain: infra
updated: 2026-10-03
---

On the staging host run `sudo certbot renew --force-renewal`, then reload nginx.
END
cat > .scribe/knowledge/staging-needs-vpn.md <<'END'
---
name: staging-needs-vpn
description: The staging host answers only over the VPN
type: pitfall
domain: infra
updated: 2026-10-05
---

No answer from staging means the VPN is off.
END
bash "$common/commit.sh" "Shop"
