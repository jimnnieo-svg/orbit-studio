"""SQLite storage; demo stays on this computer (no cloud accounts)."""
import os
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATE = {
    'name': '핑크 체크 · 리본',
    'preset': 'pink',
    'title': '귀여운 소품 모음',
    'subtitle': '번호로 선택할 수 있어요 ♡',
    'layout': 'auto',
    'decorations': True,
}


def data_root():
    return Path(os.getenv('ORBIT_DATA_DIR', str(ROOT / 'data'))).resolve()


def path_for(sub):
    directory = data_root() / sub
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def db_path():
    data_root().mkdir(parents=True, exist_ok=True)
    return data_root() / 'orbit.db'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@contextmanager
def connect():
    con = sqlite3.connect(db_path(), timeout=20, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=20000')
    try:
        yield con
    finally:
        con.close()


def rows(cur):
    return [dict(row) for row in cur.fetchall()]


def _ensure_columns(con, table, columns):
    existing = {row[1] for row in con.execute(f'PRAGMA table_info({table})')}
    for name, ddl in columns:
        if name not in existing:
            con.execute(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}')


def init_db():
    for sub in ['originals', 'cutouts', 'renders', 'exports']:
        path_for(sub)
    with connect() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS template (
          id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL,
          locked INTEGER NOT NULL DEFAULT 0, version INTEGER NOT NULL DEFAULT 1,
          updated_at TEXT NOT NULL, locked_at TEXT
        );
        CREATE TABLE IF NOT EXISTS products (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL, category TEXT DEFAULT '', sku TEXT DEFAULT '',
          sale_price INTEGER NOT NULL DEFAULT 0 CHECK(sale_price>=0),
          purchase_cost INTEGER NOT NULL DEFAULT 0 CHECK(purchase_cost>=0),
          inbound_shipping_unit INTEGER NOT NULL DEFAULT 0 CHECK(inbound_shipping_unit>=0),
          packaging_cost INTEGER NOT NULL DEFAULT 0 CHECK(packaging_cost>=0),
          fee_rate REAL NOT NULL DEFAULT 0 CHECK(fee_rate>=0 AND fee_rate<=100),
          shipping_cost_estimate INTEGER NOT NULL DEFAULT 0 CHECK(shipping_cost_estimate>=0),
          shipping_charged_estimate INTEGER NOT NULL DEFAULT 0 CHECK(shipping_charged_estimate>=0),
          stock INTEGER NOT NULL DEFAULT 0 CHECK(stock>=0),
          low_stock_threshold INTEGER NOT NULL DEFAULT 3 CHECK(low_stock_threshold>=0),
          notes TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS photos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL REFERENCES products(id),
          role TEXT NOT NULL DEFAULT 'item' CHECK(role IN ('item','comparison')),
          original_path TEXT NOT NULL, original_sha256 TEXT NOT NULL,
          cutout_path TEXT, method TEXT NOT NULL DEFAULT 'none',
          review_required INTEGER NOT NULL DEFAULT 0,
          sort_order INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_photos_product ON photos(product_id);
        CREATE TABLE IF NOT EXISTS sales (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL REFERENCES products(id),
          qty INTEGER NOT NULL CHECK(qty>0), channel TEXT NOT NULL,
          unit_price INTEGER NOT NULL, discount INTEGER NOT NULL DEFAULT 0,
          shipping_actual INTEGER NOT NULL DEFAULT 0,
          shipping_charged INTEGER NOT NULL DEFAULT 0,
          fee_rate REAL NOT NULL,
          purchase_unit INTEGER NOT NULL, inbound_unit INTEGER NOT NULL,
          packaging_unit INTEGER NOT NULL,
          revenue INTEGER NOT NULL, cost INTEGER NOT NULL, profit INTEGER NOT NULL,
          margin_pct REAL NOT NULL, status TEXT NOT NULL DEFAULT 'complete',
          sold_at TEXT NOT NULL, cancelled_at TEXT
        );
        CREATE TABLE IF NOT EXISTS stock_movements (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL REFERENCES products(id),
          qty_change INTEGER NOT NULL, reason TEXT NOT NULL,
          sale_id INTEGER REFERENCES sales(id), created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS design_messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          role TEXT NOT NULL CHECK(role IN ('user','assistant')),
          text TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS drafts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL REFERENCES products(id),
          channel TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
          ai_generated INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS posters (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product_id INTEGER NOT NULL REFERENCES products(id), path TEXT NOT NULL,
          template_version INTEGER NOT NULL, source_manifest TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        -- 일일 마감 검산: 배달 4사 + OKPOS 포스 대조와 취소 환급 검산
        CREATE TABLE IF NOT EXISTS reconcile_sessions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          business_date TEXT NOT NULL, store_name TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL DEFAULT 'manual', memo TEXT NOT NULL DEFAULT '',
          pos_total INTEGER NOT NULL DEFAULT 0, hall_sales INTEGER NOT NULL DEFAULT 0,
          delivery_total INTEGER NOT NULL DEFAULT 0, total_sales INTEGER NOT NULL DEFAULT 0,
          expected_deposit_total INTEGER NOT NULL DEFAULT 0,
          actual_deposit_total INTEGER NOT NULL DEFAULT 0,
          pos_expected_delivery INTEGER NOT NULL DEFAULT 0, pos_gap INTEGER NOT NULL DEFAULT 0,
          pos_status TEXT NOT NULL DEFAULT 'ok',
          cancel_expected_total INTEGER NOT NULL DEFAULT 0,
          cancel_actual_total INTEGER NOT NULL DEFAULT 0,
          red_count INTEGER NOT NULL DEFAULT 0, red_amount INTEGER NOT NULL DEFAULT 0,
          warn_count INTEGER NOT NULL DEFAULT 0, warn_amount INTEGER NOT NULL DEFAULT 0,
          findings_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_reconcile_sessions_created ON reconcile_sessions(id DESC);
        CREATE TABLE IF NOT EXISTS channel_settlements (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id INTEGER NOT NULL REFERENCES reconcile_sessions(id) ON DELETE CASCADE,
          channel TEXT NOT NULL, provided INTEGER NOT NULL DEFAULT 0,
          order_count INTEGER NOT NULL DEFAULT 0,
          gross_sales INTEGER NOT NULL DEFAULT 0 CHECK(gross_sales>=0),
          commission INTEGER NOT NULL DEFAULT 0 CHECK(commission>=0),
          delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK(delivery_fee>=0),
          cancel_refund INTEGER NOT NULL DEFAULT 0 CHECK(cancel_refund>=0),
          coupon_support INTEGER NOT NULL DEFAULT 0,
          other_adjustment INTEGER NOT NULL DEFAULT 0,
          net_payout INTEGER NOT NULL DEFAULT 0,
          expected_cancel_refund INTEGER NOT NULL DEFAULT 0,
          expected_payout INTEGER NOT NULL DEFAULT 0,
          gap INTEGER NOT NULL DEFAULT 0, statement_gap INTEGER NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'ok', note TEXT NOT NULL DEFAULT '',
          UNIQUE(session_id, channel)
        );
        CREATE INDEX IF NOT EXISTS idx_channel_settlements_session ON channel_settlements(session_id);
        CREATE TABLE IF NOT EXISTS cancel_audit_items (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id INTEGER NOT NULL REFERENCES reconcile_sessions(id) ON DELETE CASCADE,
          channel TEXT NOT NULL, order_no TEXT NOT NULL DEFAULT '',
          cancel_type TEXT NOT NULL CHECK(cancel_type IN ('full','partial')),
          order_amount INTEGER NOT NULL DEFAULT 0 CHECK(order_amount>=0),
          partial_amount INTEGER NOT NULL DEFAULT 0 CHECK(partial_amount>=0),
          delivery_tip INTEGER NOT NULL DEFAULT 0 CHECK(delivery_tip>=0),
          commission_rate REAL NOT NULL DEFAULT 0,
          cancel_fee INTEGER NOT NULL DEFAULT 0 CHECK(cancel_fee>=0),
          commission_refund INTEGER NOT NULL DEFAULT 0,
          tip_refund INTEGER NOT NULL DEFAULT 0,
          expected_refund INTEGER NOT NULL DEFAULT 0,
          actual_refund INTEGER NOT NULL DEFAULT 0 CHECK(actual_refund>=0),
          difference INTEGER NOT NULL DEFAULT 0,
          status TEXT NOT NULL DEFAULT 'ok', reason TEXT NOT NULL DEFAULT '',
          note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_cancel_audit_session ON cancel_audit_items(session_id);
        -- 공책처럼 적는 당일 발주·운영 지출(닭 발주·식용유·기름값 등)
        CREATE TABLE IF NOT EXISTS reconcile_expenses (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          session_id INTEGER NOT NULL REFERENCES reconcile_sessions(id) ON DELETE CASCADE,
          name TEXT NOT NULL DEFAULT '',
          amount INTEGER NOT NULL DEFAULT 0 CHECK(amount>=0),
          sort_order INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_reconcile_expenses_session ON reconcile_expenses(session_id);
        ''')
        # 이미 만들어진 DB에도 새 마감 구조(홀 카드/현금/네이버·지출·공책 총매출) 열을 더한다.
        _ensure_columns(con, 'reconcile_sessions', [
            ('card_sales', 'INTEGER NOT NULL DEFAULT 0'),
            ('cash_sales', 'INTEGER NOT NULL DEFAULT 0'),
            ('naver_amount', 'INTEGER NOT NULL DEFAULT 0'),
            ('naver_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('self_delivery_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('expense_total', 'INTEGER NOT NULL DEFAULT 0'),
            ('net_balance', 'INTEGER NOT NULL DEFAULT 0'),
            ('book_total', 'INTEGER NOT NULL DEFAULT 0'),
            ('mode', "TEXT NOT NULL DEFAULT 'legacy'"),
            ('tolerance', 'INTEGER NOT NULL DEFAULT 100'),
            ('pos_tolerance', 'INTEGER NOT NULL DEFAULT 10000'),
        ])
        _ensure_columns(con, 'channel_settlements', [
            ('settlement_known', 'INTEGER NOT NULL DEFAULT 0'),
            ('cancel_amount', 'INTEGER NOT NULL DEFAULT 0'),
            ('cancel_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('han_greut_amount', 'INTEGER NOT NULL DEFAULT 0'),
            ('han_greut_count', 'INTEGER NOT NULL DEFAULT 0'),
        ])
        con.execute('INSERT OR IGNORE INTO template(id, settings, locked, version, updated_at) VALUES(1, ?, 0, 1, ?)', (json.dumps(DEFAULT_TEMPLATE, ensure_ascii=False), now()))


def get_template():
    with connect() as con:
        row = dict(con.execute('SELECT * FROM template WHERE id=1').fetchone())
    row['settings'] = json.loads(row['settings'])
    row['locked'] = bool(row['locked'])
    row['background_url']='/media/'+row['settings']['background_path'] if row['settings'].get('background_path') else None
    return row
