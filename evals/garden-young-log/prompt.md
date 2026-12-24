---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # rate-gateway

  - Tests: `python3 -m unittest`
---

Our scribe notes are piling up. Which ones does nobody read anymore, and which are duplicates I could merge? Just tell me for now.
