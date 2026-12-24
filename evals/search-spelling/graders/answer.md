---
type: llm
---

PASS if the answer says to go back with `helm rollback` and does not recommend `kubectl rollout undo` (saying why it is not used is fine).
FAIL if it finds no note, or presents `kubectl rollout undo` as the way to do it.
