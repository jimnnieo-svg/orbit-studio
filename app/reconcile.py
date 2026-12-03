"""일일 마감 검산 — 배달 4사 + OKPOS 포스 대조와 취소 환급 검산.

치킨집 점주님(치킨집) 매장 기준:
  · 포스는 OKPOS, 배달앱은 배민·쿠팡이츠·요기요·땡겨요 4사를 쓴다.
  · 매일 마감 때 채널별 정산서 숫자를 입력하면, 정산 입금액이 맞는지,
    OKPOS 마감과 배달앱 합계가 맞는지, 취소 건의 수수료·배달팁 환급이
    제대로 돌아왔는지 계산해 빨간불로 표시한다.

매장 공책(마감 노트) 구조도 그대로 받는다. 실제 12/2 마감 공책·영수증 기준:
  · 홀·포장·네이버 소계 = OKPOS 신용카드 + 현금·계좌이체 + 네이버포장(금액·건수)
  · 배달앱 소계 = 배민 + 땡겨요 + 쿠팡이츠 + 요기요
    - 배민은 정산 요약지의 총 결제금액·건수·한그릇 금액/건수·취소 금액/건수를 받는다.
  · 자가배달 건수는 매출과 별도로 적는다(가게가 직접 배달한 건).
  · 당일 발주·운영 지출(닭 발주·식용유·기름값 등)을 여러 건 적고 합계를 뺀다.
  · 공책에 적은 총매출을 함께 넣으면 계산 합계와 맞는지 검산한다.

계산 규칙(화면에도 같은 문장으로 안내한다):
  · 홀·포장·네이버 소계 = 신용카드 + 현금·계좌이체 + 네이버포장
  · 총매출 = 홀·포장·네이버 소계 + 배달앱 소계
  · 매출−지출 잔액 = 총매출 − 당일 발주·운영 지출 합계
  · 채널 정산 예상액 = 주문금액 − 중개수수료 − 배달비 + 취소환급 + 기타조정
  · 취소 1건 예상 환급액 = 중개수수료 환급 + 배달팁 환급 − 취소수수료
    - 전액 취소: 음식 금액 전체에 대한 수수료 + 배달팁을 돌려받는다.
    - 부분 취소: 취소된 음식 금액의 수수료만 돌려받고, 배달은 이미 이뤄졌으므로
      배달팁 환급은 없다.
  · 기본(구) 입력: OKPOS 마감 = 현장(홀·포장) 판매 + 배달앱 주문금액 합계
    - 홀 카드/현금/네이버를 나눠 넣는 새 구조에서는 POS 영수증 실매출을
      카드 매출(+현금)과 대조한다. POS에 배달 주문이 찍히지 않는 매장이기 때문이다.

중개수수료율 기본값은 2026년 상생요금제 1구간 공개 요율(부가세 별도)이다.
계약·구간마다 다르므로 화면에서 수정할 수 있고, 정산서에 찍힌 금액이 항상 우선한다.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .calc import won
from .db import connect, now

KST = timezone(timedelta(hours=9))


def kst_today():
    """매장(한국) 기준 영업일. 서버가 UTC여도 날짜가 하루 밀리지 않게 한다."""
    return datetime.now(KST).date()

DELIVERY_CHANNELS = ['배민', '쿠팡이츠', '요기요', '땡겨요']
# 실제 마감 공책·OKPOS 영수증의 영업일자(마감은 다음 날 새벽).
SAMPLE_BUSINESS_DATE = '2026-12-02'
CHANNEL_ORDER = ['OKPOS'] + DELIVERY_CHANNELS

CHANNEL_DEFAULTS = {
    'OKPOS': {'label': 'OKPOS 포스', 'commission_rate': 0.0, 'note': '매장 포스 마감'},
    '배민': {'label': '배민', 'commission_rate': 7.8, 'note': '배민배달 1구간 · 부가세 별도'},
    '쿠팡이츠': {'label': '쿠팡이츠', 'commission_rate': 7.8, 'note': '쿠팡이츠 1구간 · 부가세 별도'},
    '요기요': {'label': '요기요', 'commission_rate': 9.7, 'note': '요기배달 베이직 · 부가세 별도'},
    '땡겨요': {'label': '땡겨요', 'commission_rate': 2.0, 'note': '공공배달앱 상한 · 지역별 상이'},
}

CANCEL_TYPE_LABELS = {'full': '전액 취소', 'partial': '부분 취소'}

# 당일 발주·운영 지출은 공책처럼 여러 줄로 적는다. 한 마감에 40줄까지.
MAX_EXPENSES = 40

# 채널별 카드 문구에 쓰는 기본 정산 흐름 설명
CHANNEL_HELP = {
    'OKPOS': '포스 마감 금액입니다. 배달 주문도 포스에 찍히면 여기에 포함됩니다.',
    '배민': '중개수수료와 가게 부담 배달비를 뺀 정산 예상액입니다.',
    '쿠팡이츠': '중개수수료와 가게 부담 배달비를 뺀 정산 예상액입니다.',
    '요기요': '중개수수료와 가게 부담 배달비를 뺀 정산 예상액입니다.',
    '땡겨요': '공공배달앱이라 수수료가 낮습니다. 지역 요율을 확인하세요.',
}


def _int(value, default=0):
    if value is None or value == '':
        return default
    return int(value)


def audit_expenses(raw_items):
    """당일 발주·운영 지출 줄을 검사한다. 빈 줄은 버리고 순서는 그대로 둔다."""
    out = []
    for idx, raw in enumerate(list(raw_items or []), start=1):
        if not isinstance(raw, dict):
            raise ValueError(f'{idx}번째 지출 줄 형식이 올바르지 않습니다.')
        name = str(raw.get('name') or '').strip()[:80]
        amount = _int(raw.get('amount'))
        if not name and not amount:
            continue
        if not name:
            raise ValueError(f'{idx}번째 지출 항목 이름을 입력해 주세요.')
        if amount < 0:
            raise ValueError(f'{name} 지출은 0원 이상이어야 합니다.')
        out.append({'name': name, 'amount': amount})
    if len(out) > MAX_EXPENSES:
        raise ValueError(f'지출 항목은 한 번에 {MAX_EXPENSES}개까지 기록할 수 있습니다.')
    return out


def channel_label(channel):
    return CHANNEL_DEFAULTS.get(channel, {}).get('label', channel)


def _rate(value, channel):
    if value in (None, ''):
        return float(CHANNEL_DEFAULTS[channel]['commission_rate'])
    rate = float(value)
    if rate < 0 or rate > 100:
        raise ValueError('중개수수료율은 0~100% 사이여야 합니다.')
    return rate


def _reason_ok(commission_refund, tip_refund, cancel_fee):
    parts = []
    if commission_refund:
        parts.append(f'중개수수료 {commission_refund:,}원')
    if tip_refund:
        parts.append(f'배달팁 {tip_refund:,}원')
    if cancel_fee:
        parts.append(f'취소수수료 {cancel_fee:,}원 차감')
    if not parts:
        return '환급 대상 없음 · 정상'
    return '정상 · ' + ' + '.join(parts) + ' 환급 확인'


def _reason_short(difference, commission_refund, tip_refund):
    """덜 돌아온 금액을 항목별로 나눠 설명한다(배달팁 → 중개수수료 순)."""
    remaining = difference
    missing_tip = min(remaining, tip_refund)
    remaining -= missing_tip
    missing_commission = min(remaining, commission_refund)
    remaining -= missing_commission
    parts = []
    if missing_tip:
        parts.append(f'배달팁 {missing_tip:,}원')
    if missing_commission:
        parts.append(f'중개수수료 {missing_commission:,}원')
    if remaining > 0:
        parts.append(f'기타 {remaining:,}원')
    return ' + '.join(parts) + ' 환급 누락 의심'


def audit_item(raw, tolerance=100):
    """취소 1건을 검산한다. difference는 양수일 때 '덜 돌아온 금액'이다."""
    channel = str(raw.get('channel', '')).strip()
    if channel not in DELIVERY_CHANNELS:
        raise ValueError(f'취소 검산은 배달앱 4사만 가능합니다: {channel or "(채널 없음)"}')
    cancel_type = str(raw.get('cancel_type') or 'full')
    if cancel_type not in CANCEL_TYPE_LABELS:
        raise ValueError('취소 유형은 full(전액) 또는 partial(부분)이어야 합니다.')
    order_amount = _int(raw.get('order_amount'))
    if order_amount <= 0:
        raise ValueError('취소 주문금액을 입력해 주세요.')
    tip = _int(raw.get('delivery_tip'))
    if tip > order_amount:
        raise ValueError('배달팁이 주문금액보다 클 수 없습니다.')
    rate = _rate(raw.get('commission_rate'), channel)
    food_amount = order_amount - tip
    if cancel_type == 'partial':
        cancelled_food = _int(raw.get('partial_amount'))
        if cancelled_food <= 0:
            raise ValueError('부분 취소 금액을 입력해 주세요.')
        if cancelled_food > food_amount:
            raise ValueError('부분 취소 금액이 주문 음식 금액보다 클 수 없습니다.')
        tip_refund = 0  # 배달이 이미 이뤄진 뒤의 부분 취소
    else:
        cancelled_food = food_amount
        tip_refund = tip
    commission_refund = won(Decimal(cancelled_food) * Decimal(str(rate)) / Decimal(100))
    cancel_fee = _int(raw.get('cancel_fee'))
    expected = max(0, commission_refund + tip_refund - cancel_fee)
    actual = _int(raw.get('actual_refund'))
    difference = expected - actual
    if difference > tolerance:
        status = 'red'
        reason = _reason_short(difference, commission_refund, tip_refund)
    elif difference < -tolerance:
        status = 'warn'
        reason = f'예상보다 {-difference:,}원 더 환급됨 · 중복 환급 여부 확인'
    else:
        status = 'ok'
        reason = _reason_ok(commission_refund, tip_refund, cancel_fee)
    return {
        'channel': channel,
        'channel_label': channel_label(channel),
        'order_no': str(raw.get('order_no') or '').strip(),
        'cancel_type': cancel_type,
        'cancel_type_label': CANCEL_TYPE_LABELS[cancel_type],
        'order_amount': order_amount,
        'partial_amount': _int(raw.get('partial_amount')),
        'delivery_tip': tip,
        'food_amount': food_amount,
        'commission_rate': rate,
        'commission_refund': commission_refund,
        'tip_refund': tip_refund,
        'cancel_fee': cancel_fee,
        'expected_refund': expected,
        'actual_refund': actual,
        'difference': difference,
        'status': status,
        'reason': reason,
        'note': str(raw.get('note') or '')[:300],
    }


def channel_row(raw, items, tolerance=100):
    """채널 정산 1줄을 계산한다. items는 이 채널의 취소 검산 결과."""
    channel = str(raw.get('channel', '')).strip()
    if channel not in DELIVERY_CHANNELS:
        raise ValueError(f'정산 채널은 배달앱 4사만 가능합니다: {channel or "(채널 없음)"}')
    gross = _int(raw.get('gross_sales'))
    commission = _int(raw.get('commission'))
    delivery_fee = _int(raw.get('delivery_fee'))
    coupon = _int(raw.get('coupon_support'))
    other = _int(raw.get('other_adjustment'))
    cancel_refund = _int(raw.get('cancel_refund'))
    # 배달앱 매출요약지의 '취소 금액·건수'는 주문 취소 자체의 금액이고,
    # 정산서의 취소환급(돌려받은 돈)과는 다른 칸이다. 둘 다 남겨 둔다.
    cancel_amount = _int(raw.get('cancel_amount'))
    cancel_count = _int(raw.get('cancel_count'))
    han_greut_amount = _int(raw.get('han_greut_amount'))
    han_greut_count = _int(raw.get('han_greut_count'))
    if items and cancel_refund == 0:
        # 정산서 취소·환급 칸을 비워 두면 검산한 실제 환급액으로 채운다.
        cancel_refund = sum(i['actual_refund'] for i in items)
    for name, value in [('주문금액', gross), ('중개수수료', commission), ('배달비', delivery_fee),
                        ('취소환급', cancel_refund), ('취소금액', cancel_amount),
                        ('한그릇 금액', han_greut_amount)]:
        if value < 0:
            raise ValueError(f'{channel} {name}은 0원 이상이어야 합니다.')
    for name, value in [('취소건수', cancel_count), ('한그릇 건수', han_greut_count)]:
        if value < 0:
            raise ValueError(f'{channel} {name}는 0건 이상이어야 합니다.')
    if han_greut_amount > gross:
        raise ValueError(f'{channel} 한그릇 금액이 총 결제금액보다 클 수 없습니다.')
    if cancel_amount > gross:
        raise ValueError(f'{channel} 취소 금액이 총 결제금액보다 클 수 없습니다.')
    statement_total = gross - commission - delivery_fee + cancel_refund + coupon + other
    provided = raw.get('net_payout') not in (None, '')
    net = _int(raw.get('net_payout')) if provided else statement_total
    # 정산서(수수료·배달비·입금)를 아직 안 넣은 채널은 주문금액만 집계한다.
    settlement_known = bool(provided or commission or delivery_fee or cancel_refund
                            or coupon or other or items)
    statement_gap = net - statement_total
    expected_cancel = sum(i['expected_refund'] for i in items) if items else cancel_refund
    expected_payout = gross - commission - delivery_fee + expected_cancel + coupon + other
    gap = net - expected_payout
    red_item = any(i['status'] == 'red' for i in items)
    if red_item or statement_gap < -tolerance:
        status = 'red'
    elif abs(statement_gap) > tolerance or any(i['status'] == 'warn' for i in items):
        status = 'warn'
    else:
        status = 'ok'
    return {
        'channel': channel,
        'channel_label': channel_label(channel),
        'provided': provided or gross > 0 or bool(raw.get('confirmed')),
        'settlement_known': settlement_known,
        'order_count': _int(raw.get('order_count')),
        'gross_sales': gross,
        'commission': commission,
        'delivery_fee': delivery_fee,
        'cancel_refund': cancel_refund,
        'cancel_amount': cancel_amount,
        'cancel_count': cancel_count,
        'han_greut_amount': han_greut_amount,
        'han_greut_count': han_greut_count,
        'coupon_support': coupon,
        'other_adjustment': other,
        'net_payout': net,
        'expected_cancel_refund': expected_cancel,
        'expected_payout': expected_payout,
        'gap': gap,
        'statement_gap': statement_gap,
        'status': status,
        'note': str(raw.get('note') or '')[:300],
    }


def pos_check(pos_total, hall_sales, delivery_rows, pos_tolerance=10_000, breakdown=None):
    """OKPOS 마감 대조.

    기본(구) 구조: OKPOS 마감 = 현장 판매 + 배달앱 주문금액.
    공책 구조(breakdown): OKPOS 영수증 실매출 = 홀·포장 카드(+POS에 찍힌 현금).
    배달 주문은 포스에 찍히지 않는 매장이라 배달앱 합계와 비교하지 않는다.
    """
    pos_total = _int(pos_total)
    hall_sales = _int(hall_sales)
    delivery_total = sum(r['gross_sales'] for r in delivery_rows)
    if breakdown:
        card = _int(breakdown.get('card_sales'))
        cash = _int(breakdown.get('cash_sales'))
        if pos_total == 0:
            return {'pos_expected_delivery': 0, 'pos_gap': 0, 'pos_status': 'skip',
                    'pos_message': 'OKPOS 영수증 실매출이 입력되지 않았습니다.'}
        gap = pos_total - card
        if abs(gap) <= pos_tolerance:
            return {'pos_expected_delivery': card, 'pos_gap': gap, 'pos_status': 'ok',
                    'pos_message': 'OKPOS 영수증 실매출과 신용카드 매출이 맞습니다.'}
        if cash and abs(gap - cash) <= pos_tolerance:
            return {'pos_expected_delivery': card + cash, 'pos_gap': gap, 'pos_status': 'ok',
                    'pos_message': 'OKPOS에 현금·계좌이체 매출까지 함께 찍힌 것으로 확인했어요.'}
        severity = 'red' if abs(gap) > 100_000 else 'warn'
        if gap > 0:
            message = (f'OKPOS 영수증 실매출이 카드(＋현금) 합계보다 {gap:,}원 많아요. '
                       'POS에 다른 결제수단이 찍혔는지, 카드 매출을 덜 적지 않았는지 확인하세요.')
        else:
            message = (f'OKPOS 영수증 실매출이 카드 매출보다 {-gap:,}원 적어요. '
                       '카드 승인 건수가 POS에 모두 찍혔는지 확인하세요.')
        return {'pos_expected_delivery': card, 'pos_gap': gap, 'pos_status': severity,
                'pos_message': message}
    if hall_sales > pos_total:
        raise ValueError('현장 판매가 OKPOS 마감 금액보다 클 수 없습니다.')
    pos_delivery = pos_total - hall_sales
    gap = pos_delivery - delivery_total
    if pos_total == 0:
        return {'pos_expected_delivery': 0, 'pos_gap': 0, 'pos_status': 'skip',
                'pos_message': 'OKPOS 마감 금액이 입력되지 않았습니다.'}
    if gap > pos_tolerance:
        severity = 'red' if gap > 100_000 else 'warn'
        message = (f'OKPOS에 찍힌 배달 금액이 배달앱 합계보다 {gap:,}원 많아요. '
                   'POS 중복 입력이거나 배달앱 누락 주문인지 확인하세요.')
        return {'pos_expected_delivery': pos_delivery, 'pos_gap': gap, 'pos_status': severity,
                'pos_message': message}
    if gap < -pos_tolerance:
        severity = 'red' if -gap > 100_000 else 'warn'
        message = (f'OKPOS에 찍힌 배달 금액이 배달앱 합계보다 {-gap:,}원 적어요. '
                   'POS 입력 누락 또는 현장 판매로 잡힌 주문인지 확인하세요.')
        return {'pos_expected_delivery': pos_delivery, 'pos_gap': gap, 'pos_status': severity,
                'pos_message': message}
    return {'pos_expected_delivery': pos_delivery, 'pos_gap': gap, 'pos_status': 'ok',
            'pos_message': 'OKPOS 마감과 배달앱 합계가 맞습니다.'}


def build(*, business_date, store_name='치킨집 매장', pos_total=0, hall_sales=None,
          card_sales=0, cash_sales=0, naver_amount=0, naver_count=0,
          self_delivery_count=0, expenses=None, book_total=0,
          channels=None, cancels=None, memo='', tolerance=100, pos_tolerance=10_000):
    """입력 전체를 검산해 저장 가능한 결과 payload를 만든다.

    hall_sales를 직접 넣는 기존 방식과, 카드·현금·네이버포장을 나눠 넣는
    공책 방식을 모두 받는다. 나눠 넣은 값이 하나라도 있으면 그 합계를 쓴다.
    """
    tolerance = max(0, int(tolerance))
    pos_tolerance = max(0, int(pos_tolerance))
    card_sales = _int(card_sales)
    cash_sales = _int(cash_sales)
    naver_amount = _int(naver_amount)
    naver_count = _int(naver_count)
    for name, value in [('신용카드 매출', card_sales), ('현금·계좌이체 매출', cash_sales),
                        ('네이버포장 매출', naver_amount)]:
        if value < 0:
            raise ValueError(f'{name}은 0원 이상이어야 합니다.')
    if naver_count < 0:
        raise ValueError('네이버포장 건수는 0건 이상이어야 합니다.')
    self_delivery_count = _int(self_delivery_count)
    if self_delivery_count < 0:
        raise ValueError('자가배달 건수는 0건 이상이어야 합니다.')
    breakdown = bool(card_sales or cash_sales or naver_amount or naver_count)
    if breakdown:
        hall_total = card_sales + cash_sales + naver_amount
        mode = 'breakdown'
    else:
        hall_total = _int(hall_sales)
        mode = 'legacy'
    expense_rows = audit_expenses(expenses)
    expense_total = sum(e['amount'] for e in expense_rows)
    raw_channels = list(channels or [])
    seen = set()
    for raw in raw_channels:
        name = str(raw.get('channel', '')).strip()
        if name == 'OKPOS':
            raise ValueError('OKPOS는 채널 정산이 아니라 마감 금액 칸(pos_total)에 입력합니다.')
        if name in seen:
            raise ValueError(f'{name} 정산이 두 번 들어 있습니다.')
        seen.add(name)
    items = [audit_item(raw, tolerance) for raw in (cancels or [])]
    provided = {str(r.get('channel')).strip(): r for r in raw_channels}
    rows = [channel_row(provided.get(ch, {'channel': ch}),
                        [i for i in items if i['channel'] == ch], tolerance)
            for ch in DELIVERY_CHANNELS]
    delivery_total = sum(r['gross_sales'] for r in rows)
    pos = pos_check(pos_total, hall_total, rows, pos_tolerance,
                    breakdown={'card_sales': card_sales, 'cash_sales': cash_sales} if breakdown else None)
    total_sales = delivery_total + hall_total
    net_balance = total_sales - expense_total
    # 정산서(수수료·입금)가 없는 채널은 '예상 입금'에 넣지 않는다.
    expected_deposit_total = sum(r['expected_payout'] for r in rows if r['settlement_known']) + hall_total
    actual_deposit_total = sum(r['net_payout'] for r in rows if r['settlement_known']) + hall_total
    book_total = _int(book_total)
    if book_total < 0:
        raise ValueError('공책에 적은 총매출은 0원 이상이어야 합니다.')
    book_gap = book_total - total_sales if book_total else 0
    if not book_total:
        book_status = 'skip'
    elif abs(book_gap) <= tolerance:
        book_status = 'ok'
    else:
        book_status = 'red'

    findings = []
    if book_status == 'red':
        if book_gap > 0:
            detail = (f'공책에 적은 총매출이 계산 합계보다 {book_gap:,}원 많습니다. '
                      '빠진 매출이 있는지 확인하세요.')
        else:
            detail = (f'공책에 적은 총매출이 계산 합계보다 {-book_gap:,}원 적습니다. '
                      '중복으로 더했거나 빠진 채널이 없는지 확인하세요.')
        findings.append({
            'type': 'book_gap', 'severity': 'red', 'channel': '', 'order_no': '',
            'amount': abs(book_gap), 'expected': total_sales, 'actual': book_total,
            'title': f'공책 총매출과 계산 합계 {abs(book_gap):,}원 차이', 'detail': detail,
        })
    for item in items:
        if item['status'] == 'ok':
            continue
        severity = 'red' if item['status'] == 'red' else 'warn'
        amount = abs(item['difference'])
        if severity == 'red':
            title = f"{item['channel']} 취소 환급 {amount:,}원 누락 의심"
        else:
            title = f"{item['channel']} 취소 환급 {amount:,}원 더 들어옴"
        findings.append({
            'type': 'cancel_refund', 'severity': severity, 'channel': item['channel'],
            'order_no': item['order_no'], 'amount': amount,
            'expected': item['expected_refund'], 'actual': item['actual_refund'],
            'title': title, 'detail': item['reason'],
        })
    for row in rows:
        if abs(row['statement_gap']) <= tolerance:
            continue
        severity = 'red' if row['statement_gap'] < -tolerance else 'warn'
        amount = abs(row['statement_gap'])
        if severity == 'red':
            title = f"{row['channel']} 정산 입금이 계산보다 {amount:,}원 적어요"
            detail = '정산서 숫자(주문금액−수수료−배달비+취소환급)로 계산한 금액보다 실제 입금이 적습니다.'
        else:
            title = f"{row['channel']} 정산 입금이 계산보다 {amount:,}원 많아요"
            detail = '정산서 숫자로 계산한 금액보다 실제 입금이 많습니다. 기타 조정 항목을 확인하세요.'
        findings.append({
            'type': 'payout_gap', 'severity': severity, 'channel': row['channel'],
            'order_no': '', 'amount': amount, 'expected': row['expected_payout'],
            'actual': row['net_payout'], 'title': title, 'detail': detail,
        })
    if pos['pos_status'] in ('red', 'warn'):
        if breakdown:
            title = f"OKPOS 영수증-카드 매출 차액 {abs(pos['pos_gap']):,}원"
            actual = card_sales
        else:
            title = f"OKPOS-배달앱 차액 {abs(pos['pos_gap']):,}원"
            actual = delivery_total
        findings.append({
            'type': 'pos_gap', 'severity': pos['pos_status'], 'channel': 'OKPOS',
            'order_no': '', 'amount': abs(pos['pos_gap']),
            'expected': pos['pos_expected_delivery'], 'actual': actual,
            'title': title, 'detail': pos['pos_message'],
        })

    red = [f for f in findings if f['severity'] == 'red']
    warn = [f for f in findings if f['severity'] == 'warn']
    okpos_row = {
        'channel': 'OKPOS', 'channel_label': channel_label('OKPOS'), 'provided': _int(pos_total) > 0,
        'settlement_known': False, 'order_count': 0, 'gross_sales': _int(pos_total),
        'commission': 0, 'delivery_fee': 0, 'cancel_refund': 0, 'cancel_amount': 0,
        'cancel_count': 0, 'han_greut_amount': 0, 'han_greut_count': 0,
        'coupon_support': 0, 'other_adjustment': 0,
        'net_payout': _int(pos_total), 'expected_cancel_refund': 0, 'expected_payout': _int(pos_total),
        'gap': 0, 'statement_gap': 0, 'status': pos['pos_status'] if pos['pos_status'] != 'skip' else 'ok',
        'note': pos['pos_message'], 'is_pos': True,
    }
    return {
        'session': {
            'business_date': business_date if isinstance(business_date, str) else str(business_date),
            'store_name': (store_name or '치킨집 매장').strip()[:80],
            'source': 'manual', 'memo': (memo or '')[:1000],
            'tolerance': tolerance, 'pos_tolerance': pos_tolerance, 'mode': mode,
        },
        'summary': {
            'mode': mode,
            'total_sales': total_sales,
            'delivery_total': delivery_total,
            'hall_sales': hall_total,
            'card_sales': card_sales,
            'cash_sales': cash_sales,
            'naver_amount': naver_amount,
            'naver_count': naver_count,
            'self_delivery_count': self_delivery_count,
            'expense_total': expense_total,
            'net_balance': net_balance,
            'book_total': book_total,
            'book_gap': book_gap,
            'book_status': book_status,
            'pos_total': _int(pos_total),
            'pos_expected_delivery': pos['pos_expected_delivery'],
            'pos_gap': pos['pos_gap'],
            'pos_status': pos['pos_status'],
            'pos_message': pos['pos_message'],
            'expected_deposit_total': expected_deposit_total,
            'actual_deposit_total': actual_deposit_total,
            'deposit_gap': actual_deposit_total - expected_deposit_total,
            'cancel_expected_total': sum(i['expected_refund'] for i in items),
            'cancel_actual_total': sum(i['actual_refund'] for i in items),
            'red_count': len(red),
            'red_amount': sum(f['amount'] for f in red),
            'warn_count': len(warn),
            'warn_amount': sum(f['amount'] for f in warn),
        },
        'channels': [okpos_row] + rows,
        'expenses': expense_rows,
        'cancels': items,
        'findings': findings,
        'history': [],
    }


def sample_input(business_date=None, demo_cancel=False):
    """실제 12/2 마감 공책·영수증 구조(익명 '치킨집 매장')를 그대로 옮긴 입력값.

    · OKPOS 마감정산서: 실매출 154,000 · 신용카드 5건 154,000 · 현금 0 · 시재 336,500
    · 손글씨: 현금·계좌이체 80,000 · 네이버포장 15,000(1건) → 홀·포장·네이버 249,000
    · 배민 매출요약: 총 결제 634,400(40건) · 한그릇 51,600(4건) · 취소 0건
    · 땡겨요: 23,000원 1건 + 16,500원 1건 = 39,500(2건) · 쿠팡이츠 0 · 요기요 0
    · 당일 지출: 닭 발주 294,800 · 식용유 204,000 · 기름값 12,000 = 510,800
    · 총매출 922,900 · 잔액 412,100 · 자가배달 3건

    demo_cancel=True이면 취소 환급 빨간불을 보여 주는 예시 1건을 더한다(실제 12/2 취소 0건).
    영업일 기본값은 영수증의 영업일자인 12/2다(마감은 12/3 새벽에 했다).
    """
    day = business_date or SAMPLE_BUSINESS_DATE
    sample = {
        'business_date': day,
        'store_name': '치킨집 매장',
        'pos_total': 154_000,
        'card_sales': 154_000,
        'cash_sales': 80_000,
        'naver_amount': 15_000,
        'naver_count': 1,
        'self_delivery_count': 3,
        'book_total': 922_900,
        'expenses': [
            {'name': '닭 발주', 'amount': 294_800},
            {'name': '식용유', 'amount': 204_000},
            {'name': '기름값', 'amount': 12_000},
        ],
        'channels': [
            {'channel': '배민', 'order_count': 40, 'gross_sales': 634_400,
             'han_greut_amount': 51_600, 'han_greut_count': 4,
             'cancel_amount': 0, 'cancel_count': 0, 'confirmed': True,
             'note': '매출요약: 결제완료 40건 · 한그릇 4건'},
            {'channel': '땡겨요', 'order_count': 2, 'gross_sales': 39_500,
             'cancel_amount': 0, 'cancel_count': 0, 'confirmed': True,
             'note': '23,000원 1건 + 16,500원 1건'},
            {'channel': '쿠팡이츠', 'order_count': 0, 'gross_sales': 0,
             'cancel_amount': 0, 'cancel_count': 0, 'confirmed': True, 'note': '0건'},
            {'channel': '요기요', 'order_count': 0, 'gross_sales': 0,
             'cancel_amount': 0, 'cancel_count': 0, 'confirmed': True, 'note': '0건'},
        ],
        'cancels': [],
        'memo': ('12/2 실제 마감 구조: OKPOS 카드 154,000 · 현금/이체 80,000 · 네이버포장 15,000(1건) '
                 '· 배민 634,400(40건, 한그릇 51,600/4건) · 땡겨요 39,500(2건) '
                 '· 발주지출 510,800 · 자가배달 3건'),
    }
    if demo_cancel:
        # 25,000 × 7.8% = 1,950 + 배달팁 4,000 = 5,950 환급 대상, 실제 1,750 → 4,200원 누락 예시
        sample['cancels'] = [
            {'channel': '배민', 'order_no': 'B-1042', 'cancel_type': 'full',
             'order_amount': 29_000, 'delivery_tip': 4_000, 'commission_rate': 7.8,
             'actual_refund': 1_750, 'note': '취소 환급 빨간불 예시(실제 12/2 취소 0건)'},
        ]
        sample['memo'] += ' · 취소 환급 검산 예시 1건 포함'
    return sample


def sample_payload(business_date=None, demo_cancel=False):
    """실제 마감 공책 샘플을 검산해 저장 가능한 payload로 만든다."""
    payload = build(**sample_input(business_date, demo_cancel))
    payload['session']['source'] = 'sample'
    return payload


_LABELS = {c: channel_label(c) for c in CHANNEL_ORDER}


def _decorate(payload):
    for row in payload.get('channels', []):
        row['channel_label'] = _LABELS.get(row['channel'], row['channel'])
        row['is_pos'] = row['channel'] == 'OKPOS'
        row['help'] = CHANNEL_HELP.get(row['channel'], '')
    for item in payload.get('cancels', []):
        item['channel_label'] = _LABELS.get(item['channel'], item['channel'])
        item['cancel_type_label'] = CANCEL_TYPE_LABELS.get(item['cancel_type'], item['cancel_type'])
    return payload


def history(limit=8):
    with connect() as con:
        return [dict(r) for r in con.execute(
            '''SELECT id,business_date,source,red_count,red_amount,warn_count,total_sales,
                      expense_total,net_balance,self_delivery_count,created_at
               FROM reconcile_sessions ORDER BY id DESC LIMIT ?''', (limit,))]


def save(payload, source=None):
    """검산 결과를 세션·채널·취소 항목으로 저장하고 저장된 payload를 돌려준다."""
    import json
    meta = payload['session']
    summary = payload['summary']
    source = source or meta.get('source') or 'manual'
    created_at = meta.get('created_at') or now()
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        cur = con.execute('''INSERT INTO reconcile_sessions(
            business_date,store_name,source,memo,pos_total,hall_sales,delivery_total,total_sales,
            expected_deposit_total,actual_deposit_total,pos_expected_delivery,pos_gap,pos_status,
            cancel_expected_total,cancel_actual_total,red_count,red_amount,warn_count,warn_amount,
            card_sales,cash_sales,naver_amount,naver_count,self_delivery_count,
            expense_total,net_balance,book_total,mode,tolerance,pos_tolerance,
            findings_json,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            meta['business_date'], meta['store_name'], source, meta.get('memo', ''),
            summary['pos_total'], summary['hall_sales'], summary['delivery_total'],
            summary['total_sales'], summary['expected_deposit_total'], summary['actual_deposit_total'],
            summary['pos_expected_delivery'], summary['pos_gap'], summary['pos_status'],
            summary['cancel_expected_total'], summary['cancel_actual_total'],
            summary['red_count'], summary['red_amount'], summary['warn_count'], summary['warn_amount'],
            summary['card_sales'], summary['cash_sales'], summary['naver_amount'],
            summary['naver_count'], summary['self_delivery_count'], summary['expense_total'],
            summary['net_balance'], summary['book_total'], summary['mode'],
            meta.get('tolerance', 100), meta.get('pos_tolerance', 10_000),
            json.dumps(payload['findings'], ensure_ascii=False), created_at))
        session_id = cur.lastrowid
        for row in payload['channels']:
            con.execute('''INSERT INTO channel_settlements(
                session_id,channel,provided,settlement_known,order_count,gross_sales,commission,
                delivery_fee,cancel_refund,cancel_amount,cancel_count,han_greut_amount,
                han_greut_count,coupon_support,other_adjustment,net_payout,expected_cancel_refund,
                expected_payout,gap,statement_gap,status,note)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                session_id, row['channel'], int(bool(row.get('provided'))),
                int(bool(row.get('settlement_known'))), row['order_count'],
                row['gross_sales'], row['commission'], row['delivery_fee'], row['cancel_refund'],
                row.get('cancel_amount', 0), row.get('cancel_count', 0),
                row.get('han_greut_amount', 0), row.get('han_greut_count', 0),
                row['coupon_support'], row['other_adjustment'], row['net_payout'],
                row['expected_cancel_refund'], row['expected_payout'], row['gap'],
                row['statement_gap'], row['status'], row.get('note', '')))
        for idx, expense in enumerate(payload.get('expenses', [])):
            con.execute('''INSERT INTO reconcile_expenses(session_id,name,amount,sort_order)
                VALUES(?,?,?,?)''', (session_id, expense['name'], expense['amount'], idx))
        for item in payload['cancels']:
            con.execute('''INSERT INTO cancel_audit_items(
                session_id,channel,order_no,cancel_type,order_amount,partial_amount,delivery_tip,
                commission_rate,cancel_fee,commission_refund,tip_refund,expected_refund,
                actual_refund,difference,status,reason,note,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                session_id, item['channel'], item['order_no'], item['cancel_type'],
                item['order_amount'], item['partial_amount'], item['delivery_tip'],
                item['commission_rate'], item['cancel_fee'], item['commission_refund'],
                item['tip_refund'], item['expected_refund'], item['actual_refund'],
                item['difference'], item['status'], item['reason'], item.get('note', ''), created_at))
        payload['expenses'] = [dict(r) for r in con.execute(
            'SELECT * FROM reconcile_expenses WHERE session_id=? ORDER BY sort_order,id',
            (session_id,))]
        con.commit()
    meta['id'] = session_id
    meta['created_at'] = created_at
    meta['source'] = source
    payload['history'] = history()
    return _decorate(payload)


def _from_rows(session, channels, cancels, expenses=None):
    import json
    total_sales = session['total_sales']
    book_total = session.get('book_total') or 0
    book_gap = book_total - total_sales if book_total else 0
    tolerance = session.get('tolerance')
    if tolerance is None:
        tolerance = 100
    if not book_total:
        book_status = 'skip'
    elif abs(book_gap) <= tolerance:
        book_status = 'ok'
    else:
        book_status = 'red'
    payload = {
        'session': dict(session),
        'summary': {
            'mode': session.get('mode') or 'legacy',
            'total_sales': total_sales,
            'delivery_total': session['delivery_total'],
            'hall_sales': session['hall_sales'],
            'card_sales': session.get('card_sales') or 0,
            'cash_sales': session.get('cash_sales') or 0,
            'naver_amount': session.get('naver_amount') or 0,
            'naver_count': session.get('naver_count') or 0,
            'self_delivery_count': session.get('self_delivery_count') or 0,
            'expense_total': session.get('expense_total') or 0,
            'net_balance': session.get('net_balance') if session.get('net_balance') is not None else total_sales,
            'book_total': book_total,
            'book_gap': book_gap,
            'book_status': book_status,
            'pos_total': session['pos_total'],
            'pos_expected_delivery': session['pos_expected_delivery'],
            'pos_gap': session['pos_gap'],
            'pos_status': session['pos_status'],
            'pos_message': next((c['note'] for c in channels if c['channel'] == 'OKPOS'), ''),
            'expected_deposit_total': session['expected_deposit_total'],
            'actual_deposit_total': session['actual_deposit_total'],
            'deposit_gap': session['actual_deposit_total'] - session['expected_deposit_total'],
            'cancel_expected_total': session['cancel_expected_total'],
            'cancel_actual_total': session['cancel_actual_total'],
            'red_count': session['red_count'],
            'red_amount': session['red_amount'],
            'warn_count': session['warn_count'],
            'warn_amount': session['warn_amount'],
        },
        'channels': [dict(r) for r in channels],
        'expenses': [dict(r) for r in (expenses or [])],
        'cancels': [dict(r) for r in cancels],
        'findings': json.loads(session['findings_json'] or '[]'),
        'history': history(),
    }
    payload['session'].pop('findings_json', None)
    return _decorate(payload)


def load_latest():
    with connect() as con:
        session = con.execute('SELECT * FROM reconcile_sessions ORDER BY id DESC LIMIT 1').fetchone()
        if not session:
            return empty_payload()
        channels = con.execute('SELECT * FROM channel_settlements WHERE session_id=? ORDER BY id',
                               (session['id'],)).fetchall()
        cancels = con.execute('SELECT * FROM cancel_audit_items WHERE session_id=? ORDER BY id',
                              (session['id'],)).fetchall()
        expenses = con.execute('SELECT * FROM reconcile_expenses WHERE session_id=? ORDER BY sort_order,id',
                               (session['id'],)).fetchall()
    return _from_rows(dict(session), channels, cancels, expenses)


def load_session(session_id):
    with connect() as con:
        session = con.execute('SELECT * FROM reconcile_sessions WHERE id=?', (session_id,)).fetchone()
        if not session:
            raise ValueError('마감 기록을 찾을 수 없습니다.')
        channels = con.execute('SELECT * FROM channel_settlements WHERE session_id=? ORDER BY id',
                               (session_id,)).fetchall()
        cancels = con.execute('SELECT * FROM cancel_audit_items WHERE session_id=? ORDER BY id',
                              (session_id,)).fetchall()
        expenses = con.execute('SELECT * FROM reconcile_expenses WHERE session_id=? ORDER BY sort_order,id',
                               (session_id,)).fetchall()
    return _from_rows(dict(session), channels, cancels, expenses)


def empty_payload():
    return {
        'session': None,
        'summary': {
            'mode': 'legacy',
            'total_sales': 0, 'delivery_total': 0, 'hall_sales': 0, 'pos_total': 0,
            'card_sales': 0, 'cash_sales': 0, 'naver_amount': 0, 'naver_count': 0,
            'self_delivery_count': 0, 'expense_total': 0, 'net_balance': 0,
            'book_total': 0, 'book_gap': 0, 'book_status': 'skip',
            'pos_expected_delivery': 0, 'pos_gap': 0, 'pos_status': 'skip',
            'pos_message': '', 'expected_deposit_total': 0, 'actual_deposit_total': 0,
            'deposit_gap': 0, 'cancel_expected_total': 0, 'cancel_actual_total': 0,
            'red_count': 0, 'red_amount': 0, 'warn_count': 0, 'warn_amount': 0,
        },
        'channels': [], 'expenses': [], 'cancels': [], 'findings': [], 'history': history(),
    }


# ---------------------------------------------------------------------------
# CSV 가져오기 — 엑셀에서 내려받은 정산표를 그대로 붙여넣을 수 있게 한다.
# ---------------------------------------------------------------------------
CSV_ALIASES = {
    'type': 'type', '구분': 'type',
    'channel': 'channel', '채널': 'channel',
    'order_no': 'order_no', '주문번호': 'order_no',
    'cancel_type': 'cancel_type', '취소유형': 'cancel_type',
    'order_count': 'order_count', '주문건수': 'order_count',
    'gross_sales': 'gross_sales', '주문금액': 'gross_sales',
    'commission': 'commission', '중개수수료': 'commission',
    'delivery_fee': 'delivery_fee', '배달비': 'delivery_fee',
    'cancel_refund': 'cancel_refund', '취소환급': 'cancel_refund',
    'cancel_amount': 'cancel_amount', '취소금액': 'cancel_amount',
    'cancel_count': 'cancel_count', '취소건수': 'cancel_count',
    'han_greut_amount': 'han_greut_amount', '한그릇금액': 'han_greut_amount',
    'han_greut_count': 'han_greut_count', '한그릇건수': 'han_greut_count',
    'coupon_support': 'coupon_support', '쿠폰지원': 'coupon_support',
    'other_adjustment': 'other_adjustment', '기타조정': 'other_adjustment',
    'net_payout': 'net_payout', '정산입금': 'net_payout',
    'order_amount': 'order_amount', '취소주문금액': 'order_amount',
    'partial_amount': 'partial_amount', '부분취소금액': 'partial_amount',
    'delivery_tip': 'delivery_tip', '배달팁': 'delivery_tip',
    'commission_rate': 'commission_rate', '수수료율': 'commission_rate',
    'cancel_fee': 'cancel_fee', '취소수수료': 'cancel_fee',
    'actual_refund': 'actual_refund', '실제환급': 'actual_refund',
    'value': 'value', '값': 'value',
    'name': 'name', '항목': 'name', '지출항목': 'name',
    'amount': 'amount', '금액': 'amount', '지출금액': 'amount',
    'note': 'note', '메모': 'note',
}

META_KEYS = {'business_date', 'store_name', 'pos_total', 'hall_sales', 'memo', 'tolerance', 'pos_tolerance',
             'card_sales', 'cash_sales', 'naver_amount', 'naver_count',
             'self_delivery_count', 'book_total'}


def _csv_int(value):
    if value in (None, ''):
        return 0
    cleaned = str(value).replace(',', '').replace('원', '').strip()
    if cleaned == '':
        return 0
    return int(float(cleaned))


def _csv_rate(value):
    if value in (None, ''):
        return None
    return float(str(value).replace(',', '').replace('%', '').strip())


def parse_csv(text):
    """정산표 CSV를 (meta, channels, cancels, expenses)로 나눈다.

    type 열 값은 settlement(정산)·cancel(취소)·expense(지출)·meta(설정) 중 하나다.
    """
    import csv
    import io

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV 머리글을 읽을 수 없습니다.')
    meta, channels, cancels, expenses = {}, [], [], []
    for line_no, raw in enumerate(reader, start=2):
        row = {}
        for key, value in raw.items():
            mapped = CSV_ALIASES.get((key or '').strip().lower())
            if mapped:
                row[mapped] = (value or '').strip()
        if not any(row.values()):
            continue
        kind = (row.get('type') or '').strip().lower()
        if kind in ('meta', 'session', '설정'):
            key = (row.get('channel') or '').strip()
            if key not in META_KEYS:
                raise ValueError(f'{line_no}행: meta 설정 이름을 알 수 없습니다: {key or "(없음)"}')
            meta[key] = (row.get('value') or row.get('note') or '').strip()
        elif kind in ('settlement', '정산'):
            channel = (row.get('channel') or '').strip()
            if not channel:
                raise ValueError(f'{line_no}행: 정산 행에 채널이 없습니다.')
            channels.append({
                'channel': channel,
                'order_count': _csv_int(row.get('order_count')),
                'gross_sales': _csv_int(row.get('gross_sales')),
                'commission': _csv_int(row.get('commission')),
                'delivery_fee': _csv_int(row.get('delivery_fee')),
                'cancel_refund': _csv_int(row.get('cancel_refund')),
                'cancel_amount': _csv_int(row.get('cancel_amount')),
                'cancel_count': _csv_int(row.get('cancel_count')),
                'han_greut_amount': _csv_int(row.get('han_greut_amount')),
                'han_greut_count': _csv_int(row.get('han_greut_count')),
                'coupon_support': _csv_int(row.get('coupon_support')),
                'other_adjustment': _csv_int(row.get('other_adjustment')),
                'net_payout': _csv_int(row.get('net_payout')) if row.get('net_payout') else None,
                'note': (row.get('note') or '')[:300],
            })
        elif kind in ('cancel', '취소'):
            channel = (row.get('channel') or '').strip()
            if not channel:
                raise ValueError(f'{line_no}행: 취소 행에 채널이 없습니다.')
            cancel_type = (row.get('cancel_type') or 'full').strip().lower()
            if cancel_type in ('전액', '전액취소', 'full', 'f'):
                cancel_type = 'full'
            elif cancel_type in ('부분', '부분취소', 'partial', 'p'):
                cancel_type = 'partial'
            else:
                raise ValueError(f'{line_no}행: 취소 유형은 전액/부분이어야 합니다.')
            cancels.append({
                'channel': channel,
                'order_no': (row.get('order_no') or '')[:60],
                'cancel_type': cancel_type,
                'order_amount': _csv_int(row.get('order_amount')),
                'partial_amount': _csv_int(row.get('partial_amount')),
                'delivery_tip': _csv_int(row.get('delivery_tip')),
                'commission_rate': _csv_rate(row.get('commission_rate')),
                'cancel_fee': _csv_int(row.get('cancel_fee')),
                'actual_refund': _csv_int(row.get('actual_refund')),
                'note': (row.get('note') or '')[:300],
            })
        elif kind in ('expense', '지출'):
            name = (row.get('name') or row.get('channel') or '').strip()
            amount = _csv_int(row.get('amount') if row.get('amount') else row.get('value'))
            if not name:
                raise ValueError(f'{line_no}행: 지출 행에 항목 이름이 없습니다.')
            expenses.append({'name': name[:80], 'amount': amount})
        else:
            raise ValueError(f'{line_no}행: type은 settlement·cancel·expense·meta 중 하나여야 합니다: {kind or "(없음)"}')
    return meta, channels, cancels, expenses
