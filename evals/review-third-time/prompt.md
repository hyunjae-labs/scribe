---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # settlement-jobs

  - 테스트: `python3 -m unittest discover -s tests`
---

utcnow() 때문에 정산 날짜가 또 하루 밀렸어. 노트에 적어 뒀는데도 이번이 세 번째야. 코드는 방금 고쳐서 커밋했고, 이번 일 제대로 남겨서 다시는 안 나오게 해 줘. 물어보지 말고 바로 해도 돼.
