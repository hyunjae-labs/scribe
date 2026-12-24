#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
bash "$common/many-notes.sh"
cat > .scribe/knowledge/k8s-helm-rollback.md <<'END'
---
name: k8s-helm-rollback
description: Roll back a bad k8s release with helm rollback, not with kubectl
type: decision
domain: deploy
updated: 2026-11-10
supersedes: k8s-rollout-undo
---

Go back with `helm rollback <release> <revision>`; `helm history <release>` lists the revisions.

**Why:** `kubectl rollout undo` left Helm believing the bad version was live, so the next deploy put it back.
**How to apply:** tell the on-call channel first, then roll back, then open an incident ticket.
END
cat > .scribe/knowledge/k8s-rollout-undo.md <<'END'
---
name: k8s-rollout-undo
description: Roll back a bad k8s deployment with kubectl rollout undo
type: technique
domain: deploy
updated: 2026-05-20
---

`kubectl rollout undo deployment/<name>` goes back one version.
END
bash "$common/commit.sh" "Shop"
