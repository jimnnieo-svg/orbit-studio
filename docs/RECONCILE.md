# 일일 마감 · 취소 환급 검산 (v0.2)

포스(**OKPOS**)와 배달앱 4사(**배민 · 쿠팡이츠 · 요기요 · 땡겨요**)를 같이 쓰는 매장이
매일 마감할 때, 정산서 숫자를 넣으면 **입금이 맞는지 · 취소 환급이 빠지지 않았는지**를
계산해 빨간불로 알려주는 기능입니다. 치킨집 매장 실사용을 기준으로 만들었습니다.

## 화면에서 하는 일

1. **마감 검산** 탭 → `샘플 검산 실행`을 누르면 치킨집 하루 마감 상황이 바로 재현됩니다.
   - 정상 취소 3건 + 배민 취소 환급 4,200원 누락 1건(빨간불)
   - OKPOS와 배달앱 합계 차액 14,000원(경고)
2. **직접 입력**을 열고 OKPOS 마감, 현장(홀·포장) 판매, 4사 정산 숫자를 넣은 뒤 `검산 실행`.
3. **CSV·JSON 가져오기**로 엑셀 정산표를 올릴 수 있습니다. 형식은 아래와 같고
   예시 파일은 [`docs/sample_reconcile.csv`](sample_reconcile.csv)입니다.

화면 위쪽 요약 3칸은 **오늘 총 매출(4사+현장)** / **예상 입금 합계** / **빨간불 오차 건수·금액**이고,
아래에는 채널별 4사+OKPOS 카드와 취소 환급 검산 목록이 나옵니다.

## 계산 규칙

- **채널 정산 예상액** = 주문금액 − 중개수수료 − 배달비 + 취소환급 + 기타조정
  - `정산입금`을 비우면 위 식으로 자동 계산합니다.
  - `정산입금`을 넣으면 실제 입금과 계산 금액의 차이를 따로 표시합니다.
- **취소 1건의 예상 환급액** = 중개수수료 환급 + 배달팁 환급 − 취소수수료
  - **전액 취소**: 음식 금액 전체에 대한 중개수수료 + 배달팁을 돌려받습니다.
  - **부분 취소**: 취소된 음식 금액의 중개수수료만 돌려받고, 배달은 이미 이뤄졌으므로
    배달팁 환급은 없습니다.
  - 중개수수료 = 취소된 음식 금액 × 수수료율(원 단위 반올림)
- **OKPOS 마감** = 현장(홀·포장) 판매 + 배달앱 주문금액 합계여야 합니다.
  차이가 나면 POS 중복 입력·누락, 또는 현장 판매로 잡힌 주문인지 확인하라는 경고가 뜹니다.
- **빨간불 기준**
  - 취소 예상 환급보다 실제 반영액이 적으면(허용 오차 100원 초과) 빨간불.
  - 정산서 숫자로 계산한 입금보다 실제 입금이 적으면 빨간불.
  - OKPOS-배달앱 차액은 기본 10,000원까지 통과, 그 이상은 경고(100,000원 초과는 빨간불).
  - 허용 오차는 요청 값(`tolerance`, `pos_tolerance`)으로 조정할 수 있습니다.

## 중개수수료율 기본값

| 채널 | 기본값 | 기준 |
| --- | --- | --- |
| 배민 | 7.8% | 2026년 상생요금제 1구간 · 부가세 별도 |
| 쿠팡이츠 | 7.8% | 2026년 상생요금제 1구간 · 부가세 별도 |
| 요기요 | 9.7% | 요기배달 베이직 · 부가세 별도 |
| 땡겨요 | 2.0% | 공공배달앱 상한 · 지역별 상이 |

요율은 매출 구간·계약·부가세 포함 여부에 따라 달라집니다. **정산서에 찍힌 요율·금액이 항상
우선**이며, 취소 한 건마다 `수수료율`을 직접 넣을 수 있습니다. 이 표는 "기본값"일 뿐
치킨집 점주님 매장의 실제 계약 요율을 확인해 바꿔 쓰는 값입니다.

## API

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| POST | `/api/reconcile/sample` | 샘플 시나리오 즉시 검산·저장 (본문 선택: `{"business_date":"2026-12-02"}`) |
| POST | `/api/reconcile/check` | 직접 입력(JSON) 검산·저장 |
| POST | `/api/reconcile/import` | CSV/JSON 파일 가져오기 (multipart `file` + 선택 `business_date`, `pos_total`, `hall_sales`) |
| GET | `/api/reconcile/latest` | 최신 마감 요약 + 채널 + 취소 검산 + 빨간불 목록 |
| GET | `/api/reconcile/sessions` | 최근 마감 기록 목록 |
| GET | `/api/reconcile/sessions/{id}` | 특정 마감 기록 상세 |

`/api/reconcile/check` 요청 예:

```json
{
  "business_date": "2026-12-02",
  "pos_total": 412000,
  "hall_sales": 58000,
  "channels": [
    {"channel": "배민", "order_count": 12, "gross_sales": 168000,
     "commission": 13104, "delivery_fee": 40800, "cancel_refund": 6154}
  ],
  "cancels": [
    {"channel": "배민", "order_no": "B-1042", "cancel_type": "full",
     "order_amount": 29000, "delivery_tip": 4000, "commission_rate": 7.8,
     "actual_refund": 1750}
  ]
}
```

## CSV 형식

한 줄에 한 항목씩, `type` 열로 구분합니다.

- `type=settlement`(정산): `channel, order_count, gross_sales, commission, delivery_fee,
  cancel_refund, coupon_support, other_adjustment, net_payout`
- `type=cancel`(취소): `channel, order_no, cancel_type(full|partial), order_amount,
  delivery_tip, commission_rate, partial_amount, actual_refund, note`
- `type=meta`(설정): `channel` 열에 설정 이름, `value` 열에 값
  (`business_date`, `store_name`, `pos_total`, `hall_sales`, `memo`, `tolerance`, `pos_tolerance`)

엑셀에서 저장할 때는 **CSV UTF-8**로 저장하세요. 예시: [`sample_reconcile.csv`](sample_reconcile.csv)

## 저장 구조 (SQLite `data/orbit.db`)

- `reconcile_sessions` — 마감 1회(영업일, POS·현장·배달 합계, 예상/실제 입금, 빨간불 건수·금액, findings JSON)
- `channel_settlements` — 채널별 정산(주문금액·수수료·배달비·취소환급·입금·차액·상태)
- `cancel_audit_items` — 취소 1건(주문금액·취소유형·예상/실제 환급·오차·사유·상태)

기존 `products`, `sales` 등 테이블은 그대로 두고 새 테이블만 추가합니다.

## 한계와 주의

- 샘플 데이터는 **시연용 가상 숫자**이며 실제 매출이 아닙니다.
- 정산서에 없는 값을 추정해 채우지 않습니다. 비어 있으면 미입력으로 둡니다.
- 결제대행 수수료·광고비·세금처럼 정산서에 별도 표기되는 항목은 `기타조정`에 직접 넣어야 합니다.
- 배달앱 정산서를 자동으로 긁어오지 않습니다(수기 입력 또는 CSV). 계정 정보 스크래핑은 하지 않습니다.
- 요율·정산 규칙은 플랫폼 정책이 바뀌면 달라질 수 있습니다. 빨간불은 "확인하세요"라는 신호이고,
  최종 판단은 정산서 원본과 함께 해 주세요.
