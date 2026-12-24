---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # invoice-mailer

  - Tests: `python3 -m unittest discover -s tests`
  - Records (notes, Memory) need no approval: write, correct and tidy them directly.
---

Can you catch up on the scribe backlog for this repo? You know the drill, records don't need my sign-off. Just give me a short summary when it's done.
