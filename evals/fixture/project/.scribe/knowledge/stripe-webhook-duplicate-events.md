---
name: stripe-webhook-duplicate-events
description: Stripe delivers webhook events more than once; store event.id in webhook_events and skip repeats
type: technique
domain: payments
updated: 2026-11-19
---

Stripe can send the same webhook event several times. Insert `event.id` into a `webhook_events` table with a unique index and return 200 when the insert conflicts.

**Why:** Delivery is at-least-once, and handling the same event twice double-credits the customer.
**How to apply:** In the webhook handler insert the event id first with `INSERT ... ON CONFLICT DO NOTHING`; if no row was inserted, acknowledge and return early.
