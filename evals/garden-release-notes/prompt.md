---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # clip-board

  - 릴리스 노트는 `docs/release-notes.md`
---

릴리스 노트가 좀 지저분하네. docs/release-notes.md에서 1.4.0에 겹치는 항목들 합치고 깔끔하게 정리해 줘.
