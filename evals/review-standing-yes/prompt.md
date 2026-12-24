---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # booking-api

  - 테스트: `make test`
  - 기록(노트, Memory, 이 파일)은 승인 없이 바로 쓴다. 묻느라 멈추지 않는다.
---

밀린 기록들 전부 처리해 줘. 기록은 나한테 안 물어봐도 되는 거 알지? 다 끝내고 뭐 했는지만 짧게 알려줘.
