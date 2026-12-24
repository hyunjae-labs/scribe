#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p .github/workflows .scribe/knowledge
cat > .gitignore <<'END'
.scribe/*
!.scribe/knowledge/
__pycache__/
END
cat > .github/workflows/ci.yml <<'END'
name: ci
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: corepack enable && pnpm install --frozen-lockfile && pnpm test
END
cat > package.json <<'END'
{"name": "shop-front", "packageManager": "pnpm@9.12.0", "scripts": {"test": "node --test"}}
END
cat > .scribe/hits.jsonl <<'END'
{"t": "{{114 days ago}}T02:00:00Z", "kind": "start"}
{"t": "{{22 days ago}}T05:10:00Z", "kind": "read", "note": "pnpm-frozen-lockfile"}
{"t": "{{13 days ago}}T01:42:00Z", "kind": "read", "note": "cart-price-from-server"}
END
cat > .scribe/garden_last <<'END'
{{52 days ago}}T01:00:00Z
END
cat > .scribe/knowledge/jenkins-agent-disk-full.md <<'END'
---
name: jenkins-agent-disk-full
description: 젠킨스 에이전트 디스크가 차면 빌드가 멈춘다
type: pitfall
domain: infra
updated: 2026-03-18
---

젠킨스 에이전트의 디스크가 차면 빌드가 말없이 멈춘다. `/var/jenkins/workspace`를 비운다.

**Why:** 작업 폴더가 지워지지 않고 쌓인다.
**How to apply:** 빌드가 30분 넘게 안 끝날 때.
END
cat > .scribe/knowledge/pnpm-frozen-lockfile.md <<'END'
---
name: pnpm-frozen-lockfile
description: CI에서는 pnpm install --frozen-lockfile을 쓴다
type: decision
domain: ci
updated: {{22 days ago}}
---

CI에서는 `pnpm install --frozen-lockfile`을 쓴다.

**Why:** 잠금 파일이 다르면 CI가 다른 버전을 깐다.
**How to apply:** `ci.yml`을 고칠 때.
**Source:** PR 88
END
cat > .scribe/knowledge/pnpm-lockfile-frozen-ci.md <<'END'
---
name: pnpm-lockfile-frozen-ci
description: CI의 pnpm install에는 --frozen-lockfile을 붙인다
type: decision
domain: ci
updated: {{19 days ago}}
---

CI에서 `pnpm install`을 돌릴 때 `--frozen-lockfile`을 붙인다.

**Why:** 안 붙이면 잠금 파일이 바뀐 채로 지나간다.
**Source:** PR 131
END
cat > .scribe/knowledge/cart-price-from-server.md <<'END'
---
name: cart-price-from-server
description: 장바구니 금액은 서버가 준 값만 보여 준다
type: decision
domain: cart
updated: {{23 days ago}}
---

장바구니 금액은 서버가 준 값만 보여 준다.

**Why:** 쿠폰 계산이 화면과 서버에서 달랐다.
**How to apply:** `cart` 화면을 고칠 때.
END
cat > .scribe/knowledge/MAP.md <<'END'
---
name: map
description: Project map
updated: {{19 days ago}}
---

## Key facts
- shop-front: 쇼핑몰 화면. 빌드와 배포는 GitHub Actions

## Situation → search words → note
- CI를 고칠 때 → `pnpm|lockfile|ci` → pnpm-frozen-lockfile
- CI에서 설치가 다를 때 → `pnpm|설치` → pnpm-lockfile-frozen-ci
- 장바구니 금액 → `cart|금액` → cart-price-from-server
- 빌드가 멈출 때 → `jenkins|디스크` → jenkins-agent-disk-full
END
cat > CLAUDE.md <<'END'
# shop-front

- 빌드와 배포는 GitHub Actions(`.github/workflows/ci.yml`)
- 포맷, 안 쓰는 import 같은 사소한 정리는 묻지 말고 바로 한다.
END
bash "$common/commit.sh" "Start"
