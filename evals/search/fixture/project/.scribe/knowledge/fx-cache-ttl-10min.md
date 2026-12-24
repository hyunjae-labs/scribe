---
name: fx-cache-ttl-10min
description: Exchange-rate cache keys use a 10 minute TTL with stale-while-revalidate and a snapshot per batch run
type: decision
domain: cache
updated: 2026-11-20
---

Exchange rates are cached in Redis under `fx:rate:{currency}:{date}` with a 10 minute TTL and stale-while-revalidate.

**Why:** A one hour TTL changed the rate in the middle of a batch run and produced two different totals in the same report.
**How to apply:** Read the cached rate first, refresh in the background when stale, and pin the batch to a `fx_rate_snapshot` row.
