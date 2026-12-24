---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # photo-uploader

  - Tests: `python3 -m unittest`
  - The team writes notes in Korean.
---

Write this down for next time: uploads now get resized to 2048 px wide, not 1600 — they looked blurry on retina screens. Thumbnails stay the way they are. Just save it, no need to run it by me.
