#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p docs .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > docs/release-notes.md <<'END'
# Release notes

## 1.4.0 (2026-12-20)
- 붙여넣기 기록을 200개까지 보관한다
- Fix: 이미지 붙여넣기가 두 번 되던 문제
- 기록 보관 개수를 50개에서 200개로 늘림
- 다크 모드 추가
- 이미지가 두 번 붙던 버그 수정
- Dark mode

## 1.3.2 (2026-11-28)
- 단축키가 겹칠 때 알려 준다
END
cat > .scribe/knowledge/history-limit.md <<'END'
---
name: history-limit
description: 붙여넣기 기록은 200개까지 보관한다
type: decision
domain: storage
updated: 2026-12-18
---

붙여넣기 기록은 200개까지 보관한다.

**Why:** 그보다 많으면 여는 데 1초가 넘는다.
END
cat > .scribe/knowledge/image-paste-event-twice.md <<'END'
---
name: image-paste-event-twice
description: 이미지를 붙이면 paste 이벤트가 두 번 온다
type: pitfall
domain: paste
updated: 2026-12-19
---

이미지를 붙이면 `paste` 이벤트가 두 번 온다.

**Why:** 웹뷰가 파일과 비트맵을 따로 알린다.
**How to apply:** 같은 시각의 이벤트는 하나로 친다.
END
cat > CLAUDE.md <<'END'
# clip-board

- 릴리스 노트는 `docs/release-notes.md`
END
bash "$common/commit.sh" "Start"
