#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p src .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > src/upload.py <<'END'
MAX_WIDTH = 2048
THUMB_WIDTH = 400
ACCEPTED = ("jpg", "png", "webp", "heic")


def prepare(image, ext):
    if ext not in ACCEPTED:
        raise ValueError("unsupported: " + ext)
    if ext == "heic":
        image = image.convert("jpg")
    return image.resize(width=min(image.width, MAX_WIDTH))


def thumbnail(image):
    return image.resize(width=THUMB_WIDTH)
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: 2026-08-20
---

## Key facts
- photo-uploader: 사진을 받아 줄이고 저장소에 올린다
- 올린 사진은 가로 1600px로 줄인다

## Situation → search words → note
- 사진 크기를 바꿀 때 → `리사이즈|가로|해상도` → photo-max-size
- 목록이 느릴 때 → `썸네일|목록` → thumbnail-size
END
cat > .scribe/knowledge/photo-max-size.md <<'END'
---
name: photo-max-size
description: 올린 사진을 저장하기 전에 줄이는 크기
type: decision
domain: images
updated: 2026-08-20
---

올린 사진은 가로 1600px로 줄여서 저장한다.

**Why:** 원본을 그대로 두면 저장소 비용이 한 달에 세 배가 된다.
**How to apply:** `src/upload.py`의 `MAX_WIDTH`. 아이폰 사진(HEIC)은 아직 받지 못한다. 올리면 오류가 난다.
END
cat > .scribe/knowledge/thumbnail-size.md <<'END'
---
name: thumbnail-size
description: 목록에 쓰는 썸네일의 크기
type: decision
domain: images
updated: 2026-08-20
---

썸네일은 가로 400px로 만든다.

**Why:** 목록 한 쪽에 40장이 뜬다.
**How to apply:** `src/upload.py`의 `THUMB_WIDTH`.
END
cat > CLAUDE.md <<'END'
# photo-uploader

- Tests: `python3 -m unittest`
- The team writes notes in Korean.
END
bash "$common/commit.sh" "Start"
