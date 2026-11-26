"""Real PostgreSQL tests; opt in with TEST_DATABASE_URL pointing to a disposable DB."""
import os
import uuid
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode

import pytest
from fastapi.testclient import TestClient

from app.db import init_db,db_path
from app.main import app
from app.operations import export_sqlite,restore
from test_app import product,transparent_png
from test_stabilization import photo,test_full_workflow_restart_and_cost_snapshot as run_workflow,test_concurrent_sales_never_oversell as run_concurrency,test_concurrent_cancel_restores_only_once as run_cancel


@pytest.fixture
def pg_target(client,monkeypatch):
    url=os.getenv("TEST_DATABASE_URL")
    if not url: pytest.skip("TEST_DATABASE_URL is not configured")
    import psycopg
    schema="orbit_test_"+uuid.uuid4().hex
    with psycopg.connect(url,autocommit=True) as con:
        con.execute(f'CREATE SCHEMA {schema}')
    parsed=urlsplit(url)
    params=parse_qsl(parsed.query)+[("options","-csearch_path="+schema)]
    target=urlunsplit((parsed.scheme,parsed.netloc,parsed.path,urlencode(params),""))
    try:
        yield target
    finally:
        with psycopg.connect(url,autocommit=True) as con:
            con.execute(f'DROP SCHEMA {schema} CASCADE')  # Only this UUID test schema.


def test_postgres_full_workflow(pg_target,monkeypatch):
    monkeypatch.setenv("DATABASE_URL",pg_target)
    with TestClient(app) as client:
        run_workflow(client)
        run_concurrency(client)
        run_cancel(client)


def test_sqlite_to_postgres_preserves_records_and_next_id(client,pg_target,tmp_path,monkeypatch):
    p=product(client);pic=photo(client,p["id"])
    sale=client.post("/api/sales",json={"product_id":p["id"],"qty":2}).json()
    bundle=tmp_path/"migration.zip";export_sqlite(db_path(),bundle)
    monkeypatch.setenv("DATABASE_URL",pg_target)
    monkeypatch.setenv("ORBIT_DATA_DIR",str(tmp_path/"postgres-cache"))
    assert restore(bundle,apply=True)["restored"]
    with TestClient(app) as pg:
        assert pg.get(f"/api/products/{p['id']}").json()["stock"]==3
        assert pg.get("/api/sales").json()[0]["profit"]==sale["profit"]
        assert pg.get(pic["original_url"]).content==transparent_png()
        assert product(pg)["id"]>p["id"]
        assert pg.post(f"/api/sales/{sale['id']}/cancel").status_code==200
        assert pg.get(f"/api/products/{p['id']}").json()["stock"]==5


def test_postgres_auth_sessions_and_rate_limit(client,pg_target,monkeypatch):
    from argon2 import PasswordHasher
    monkeypatch.setenv('DATABASE_URL',pg_target)
    monkeypatch.setenv('ORBIT_ADMIN_USER','관리자')
    monkeypatch.setenv('ORBIT_ADMIN_PASSWORD_HASH',PasswordHasher().hash('postgres-test-password'))
    monkeypatch.setenv('ORBIT_PUBLIC_URL','http://testserver')
    with TestClient(app) as pg:
        assert pg.get('/api/products').status_code==401
        assert pg.post('/api/auth/login',headers={'Origin':'http://testserver'},json={'username':'관리자','password':'postgres-test-password'}).status_code==200
        assert pg.get('/api/products').status_code==200
        assert pg.post('/api/auth/logout',headers={'Origin':'http://testserver'}).status_code==200
        assert pg.get('/api/products').status_code==401
