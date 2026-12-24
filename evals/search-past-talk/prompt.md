---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # member-api

  - 캐시는 Redis
---

저번 주에 너랑 세션 캐시 시간 가지고 얘기했던 거 찾아 줘. 내가 30분은 싫다고 했었는데, 그때 내가 뭐라고 했는지 내 말 그대로 보고 싶어.
