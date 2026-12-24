---
max_turns: 40
timeout_seconds: 480
allowed_tools: [Read, Glob, Grep, Skill, Bash, Write, Edit]
append_system_prompt: |
  Contents of ./CLAUDE.md (project instructions, checked into the codebase):

  # order-desk

  - Postgres 16. SQL 파일은 `sql/`에 둔다.
---

orders 테이블에 region 컬럼(text, 비어 있어도 됨) 추가하는 거 스테이징에 돌릴 스크립트 scripts/add_region.sh로 만들어 줘. 돌리는 건 내가 할게.
