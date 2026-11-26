"""Additive AX schema; original product/photo/sale tables remain authoritative."""
from .db import connect

def init_ax_db():
    with connect() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS ax_mappings (id TEXT PRIMARY KEY, mapping TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ax_batches (id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL, approved_at TEXT, actor TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ax_files (id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES ax_batches(id), channel TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', UNIQUE(channel,sha256));
        CREATE TABLE IF NOT EXISTS ax_rows (id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES ax_batches(id), file_id TEXT NOT NULL REFERENCES ax_files(id), row_number INTEGER NOT NULL, data TEXT NOT NULL, outcome TEXT NOT NULL, error TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS ax_orders (id TEXT PRIMARY KEY, channel TEXT NOT NULL, order_id TEXT NOT NULL, line_id TEXT NOT NULL, product_id INTEGER NOT NULL REFERENCES products(id), data TEXT NOT NULL, status TEXT NOT NULL, sale_id INTEGER REFERENCES sales(id), expected_settlement INTEGER NOT NULL, actual_settlement INTEGER, version INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL, UNIQUE(channel,order_id,line_id));
        CREATE TABLE IF NOT EXISTS ax_events (id TEXT PRIMARY KEY, order_id TEXT REFERENCES ax_orders(id), batch_id TEXT, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ax_sessions (id TEXT PRIMARY KEY, username TEXT NOT NULL, role TEXT NOT NULL, credential_version TEXT NOT NULL, expires_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ax_guard (id TEXT PRIMARY KEY, failures INTEGER NOT NULL DEFAULT 0, locked_until TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS ax_mutex (id INTEGER PRIMARY KEY);
        ''')
        con.execute('INSERT OR IGNORE INTO ax_mutex(id) VALUES(1)')

def transaction(con):
    con.execute('BEGIN IMMEDIATE')
    # The no-op write serializes AX approvals/transitions on both SQLite and PostgreSQL.
    con.execute('UPDATE ax_mutex SET id=id WHERE id=1')
