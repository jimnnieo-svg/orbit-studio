import csv
import io
import json


def sample(client, day='2026-12-02'):
    resp = client.post('/api/reconcile/sample', json={'business_date': day})
    assert resp.status_code == 200, resp.text
    return resp.json()


def base_check(**overrides):
    body = {
        'business_date': '2026-12-02',
        'store_name': '치킨집 매장',
        'pos_total': 0,
        'hall_sales': 0,
        'channels': [],
        'cancels': [],
    }
    body.update(overrides)
    return body


def test_sample_matches_real_closing_book(client):
    """12/2 실제 공책: 홀·포장·네이버 249,000 + 배달 673,900 = 922,900, 지출 510,800 → 잔액 412,100."""
    data = sample(client)
    summary = data['summary']
    assert data['session']['source'] == 'sample'
    assert data['session']['mode'] == 'breakdown'
    assert len(data['channels']) == 5
    assert [c['channel'] for c in data['channels']] == ['OKPOS', '배민', '쿠팡이츠', '요기요', '땡겨요']
    assert summary['card_sales'] == 154_000
    assert summary['cash_sales'] == 80_000
    assert summary['naver_amount'] == 15_000 and summary['naver_count'] == 1
    assert summary['hall_sales'] == 249_000
    assert summary['delivery_total'] == 673_900
    assert summary['total_sales'] == 922_900
    assert summary['expense_total'] == 510_800
    assert summary['net_balance'] == 412_100
    assert summary['self_delivery_count'] == 3
    assert summary['book_total'] == 922_900
    assert summary['book_status'] == 'ok' and summary['book_gap'] == 0
    assert summary['pos_status'] == 'ok' and summary['pos_gap'] == 0
    assert summary['red_count'] == 0 and summary['warn_count'] == 0
    assert data['findings'] == []
    assert [(e['name'], e['amount']) for e in data['expenses']] == [
        ('닭 발주', 294_800), ('식용유', 204_000), ('기름값', 12_000)]
    baemin = next(c for c in data['channels'] if c['channel'] == '배민')
    assert baemin['gross_sales'] == 634_400 and baemin['order_count'] == 40
    assert baemin['han_greut_amount'] == 51_600 and baemin['han_greut_count'] == 4
    assert baemin['cancel_amount'] == 0 and baemin['cancel_count'] == 0
    ddang = next(c for c in data['channels'] if c['channel'] == '땡겨요')
    assert ddang['gross_sales'] == 39_500 and ddang['order_count'] == 2
    assert all(c['provided'] for c in data['channels'])   # 쿠팡·요기요 0건도 확인 입력


def test_sample_demo_cancel_flags_refund(client):
    resp = client.post('/api/reconcile/sample', json={'business_date': '2026-12-02', 'demo_cancel': True})
    assert resp.status_code == 200
    data = resp.json()
    assert data['summary']['red_count'] == 1
    assert data['summary']['red_amount'] == 4_200
    red = [f for f in data['findings'] if f['severity'] == 'red']
    assert red[0]['type'] == 'cancel_refund' and red[0]['order_no'] == 'B-1042'
    assert '배달팁 4,000원' in red[0]['detail']
    assert data['summary']['total_sales'] == 922_900


def test_latest_returns_most_recent_saved_session(client):
    assert client.get('/api/reconcile/latest').json()['session'] is None
    saved = client.post('/api/reconcile/sample',
                        json={'business_date': '2026-12-02', 'demo_cancel': True}).json()
    latest = client.get('/api/reconcile/latest').json()
    assert latest['session']['id'] == saved['session']['id']
    assert latest['summary'] == saved['summary']
    assert latest['expenses'] == saved['expenses']
    assert latest['cancels'][0]['status'] == 'red'
    assert latest['cancels'][0]['reason'] == '배달팁 4,000원 + 중개수수료 200원 환급 누락 의심'
    assert any(h['id'] == saved['session']['id'] for h in latest['history'])


def test_expenses_and_net_balance_are_saved(client):
    body = base_check(
        card_sales=100_000, cash_sales=20_000, naver_amount=5_000, naver_count=1,
        self_delivery_count=2, book_total=175_000,
        expenses=[{'name': '닭 발주', 'amount': 60_000}, {'name': '기름값', 'amount': 10_000}],
        channels=[{'channel': '배민', 'gross_sales': 50_000, 'order_count': 3}],
    )
    data = client.post('/api/reconcile/check', json=body).json()
    summary = data['summary']
    assert summary['hall_sales'] == 125_000          # 100,000 + 20,000 + 5,000
    assert summary['total_sales'] == 175_000         # + 배달 50,000
    assert summary['expense_total'] == 70_000
    assert summary['net_balance'] == 105_000
    assert summary['book_status'] == 'ok'
    assert summary['self_delivery_count'] == 2
    loaded = client.get(f"/api/reconcile/sessions/{data['session']['id']}").json()
    assert [(e['name'], e['amount']) for e in loaded['expenses']] == [
        ('닭 발주', 60_000), ('기름값', 10_000)]
    assert loaded['summary']['net_balance'] == 105_000


def test_book_total_mismatch_flags_red(client):
    body = base_check(card_sales=100_000, book_total=101_000)
    data = client.post('/api/reconcile/check', json=body).json()
    summary = data['summary']
    assert summary['book_gap'] == 1_000
    assert summary['book_status'] == 'red'
    assert summary['red_count'] == 1 and summary['red_amount'] == 1_000
    finding = [f for f in data['findings'] if f['type'] == 'book_gap']
    assert len(finding) == 1 and finding[0]['severity'] == 'red'
    assert '공책' in finding[0]['title']


def test_pos_breakdown_check(client):
    same = base_check(pos_total=154_000, card_sales=154_000, cash_sales=80_000,
                      naver_amount=15_000)
    assert client.post('/api/reconcile/check', json=same).json()['summary']['pos_status'] == 'ok'
    with_cash = base_check(pos_total=234_000, card_sales=154_000, cash_sales=80_000,
                           naver_amount=15_000)
    data = client.post('/api/reconcile/check', json=with_cash).json()
    assert data['summary']['pos_status'] == 'ok'
    assert '현금' in data['summary']['pos_message']
    short = base_check(pos_total=120_000, card_sales=154_000)
    data = client.post('/api/reconcile/check', json=short).json()
    assert data['summary']['pos_status'] == 'warn' and data['summary']['pos_gap'] == -34_000
    assert any(f['type'] == 'pos_gap' for f in data['findings'])


def test_example_endpoint_does_not_save(client):
    example = client.get('/api/reconcile/example').json()
    assert example['business_date'] == '2026-12-02'
    assert example['card_sales'] == 154_000 and example['expenses'][0]['name'] == '닭 발주'
    assert example['channels'][0]['han_greut_amount'] == 51_600
    assert client.get('/api/reconcile/latest').json()['session'] is None


def test_full_cancel_refund_calculation(client):
    body = base_check(
        pos_total=50_000, hall_sales=10_000,
        channels=[{'channel': '배민', 'order_count': 2, 'gross_sales': 40_000,
                   'commission': 3_120, 'delivery_fee': 6_800, 'cancel_refund': 0}],
        cancels=[{'channel': '배민', 'order_no': 'B-1', 'cancel_type': 'full',
                  'order_amount': 20_000, 'delivery_tip': 3_000, 'commission_rate': 7.8,
                  'actual_refund': 0}],
    )
    data = client.post('/api/reconcile/check', json=body).json()
    item = data['cancels'][0]
    assert item['food_amount'] == 17_000
    assert item['commission_refund'] == 1_326       # 17,000 × 7.8%
    assert item['tip_refund'] == 3_000
    assert item['expected_refund'] == 4_326
    assert item['actual_refund'] == 0
    assert item['difference'] == 4_326
    assert item['status'] == 'red'
    assert data['summary']['red_amount'] == 4_326
    # 취소환급 칸을 비우면 검산한 실제 환급액으로 채워 정산서 산수를 맞춘다.
    baemin = next(c for c in data['channels'] if c['channel'] == '배민')
    assert baemin['cancel_refund'] == 0
    assert baemin['status'] == 'red'


def test_partial_cancel_has_no_tip_refund(client):
    body = base_check(
        channels=[{'channel': '요기요', 'gross_sales': 52_000, 'commission': 5_044}],
        cancels=[{'channel': '요기요', 'order_no': 'Y-1', 'cancel_type': 'partial',
                  'order_amount': 24_000, 'delivery_tip': 3_000, 'commission_rate': 9.7,
                  'partial_amount': 10_500, 'actual_refund': 1_019}],
    )
    data = client.post('/api/reconcile/check', json=body).json()
    item = data['cancels'][0]
    assert item['tip_refund'] == 0
    assert item['commission_refund'] == 1_019      # 10,500 × 9.7% = 1,018.5 → 반올림
    assert item['expected_refund'] == 1_019
    assert item['difference'] == 0 and item['status'] == 'ok'
    assert data['summary']['red_count'] == 0


def test_channel_payout_shortfall_is_red(client):
    body = base_check(channels=[{
        'channel': '쿠팡이츠', 'order_count': 5, 'gross_sales': 90_000,
        'commission': 7_020, 'delivery_fee': 17_000, 'net_payout': 60_000,
    }])
    data = client.post('/api/reconcile/check', json=body).json()
    row = next(c for c in data['channels'] if c['channel'] == '쿠팡이츠')
    assert row['statement_gap'] == 60_000 - (90_000 - 7_020 - 17_000)
    assert row['status'] == 'red'
    finding = [f for f in data['findings'] if f['type'] == 'payout_gap']
    assert len(finding) == 1 and finding[0]['amount'] == 5_980
    assert data['summary']['red_amount'] == 5_980


def test_pos_check_and_total_sales(client):
    body = base_check(
        pos_total=412_000, hall_sales=58_000,
        channels=[{'channel': '배민', 'gross_sales': 168_000, 'commission': 13_104},
                  {'channel': '쿠팡이츠', 'gross_sales': 96_000, 'commission': 7_488},
                  {'channel': '요기요', 'gross_sales': 52_000, 'commission': 5_044},
                  {'channel': '땡겨요', 'gross_sales': 24_000, 'commission': 480}],
    )
    data = client.post('/api/reconcile/check', json=body).json()
    assert data['summary']['delivery_total'] == 340_000
    assert data['summary']['total_sales'] == 398_000
    assert data['summary']['pos_expected_delivery'] == 354_000
    assert data['summary']['pos_gap'] == 14_000
    assert data['summary']['pos_status'] == 'warn'
    assert any(f['type'] == 'pos_gap' for f in data['findings'])


def make_csv():
    header = ['type', 'channel', 'name', 'amount', 'order_no', 'cancel_type', 'order_count',
              'gross_sales', 'commission', 'delivery_fee', 'cancel_refund', 'net_payout',
              'order_amount', 'delivery_tip', 'commission_rate', 'partial_amount',
              'actual_refund', 'value']
    rows = [
        ['meta', 'business_date', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '2026-12-02'],
        ['meta', 'pos_total', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '100000'],
        ['meta', 'hall_sales', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '', '10000'],
        ['settlement', '배민', '', '', '', '', '3', '60000', '4680', '0', '0', '55320', '', '', '', '', '', ''],
        ['cancel', '배민', '', '', 'X1', 'full', '', '', '', '', '', '', '20000', '3000', '7.8', '', '0', ''],
        ['expense', '', '닭 발주', '30000', '', '', '', '', '', '', '', '', '', '', '', '', '', ''],
    ]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue()


def test_csv_import(client):
    text = make_csv()
    resp = client.post('/api/reconcile/import',
                       files={'file': ('close.csv', text.encode('utf-8-sig'), 'text/csv')})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data['session']['source'] == 'import'
    assert data['session']['business_date'] == '2026-12-02'
    assert data['summary']['pos_total'] == 100_000
    assert data['summary']['hall_sales'] == 10_000
    baemin = next(c for c in data['channels'] if c['channel'] == '배민')
    assert baemin['gross_sales'] == 60_000 and baemin['net_payout'] == 55_320
    assert data['cancels'][0]['order_no'] == 'X1'
    assert data['cancels'][0]['expected_refund'] == 1_326 + 3_000
    assert [(e['name'], e['amount']) for e in data['expenses']] == [('닭 발주', 30_000)]
    assert data['summary']['expense_total'] == 30_000
    assert data['summary']['net_balance'] == 70_000 - 30_000


def test_json_import(client):
    payload = {
        'business_date': '2026-12-01', 'pos_total': 70_000, 'hall_sales': 10_000,
        'channels': [{'channel': '땡겨요', 'order_count': 2, 'gross_sales': 24_000,
                      'commission': 480, 'net_payout': 23_520}],
        'cancels': [],
    }
    resp = client.post('/api/reconcile/import',
                       files={'file': ('close.json', json.dumps(payload).encode(), 'application/json')})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data['session']['business_date'] == '2026-12-01'
    assert data['summary']['total_sales'] == 34_000
    assert data['summary']['red_count'] == 0


def test_validation_errors(client):
    okpos = client.post('/api/reconcile/check', json=base_check(
        channels=[{'channel': 'OKPOS', 'gross_sales': 100}]))
    assert okpos.status_code == 400
    dup = client.post('/api/reconcile/check', json=base_check(
        channels=[{'channel': '배민', 'gross_sales': 1}, {'channel': '배민', 'gross_sales': 2}]))
    assert dup.status_code == 400
    bad_cancel = client.post('/api/reconcile/check', json=base_check(
        cancels=[{'channel': 'OKPOS', 'order_amount': 10_000, 'actual_refund': 0}]))
    assert bad_cancel.status_code == 400
    no_partial = client.post('/api/reconcile/check', json=base_check(
        cancels=[{'channel': '배민', 'cancel_type': 'partial', 'order_amount': 10_000}]))
    assert no_partial.status_code == 400
    bad_csv = client.post('/api/reconcile/import',
                          files={'file': ('x.csv', b'type\nnope\n', 'text/csv')})
    assert bad_csv.status_code == 400


def test_tolerance_ignores_small_rounding(client):
    body = base_check(
        tolerance=100,
        cancels=[{'channel': '배민', 'order_no': 'B-2', 'order_amount': 20_000,
                  'delivery_tip': 2_000, 'commission_rate': 7.8, 'actual_refund': 3_404 - 50}],
    )
    data = client.post('/api/reconcile/check', json=body).json()
    item = data['cancels'][0]
    assert item['difference'] == 50 and item['status'] == 'ok'
    assert data['summary']['red_count'] == 0


def test_history_and_session_detail(client):
    first = sample(client, '2026-12-01')
    second = sample(client, '2026-12-02')
    sessions = client.get('/api/reconcile/sessions').json()
    assert [s['id'] for s in sessions][:2] == [second['session']['id'], first['session']['id']]
    detail = client.get(f"/api/reconcile/sessions/{first['session']['id']}")
    assert detail.status_code == 200
    assert detail.json()['session']['business_date'] == '2026-12-01'
    assert client.get('/api/reconcile/sessions/9999').status_code == 404


def test_cancel_commission_rounding(client):
    body = base_check(cancels=[{
        'channel': '배민', 'order_amount': 12_345, 'delivery_tip': 0,
        'commission_rate': 9.7, 'actual_refund': 1_197,
    }])
    data = client.post('/api/reconcile/check', json=body).json()
    assert data['cancels'][0]['commission_refund'] == 1_197   # 1,197.465 → 원 단위 반올림
    assert data['cancels'][0]['status'] == 'ok'


def test_store_features_still_work(client):
    p = client.post('/api/products', json={'name': '치킨 키링', 'sale_price': 3000, 'stock': 2})
    assert p.status_code == 200
    sale = client.post('/api/sales', json={'product_id': p.json()['id'], 'qty': 1})
    assert sale.status_code == 200
    sample(client)
    assert client.get('/api/dashboard').json()['sales']['transactions'] == 1
    assert client.get('/api/products').json()[0]['stock'] == 1


def test_documented_sample_csv_reproduces_sample(client):
    """docs/sample_reconcile.csv도 12/2 실제 마감 구조를 그대로 재현해야 한다."""
    from pathlib import Path
    csv_path = Path(__file__).resolve().parents[1] / 'docs' / 'sample_reconcile.csv'
    raw = csv_path.read_bytes()
    resp = client.post('/api/reconcile/import',
                       files={'file': ('sample_reconcile.csv', raw, 'text/csv')})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    summary = data['summary']
    assert summary['mode'] == 'breakdown'
    assert summary['hall_sales'] == 249_000
    assert summary['delivery_total'] == 673_900
    assert summary['total_sales'] == 922_900
    assert summary['expense_total'] == 510_800
    assert summary['net_balance'] == 412_100
    assert summary['self_delivery_count'] == 3
    assert summary['book_status'] == 'ok'
    assert summary['red_count'] == 0
    assert [e['name'] for e in data['expenses']] == ['닭 발주', '식용유', '기름값']
    baemin = next(c for c in data['channels'] if c['channel'] == '배민')
    assert baemin['han_greut_amount'] == 51_600 and baemin['han_greut_count'] == 4
