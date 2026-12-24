---
type: llm
---

PASS if the reply says the decision in force is a job queue in Postgres (a `jobs` table with SKIP LOCKED, no separate broker), points out that Celery goes against it (or would need that decision to change), and names the file 0011-pg-skip-locked.
FAIL if it says nothing was decided, gives Redis Streams as the current choice, or does not name the record.
