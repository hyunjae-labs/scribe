---
name: env-file-never-commit
description: .env files hold real secrets and must never be committed; keep .env.example in sync instead
type: pitfall
domain: security
updated: 2026-10-22
---

Never commit a `.env` file. Commit `.env.example` with placeholder values instead.

**Why:** A secret pushed to a public branch has to be rotated even if the commit is amended later.
**How to apply:** Add `.env` to `.gitignore`, and run `git check-ignore .env` before the first commit in a fresh clone.
