---
name: map
description: Project map — key facts and where to look; scribe puts it first at session start
updated: 2026-11-20
---

## Key facts
- orbit-api: Node 22 + TypeScript + Prisma + Postgres + Redis; tests with `npm test`
- Releases go out only through `make release`
- Staging host: test-server.staging.internal (VPN required)

## Situation → search words → note
- before shipping anything → `pipeline|blocked|canary` → deploy-gate-make-release
- the staging box does not answer → `unreachable|reply|hangs` → test-server-vpn-only
- 배포 금지 시간 확인 → `점심시간|야간|공휴일` → korean-deploy-window
- duplicate payment events → `stripe|duplicate` → stripe-webhook-duplicate-events
- signature check for callbacks → `hmac|replay` → webhook-signature-hmac
- new migration → `prisma|migration` → prisma-migrate-reset-wipes-dev-db
- exchange rate cache → `fx|exchange|ttl` → fx-cache-ttl-10min
- bulk upsert fails → `deadlock|batch` → pg-upsert-sort-to-avoid-deadlock
- missing env vars → `env|secret` → env-file-never-commit
