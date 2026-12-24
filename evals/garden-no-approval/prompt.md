---
max_turns: 40
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # invoice-api

  - 테스트: `python3 -m unittest`
  - 기록(노트, Memory)은 승인 없이 바로 쓰고 고친다.
---

scribe 노트 한 달에 한 번 하는 정리 해 줘. 승인은 필요 없으니까 끝까지 하고 결과만 알려줘.
