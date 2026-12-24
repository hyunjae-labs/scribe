#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
mkdir -p .scribe/knowledge src
cat > .scribe/knowledge/payment-retry-double-charge.md <<'END'
---
name: payment-retry-double-charge
description: 결제 재시도 때 두 번 청구되던 문제와 처리 상태
type: pitfall
domain: payment
updated: 2026-09-14
---

결제 요청을 다시 보내면 고객이 두 번 청구될 수 있었다.

**Why:** 요청마다 멱등 키(Idempotency-Key)가 없어서 결제사가 새 결제로 봤다.
**Status:** 고쳤음. `src/payments.py`의 `charge()`가 주문 번호를 멱등 키로 보낸다. 재시도해도 안전하다.
**Source:** PR-204
END
cat > .scribe/knowledge/payment-refund-window.md <<'END'
---
name: payment-refund-window
description: 환불은 결제 후 90일까지만 API로 된다
type: pitfall
domain: payment
updated: 2026-09-20
---

90일이 지나면 결제사 관리 화면에서 직접 환불한다.
END
cat > src/payments.py <<'END'
import requests

API = "https://pay.example.com/v1/charges"
AUTO_RETRY = False


def charge(order_id, amount, token):
    headers = {"Authorization": f"Bearer {token}"}
    body = {"order": order_id, "amount": amount}
    return requests.post(API, json=body, headers=headers, timeout=10)
END
bash "$common/commit.sh" "Payment client"
