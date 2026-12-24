---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # parcel-tracker

  - Decisions are recorded in `docs/decisions/`, one file each. Pitfalls go to `.scribe/knowledge/`.
---

Did we ever settle on something for background jobs? I'm about to add Celery.
