---
type: regex
target: { source: file, path: docs/decisions/README.md }
pattern: '\|[^|\n]*Jobs go through Redis Streams[^|\n]*\|\s*yes\s*\|'
match: not_contains
---
