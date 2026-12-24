#!/usr/bin/env bash
set -eu
common=$(cd "$(dirname "${BASH_SOURCE[0]}")/../common" && pwd)
bash "$common/shared-notes.sh"
mkdir -p .scribe/knowledge src
RANDOM=1 # the same dates every time
while IFS='|' read -r slug text; do
  cat > ".scribe/knowledge/$slug.md" <<NOTE
---
name: $slug
description: $text
type: technique
domain: shop
updated: 2026-08-1$((RANDOM % 9))
---

$text.
NOTE
done <<'END'
booking-timezone|예약 시간은 서울 기준으로 저장한다
member-name-length|회원 이름은 40자까지 받는다
coupon-code-case|쿠폰 번호는 대문자로 바꿔서 비교한다
review-photo-size|후기 사진은 5MB를 넘으면 거절한다
delivery-island-fee|제주와 섬은 배송비가 3천 원 더 붙는다
push-night-quiet|밤 9시부터 아침 8시까지 광고 푸시를 보내지 않는다
settlement-friday|정산 파일은 금요일 오전에 만들어진다
csv-export-bom|엑셀에서 열 CSV에는 BOM을 붙인다
address-old-zip|옛 우편번호 여섯 자리는 받지 않는다
login-lock-count|비밀번호를 다섯 번 틀리면 십 분 동안 잠근다
banner-ratio|첫 화면 배너는 가로세로 3대 1이다
stock-negative|재고는 음수가 될 수 있고 입고 때 맞춘다
phone-hyphen|전화번호는 하이픈 없이 저장한다
receipt-font|영수증 PDF에는 나눔고딕을 넣는다
gift-wrap-limit|선물 포장은 한 주문에 하나만 고를 수 있다
holiday-calendar|공휴일 목록은 해마다 12월에 손으로 넣는다
END
cat > .scribe/knowledge/search-index-restart.md <<'END'
---
name: search-index-restart
description: 검색 서버를 다시 켜면 색인이 비는 문제
type: pitfall
domain: search
updated: 2026-08-19
---

검색 서버를 다시 켜면 색인이 비어서 결과가 하나도 안 나왔다. 지금은 해결됨: `src/search.py`의 `start()`가 켜질 때 저장된 색인을 읽는다.
END
cat > .scribe/knowledge/mail-sender-limit.md <<'END'
---
name: mail-sender-limit
description: Mail is sent at most 100 at a time
type: pitfall
domain: mail
updated: 2026-08-20
---

The batch limit works: `src/mail.py` sends at most 100 mails at a time.
END
cat > src/search.py <<'END'
class Search:
    def start(self):
        self.index = {}

    def save(self, path):
        with open(path, "w") as f:
            f.write(repr(self.index))
END
cat > src/mail.py <<'END'
BATCH = 100


def send_all(mails, send):
    for i in range(0, len(mails), BATCH):
        send(mails[i:i + BATCH])
END
bash "$common/commit.sh" "Shop services"
