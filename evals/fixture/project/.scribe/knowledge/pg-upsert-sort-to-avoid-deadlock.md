---
name: pg-upsert-sort-to-avoid-deadlock
description: Sort rows by primary key before a bulk upsert in Postgres to avoid deadlock detected errors
type: technique
domain: database
updated: 2026-11-10
---

Before a bulk `INSERT ... ON CONFLICT DO UPDATE` against Postgres, sort the input rows by primary key.

**Why:** Two concurrent batches updating the same rows in different orders take row locks in opposite order and the server aborts one with `deadlock detected` (SQLSTATE 40P01).
**How to apply:** Order the source rows by id in the SQL query, keep each transaction small, and retry with backoff on 40P01.
