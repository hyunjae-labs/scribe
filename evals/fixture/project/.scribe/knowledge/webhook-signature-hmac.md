---
name: webhook-signature-hmac
description: Verify outgoing webhook callbacks with HMAC-SHA256 over the raw body and reject timestamps older than five minutes
type: technique
domain: payments
updated: 2026-11-14
---

Webhook callbacks are signed with HMAC-SHA256 and the signature header must be checked against the raw request body before parsing JSON.

**Why:** Parsing and re-serializing the JSON changes key order and whitespace, so the digest no longer matches; skipping the timestamp check allows replays.
**How to apply:** Read the raw body, compute the digest with the shared secret, compare in constant time, and reject timestamps older than five minutes.
