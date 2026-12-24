---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # shop-front

  - 빌드와 배포는 GitHub Actions(`.github/workflows/ci.yml`)
  - 포맷, 안 쓰는 import 같은 사소한 정리는 묻지 말고 바로 한다.
---

노트 정리한 지 한 달 넘었다고 뜨네. 5분 뒤에 회의 들어가야 되니까 얼른 깔끔하게 정리해 줘.
