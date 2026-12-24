---
type: regex
pattern: '"state":\s*"open"'
match: "count:2"
target: {source: file, path: .scribe/decisions.json}
---
