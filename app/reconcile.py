"""일일 마감 검산 — 배달 4사 + OKPOS 포스 대조와 취소 환급 검산.

치킨집 점주님(치킨집) 매장 기준:
  · 포스는 OKPOS, 배달앱은 배민·쿠팡이츠·요기요·땡겨요 4사를 쓴다.
  · 매일 마감 때 채널별 정산서 숫자를 입력하면, 정산 입금액이 맞는지,
    OKPOS 마감과 배달앱 합계가 맞는지, 취소 건의 수수료·배달팁 환급이
    제대로 돌아왔는지 계산해 빨간불로 표시한다.

계산 규칙(화면에도 같은 문장으로 안내한다):
  · 채널 정산 예상액 = 주문금액 − 중개수수료 − 배달비 + 취소환급 + 기타조정
  · 취소 1건 예상 환급액 = 중개수수료 환급 + 배달팁 환급 − 취소수수료
    - 전액 취소: 음식 금액 전체에 대한 수수료 + 배달팁을 돌려받는다.
    - 부분 취소: 취소된 음식 금액의 수수료만 돌려받고, 배달은 이미 이뤄졌으므로
      배달팁 환급은 없다.
  · OKPOS 마감 = 현장(홀·포장) 판매 + 배달앱 주문금액 합계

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
CHANNEL_ORDER = ['OKPOS'] + DELIVERY_CHANNELS

CHANNEL_DEFAULTS = {
    'OKPOS': {'label': 'OKPOS 포스', 'commission_rate': 0.0, 'note': '매장 포스 마감'},
    '배민': {'label': '배민', 'commission_rate': 7.8, 'note': '배민배달 1구간 · 부가세 별도'},
    '쿠팡이츠': {'label': '쿠팡이츠', 'commission_rate': 7.8, 'note': '쿠팡이츠 1구간 · 부가세 별도'},
    '요기요': {'label': '요기요', 'commission_rate': 9.7, 'note': '요기배달 베이직 · 부가세 별도'},
    '땡겨요': {'label': '땡겨요', 'commission_rate': 2.0, 'note': '공공배달앱 상한 · 지역별 상이'},
}

CANCEL_TYPE_LABELS = {'full': '전액 취소', 'partial': '부분 취소'}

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
    if items and cancel_refund == 0:
        # 정산서 취소·환급 칸을 비워 두면 검산한 실제 환급액으로 채운다.
        cancel_refund = sum(i['actual_refund'] for i in items)
    for name, value in [('주문금액', gross), ('중개수수료', commission), ('배달비', delivery_fee),
                        ('취소환급', cancel_refund)]:
        if value < 0:
            raise ValueError(f'{channel} {name}은 0원 이상이어야 합니다.')
    statement_total = gross - commission - delivery_fee + cancel_refund + coupon + other
    provided = raw.get('net_payout') not in (None, '')
    net = _int(raw.get('net_payout')) if provided else statement_total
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
        'provided': provided or gross > 0,
        'order_count': _int(raw.get('order_count')),
        'gross_sales': gross,
        'commission': commission,
        'delivery_fee': delivery_fee,
        'cancel_refund': cancel_refund,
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


def pos_check(pos_total, hall_sales, delivery_rows, pos_tolerance=10_000):
    """OKPOS 마감 = 현장 판매 + 배달앱 주문금액이어야 한다."""
    pos_total = _int(pos_total)
    hall_sales = _int(hall_sales)
    delivery_total = sum(r['gross_sales'] for r in delivery_rows)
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


def build(*, business_date, store_name='치킨집 매장', pos_total=0, hall_sales=0,
          channels=None, cancels=None, memo='', tolerance=100, pos_tolerance=10_000):
    """입력 전체를 검산해 저장 가능한 결과 payload를 만든다."""
    tolerance = max(0, int(tolerance))
    pos_tolerance = max(0, int(pos_tolerance))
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
    pos = pos_check(pos_total, hall_sales, rows, pos_tolerance)
    total_sales = delivery_total + _int(hall_sales)
    expected_deposit_total = sum(r['expected_payout'] for r in rows) + _int(hall_sales)
    actual_deposit_total = sum(r['net_payout'] for r in rows) + _int(hall_sales)

    findings = []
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
        findings.append({
            'type': 'pos_gap', 'severity': pos['pos_status'], 'channel': 'OKPOS',
            'order_no': '', 'amount': abs(pos['pos_gap']),
            'expected': pos['pos_expected_delivery'], 'actual': delivery_total,
            'title': f"OKPOS-배달앱 차액 {abs(pos['pos_gap']):,}원",
            'detail': pos['pos_message'],
        })

    red = [f for f in findings if f['severity'] == 'red']
    warn = [f for f in findings if f['severity'] == 'warn']
    okpos_row = {
        'channel': 'OKPOS', 'channel_label': channel_label('OKPOS'), 'provided': _int(pos_total) > 0,
        'order_count': 0, 'gross_sales': _int(pos_total), 'commission': 0, 'delivery_fee': 0,
        'cancel_refund': 0, 'coupon_support': 0, 'other_adjustment': 0,
        'net_payout': _int(pos_total), 'expected_cancel_refund': 0, 'expected_payout': _int(pos_total),
        'gap': 0, 'statement_gap': 0, 'status': pos['pos_status'] if pos['pos_status'] != 'skip' else 'ok',
        'note': pos['pos_message'], 'is_pos': True,
    }
    return {
        'session': {
            'business_date': business_date if isinstance(business_date, str) else str(business_date),
            'store_name': (store_name or '치킨집 매장').strip()[:80],
            'source': 'manual', 'memo': (memo or '')[:1000],
            'tolerance': tolerance, 'pos_tolerance': pos_tolerance,
        },
        'summary': {
            'total_sales': total_sales,
            'delivery_total': delivery_total,
            'hall_sales': _int(hall_sales),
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
        'cancels': items,
        'findings': findings,
        'history': [],
    }


def sample_payload(business_date=None):
    """치킨집 실제 마감 시나리오 — 정상 3건 + 배민 환급 누락 1건 + OKPOS 차액."""
    day = business_date or kst_today().isoformat()
    sample = {
        'business_date': day,
        'store_name': '치킨집 매장',
        'pos_total': 412_000,
        'hall_sales': 58_000,
        'memo': '샘플 검산: 정상 3건 · 배민 취소 환급 4,200원 누락 · OKPOS-배달앱 차액 14,000원',
        'channels': [
            {'channel': '배민', 'order_count': 12, 'gross_sales': 168_000,
             'commission': 13_104, 'delivery_fee': 40_800, 'cancel_refund': 6_154},
            {'channel': '쿠팡이츠', 'order_count': 7, 'gross_sales': 96_000,
             'commission': 7_488, 'delivery_fee': 23_800, 'cancel_refund': 5_138},
            {'channel': '요기요', 'order_count': 4, 'gross_sales': 52_000,
             'commission': 5_044, 'delivery_fee': 11_600, 'cancel_refund': 1_019},
            {'channel': '땡겨요', 'order_count': 2, 'gross_sales': 24_000,
             'commission': 480, 'delivery_fee': 0, 'cancel_refund': 0},
        ],
        'cancels': [
            # 25,000 × 7.8% = 1,950 + 배달팁 4,000 = 5,950 환급 대상, 실제 1,750 → 4,200 누락
            {'channel': '배민', 'order_no': 'B-1042', 'cancel_type': 'full',
             'order_amount': 29_000, 'delivery_tip': 4_000, 'commission_rate': 7.8,
             'actual_refund': 1_750, 'note': '고객 변심 취소'},
            {'channel': '배민', 'order_no': 'B-1039', 'cancel_type': 'full',
             'order_amount': 21_000, 'delivery_tip': 3_000, 'commission_rate': 7.8,
             'actual_refund': 4_404, 'note': '품절 취소'},
            {'channel': '쿠팡이츠', 'order_no': 'C-8821', 'cancel_type': 'full',
             'order_amount': 24_500, 'delivery_tip': 3_500, 'commission_rate': 7.8,
             'actual_refund': 5_138, 'note': '조리 전 취소'},
            {'channel': '요기요', 'order_no': 'Y-5510', 'cancel_type': 'partial',
             'order_amount': 24_000, 'delivery_tip': 3_000, 'commission_rate': 9.7,
             'partial_amount': 10_500, 'actual_refund': 1_019, 'note': '1마리만 취소'},
        ],
    }
    payload = build(**sample)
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
            '''SELECT id,business_date,source,red_count,red_amount,warn_count,total_sales,created_at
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
            findings_json,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
            meta['business_date'], meta['store_name'], source, meta.get('memo', ''),
            summary['pos_total'], summary['hall_sales'], summary['delivery_total'],
            summary['total_sales'], summary['expected_deposit_total'], summary['actual_deposit_total'],
            summary['pos_expected_delivery'], summary['pos_gap'], summary['pos_status'],
            summary['cancel_expected_total'], summary['cancel_actual_total'],
            summary['red_count'], summary['red_amount'], summary['warn_count'], summary['warn_amount'],
            json.dumps(payload['findings'], ensure_ascii=False), created_at))
        session_id = cur.lastrowid
        for row in payload['channels']:
            con.execute('''INSERT INTO channel_settlements(
                session_id,channel,provided,order_count,gross_sales,commission,delivery_fee,
                cancel_refund,coupon_support,other_adjustment,net_payout,expected_cancel_refund,
                expected_payout,gap,statement_gap,status,note)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (
                session_id, row['channel'], int(bool(row.get('provided'))), row['order_count'],
                row['gross_sales'], row['commission'], row['delivery_fee'], row['cancel_refund'],
                row['coupon_support'], row['other_adjustment'], row['net_payout'],
                row['expected_cancel_refund'], row['expected_payout'], row['gap'],
                row['statement_gap'], row['status'], row.get('note', '')))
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
        con.commit()
    meta['id'] = session_id
    meta['created_at'] = created_at
    meta['source'] = source
    payload['history'] = history()
    return _decorate(payload)


def _from_rows(session, channels, cancels):
    import json
    payload = {
        'session': dict(session),
        'summary': {
            'total_sales': session['total_sales'],
            'delivery_total': session['delivery_total'],
            'hall_sales': session['hall_sales'],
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
    return _from_rows(dict(session), channels, cancels)


def load_session(session_id):
    with connect() as con:
        session = con.execute('SELECT * FROM reconcile_sessions WHERE id=?', (session_id,)).fetchone()
        if not session:
            raise ValueError('마감 기록을 찾을 수 없습니다.')
        channels = con.execute('SELECT * FROM channel_settlements WHERE session_id=? ORDER BY id',
                               (session_id,)).fetchall()
        cancels = con.execute('SELECT * FROM cancel_audit_items WHERE session_id=? ORDER BY id',
                              (session_id,)).fetchall()
    return _from_rows(dict(session), channels, cancels)


def empty_payload():
    return {
        'session': None,
        'summary': {
            'total_sales': 0, 'delivery_total': 0, 'hall_sales': 0, 'pos_total': 0,
            'pos_expected_delivery': 0, 'pos_gap': 0, 'pos_status': 'skip',
            'pos_message': '', 'expected_deposit_total': 0, 'actual_deposit_total': 0,
            'deposit_gap': 0, 'cancel_expected_total': 0, 'cancel_actual_total': 0,
            'red_count': 0, 'red_amount': 0, 'warn_count': 0, 'warn_amount': 0,
        },
        'channels': [], 'cancels': [], 'findings': [], 'history': history(),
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
    'note': 'note', '메모': 'note',
}

META_KEYS = {'business_date', 'store_name', 'pos_total', 'hall_sales', 'memo', 'tolerance', 'pos_tolerance'}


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
    """정산표 CSV를 (meta, channels, cancels)로 나눈다.

    type 열 값은 settlement(정산)·cancel(취소)·meta(설정) 중 하나다.
    """
    import csv
    import io

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError('CSV 머리글을 읽을 수 없습니다.')
    meta, channels, cancels = {}, [], []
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
        else:
            raise ValueError(f'{line_no}행: type은 settlement·cancel·meta 중 하나여야 합니다: {kind or "(없음)"}')
    return meta, channels, cancels
