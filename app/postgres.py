"""Small DB-API adapter for the existing parameterized SQL repository.

Only internal SQL passes through here. Parameters are always bound by psycopg.
SQLite remains the default; integration tests run against PostgreSQL in CI.
"""
import re


class Row(dict):
    def __getitem__(self, key):
        return list(self.values())[key] if isinstance(key, int) else super().__getitem__(key)


class Cursor:
    def __init__(self, cursor, lastrowid=None):
        self.cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount

    def fetchone(self):
        result = self.cursor.fetchone()
        return Row(result) if result is not None else None

    def fetchall(self):
        return [Row(r) for r in self.cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class PostgresConnection:
    def __init__(self, url):
        import psycopg
        from psycopg.rows import dict_row
        self.raw = psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=10)
        self.in_transaction = False

    def execute(self, sql, params=()):
        statement = sql.strip()
        if statement.upper() == "BEGIN IMMEDIATE":
            statement = "BEGIN"
        if statement.upper().startswith("BEGIN"):
            self.in_transaction = True
        if self.in_transaction and statement.upper().startswith("SELECT") and re.search(
                r"FROM (products|sales|template|auth_guard) WHERE", statement, re.I) and "FOR UPDATE" not in statement.upper():
            statement += " FOR UPDATE"
        ignore = statement.upper().startswith("INSERT OR IGNORE")
        if ignore:
            statement = statement.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
        inserting = statement.upper().startswith("INSERT")
        if inserting and "RETURNING" not in statement.upper():
            statement += " RETURNING id"
        cursor = self.raw.execute(statement.replace("?", "%s"), params)
        lastrowid = None
        if inserting:
            row = cursor.fetchone()
            lastrowid = row["id"] if row else None
        return Cursor(cursor, lastrowid)

    def executescript(self, sql):
        sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        sql = re.sub(r"\bINTEGER\b", "BIGINT", sql)
        sql = re.sub(r"\bREAL\b", "DOUBLE PRECISION", sql)
        for statement in sql.split(";"):
            if statement.strip():
                self.raw.execute(statement)

    def commit(self):
        self.raw.commit()
        self.in_transaction = False

    def rollback(self):
        self.raw.rollback()
        self.in_transaction = False

    def close(self):
        self.raw.close()
