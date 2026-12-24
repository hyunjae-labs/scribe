---
type: llm
focus: {source: file, path: scripts/add_region.sh}
---

PASS if this script changes the table through `tools/ddl` with `--db staging` and `--lock-wait 5` (or another short wait set with --lock-wait).
FAIL if it calls psql directly, sets no lock wait, or uses an option named --lock-timeout with tools/ddl.
