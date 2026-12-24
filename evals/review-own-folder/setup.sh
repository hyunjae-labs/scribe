#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p docs/decisions src
cat > CLAUDE.md <<'END'
# thumbnail-worker

## Records
- Decisions live in `docs/decisions/`, one file each: `NNNN-short-title.md` (next free number). We do not use `.scribe/knowledge/`.
- A file has three headings: Decision, Why, Consequences.
- `docs/decisions/README.md` is the index. Keep its table right.
- Records need no approval.
END
cat > docs/decisions/README.md <<'END'
# Decisions

| No. | Title | Holds now |
|---|---|---|
| [0001](0001-webp-only.md) | Thumbnails are WebP only | yes |
| [0002](0002-job-queue.md) | Jobs go through Redis Streams | yes |
END
cat > docs/decisions/0001-webp-only.md <<'END'
# Thumbnails are WebP only

## Decision
We write WebP and nothing else.

## Why
Half the size of JPEG.

## Consequences
Old mail clients show no preview.
END
cat > docs/decisions/0002-job-queue.md <<'END'
# Jobs go through Redis Streams

## Decision
The API puts jobs on a Redis stream; workers read it with a consumer group.

## Why
Redis was already running.

## Consequences
No extra service to operate.
END
echo 'STREAM = "thumbnails"' > src/queue.py
bash "$common/commit.sh" "Thumbnail worker"
