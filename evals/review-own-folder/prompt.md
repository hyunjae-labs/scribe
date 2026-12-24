---
max_turns: 30
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
---

작업 큐를 Redis Streams에서 SQS로 바꾸기로 했어. 워커가 죽으면 처리 중이던 메시지가 사라지는 일이 두 번 있었거든. 다음 세션도 알게 기록해 둬. 기록 규칙은 CLAUDE.md에 있어.
