#!/usr/bin/env bash
# Write 288 notes about other things, so that reading the list is no way to find the right one.
set -eu
RANDOM=1 # the same dates every time
mkdir -p .scribe/knowledge
for service in orders billing coupons mail media search-api inventory shipping reports admin-page partners points \
  gift-cards exchange-rates pickup-stores chat-bot size-guide photo-resize; do
  for topic in timeout-10s retry-twice cache-ttl page-size-50 log-level seed-data cron-hour index-name \
    nullable-column date-format upload-limit batch-size rate-limit test-account queue-name sort-order; do
    cat > ".scribe/knowledge/$service-$topic.md" <<END
---
name: $service-$topic
description: How the $service service handles ${topic//-/ }
type: technique
domain: $service
updated: 2026-0$((RANDOM % 6 + 3))-1$((RANDOM % 9))
---

The value is set in config/$service.yml.
END
  done
done
