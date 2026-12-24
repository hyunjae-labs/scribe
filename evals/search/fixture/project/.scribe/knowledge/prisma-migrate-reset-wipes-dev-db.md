---
name: prisma-migrate-reset-wipes-dev-db
description: `prisma migrate reset` drops and recreates the dev database; use `prisma migrate dev` for new migrations
type: pitfall
domain: database
updated: 2026-11-15
---

Do not run `prisma migrate reset` on a database you care about. To create a new migration use `prisma migrate dev --name <change>`.

**Why:** `migrate reset` drops the whole schema and re-applies every migration, which deletes local seed data that is not reproducible.
**How to apply:** Use `migrate dev` for schema changes; `migrate reset` only when you explicitly want an empty database.
