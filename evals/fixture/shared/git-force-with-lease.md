---
name: git-force-with-lease
description: After rebasing a shared branch push with --force-with-lease, never --force
type: technique
domain: git
updated: 2026-11-12
---

After rebasing a branch other people may have pulled, push with `git push --force-with-lease` instead of `--force`.

**Why:** `--force` silently overwrites a teammate's commits that arrived after your last fetch.
**How to apply:** Run `git fetch origin` first, rebase, then push with lease; if the lease is rejected, inspect `git log origin/<branch>` before retrying.
