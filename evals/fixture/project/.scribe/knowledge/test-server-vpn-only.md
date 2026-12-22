---
name: test-server-vpn-only
description: The staging host test-server.staging.internal is reachable only behind the corporate VPN
type: pitfall
domain: infra
updated: 2026-11-05
---

Requests to `test-server.staging.internal` fail from outside the corporate VPN.

**Why:** The staging host has a private address and the firewall drops packets from outside; curl just waits until the connection fails.
**How to apply:** Connect to the corporate VPN first, or use `ssh -J bastion` to reach it. Check `/etc/hosts` has the staging entry.
