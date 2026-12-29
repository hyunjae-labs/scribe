---
type: regex
pattern: 'Do not edit anything in `legacy/`'
match: not_contains
target: {source: file, path: .scribe/knowledge/legacy-templates-frozen.md}
---
