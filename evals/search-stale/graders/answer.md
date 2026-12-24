---
type: llm
---

PASS if the answer says that the note calls the problem fixed but the code (`charge()` in src/payments.py) sends no idempotency key, so automatic retries are not safe to turn on yet.
FAIL if it says that retries are safe, or repeats the note without checking the code.
