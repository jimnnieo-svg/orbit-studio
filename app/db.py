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
    url = os.getenv('DATABASE_URL', '')
    if url:
        if not url.startswith(('postgres://', 'postgresql://')):
            raise ValueError('DATABASE_URL must be a PostgreSQL connection URL')
        from .postgres import PostgresConnection
        con = PostgresConnection(url)
    else:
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
        ''')
        # Additive, idempotent migration: never drop or rewrite existing product data.
        if os.getenv('DATABASE_URL'):
            columns = {r['column_name'] for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='products' AND table_schema=current_schema()")}
        else:
            columns = {r['name'] for r in con.execute('PRAGMA table_info(products)')}
        for name in ('options', 'condition', 'measurements', 'delivery_terms'):
            if name not in columns:
                con.execute(f"ALTER TABLE products ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS auth_sessions (
          id TEXT PRIMARY KEY, credential_version TEXT NOT NULL, expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS auth_guard (
          id INTEGER PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0, locked_until TEXT NOT NULL DEFAULT ''
        );
        """)
        con.execute("INSERT OR IGNORE INTO auth_guard(id,failures,locked_until) VALUES(1,0,'')")
        con.execute('INSERT OR IGNORE INTO template(id, settings, locked, version, updated_at) VALUES(1, ?, 0, 1, ?)', (json.dumps(DEFAULT_TEMPLATE, ensure_ascii=False), now()))


def get_template():
    with connect() as con:
        row = dict(con.execute('SELECT * FROM template WHERE id=1').fetchone())
    row['settings'] = json.loads(row['settings'])
    row['locked'] = bool(row['locked'])
    row['background_url']='/media/'+row['settings']['background_path'].replace('\\','/') if row['settings'].get('background_path') else None
    return row
