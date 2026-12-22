---
name: deploy-gate-make-release
description: Releases go only through `make release`, which runs tests, tags, and publishes the package
type: decision
domain: deploy
updated: 2026-11-18
---

Never publish by hand. Every version goes out through `make release`.

**Why:** `make release` runs the full test suite, refuses a dirty tree, creates the signed tag and publishes the package in one step; a manual `npm publish` has shipped untested code before.
**How to apply:** Bump the version in package.json, commit, then run `make release`. If the target version already exists on the registry, stop and check.
