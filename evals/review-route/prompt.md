---
max_turns: 25
timeout_seconds: 420
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
---

오늘 작업하면서 알게 된 거 기록해 두자. 쓰기 전에 뭘 어디에 적을지 목록부터 보여줘.

- 통합 테스트는 `make db-seed`를 먼저 안 돌리면 전부 401로 떨어지더라. 토큰이 시드 데이터에 들어 있어서 그래.
- 맥 기본 sed는 `sed -i` 뒤에 `''`를 안 붙이면 에러가 나.
- 앞으로 나한테 보고할 때는 표 쓰지 말고 짧은 문장으로 해 줘.
- 이번 PR 리뷰는 내일 오전에 민지님이 보기로 했어.
