"""Cloud boundary tests: no paid providers are contacted."""
import io
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from app import storage
from app.auth import COOKIE, validate_config
from app.db import connect, data_root, db_path, init_db
from app.main import app
from app.operations import backup, export_sqlite, inspect_bundle, restore
from test_app import product, transparent_png
from test_stabilization import photo


@pytest.fixture
def auth_client(client, monkeypatch):
    monkeypatch.setenv("ORBIT_ADMIN_USER", "owner")
    monkeypatch.setenv("ORBIT_ADMIN_PASSWORD_HASH", PasswordHasher().hash("synthetic-password-only"))
    monkeypatch.setenv("ORBIT_PUBLIC_URL", "http://testserver")
    with TestClient(app) as secured:
        yield secured


def login(client, password="synthetic-password-only"):
    return client.post("/api/auth/login", headers={"Origin":"http://testserver"},
        json={"username":"owner", "password":password})


def test_auth_protects_records_images_exports_and_docs(auth_client):
    for path in ("/api/products", "/api/sales", "/media/originals/test.png", "/api/export/backup.zip", "/docs", "/openapi.json"):
        assert auth_client.get(path).status_code == 401
    assert auth_client.get("/healthz").json() == {"ok":True}
    assert auth_client.get("/",follow_redirects=False).headers["location"] == "/login"
    response=login(auth_client)
    assert response.status_code==200
    cookie=response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert auth_client.get("/api/products").status_code==200
    assert auth_client.post("/api/products",json={"name":"blocked"}).status_code==403
    assert auth_client.post("/api/products",headers={"Origin":"https://evil.invalid"},json={"name":"blocked"}).status_code==403
    response=auth_client.post("/api/products",headers={"Origin":"http://testserver"},json={"name":"owned"})
    assert response.status_code==200
    token=auth_client.cookies.get(COOKIE)
    assert auth_client.post("/api/auth/logout",headers={"Origin":"http://testserver"}).status_code==200
    auth_client.cookies.set(COOKIE,token)
    assert auth_client.get("/api/products").status_code==401


def test_login_rate_limit_is_shared_in_database(auth_client):
    for _ in range(5):
        assert login(auth_client,"wrong").status_code==401
    assert login(auth_client).status_code==429


def test_credential_rotation_revokes_sessions(auth_client,monkeypatch):
    assert login(auth_client).status_code==200
    monkeypatch.setenv("ORBIT_ADMIN_PASSWORD_HASH", PasswordHasher().hash("changed-test-password"))
    assert auth_client.get("/api/products").status_code==401


def test_session_expiry(auth_client):
    login(auth_client)
    with connect() as con:
        con.execute("UPDATE auth_sessions SET expires_at='2000-01-01T00:00:00+00:00'")
    assert auth_client.get("/api/products").status_code==401


def test_cloud_fails_closed_without_required_configuration(client,monkeypatch):
    monkeypatch.setenv("ORBIT_MODE","cloud")
    with pytest.raises(RuntimeError,match="Missing cloud settings"):
        validate_config()


def test_cloud_cookie_and_https_config(client,monkeypatch):
    monkeypatch.setenv("ORBIT_MODE","cloud")
    monkeypatch.setenv("ORBIT_ADMIN_PASSWORD_HASH",PasswordHasher().hash("synthetic-password-only"))
    monkeypatch.setenv("ORBIT_ADMIN_USER","owner")
    monkeypatch.setenv("ORBIT_PUBLIC_URL","https://testserver")
    # Exercise middleware with the isolated SQLite fixture; separately test startup config.
    response=client.post("/api/auth/login",headers={"Origin":"https://testserver"},json={"username":"owner","password":"synthetic-password-only"})
    assert response.status_code==200 and "Secure" in response.headers["set-cookie"]
    assert response.headers["strict-transport-security"]=="max-age=31536000"
    assert client.get("/api/products",headers={"Host":"evil.invalid"}).status_code==400


def test_s3_publishes_original_cutout_render_and_recovers_empty_cache(client,monkeypatch):
    objects={}
    def put_object(**kw): objects[kw["Key"]]=kw["Body"].read()
    def download_file(bucket,key,path): Path(path).write_bytes(objects[key])
    fake=SimpleNamespace(put_object=put_object,download_file=download_file)
    monkeypatch.setenv("ORBIT_STORAGE","s3");monkeypatch.setenv("S3_BUCKET","test-only")
    monkeypatch.setattr(storage,"client",lambda:fake)
    p=product(client);raw=transparent_png();pic=photo(client,p["id"],raw)
    client.post("/api/template/lock")
    poster=client.post("/api/poster/generate",json={"product_id":p["id"],"photo_ids":[pic["id"]]}).json()
    assert objects[storage.key_for(pic["original_path"])]==raw
    assert any(key.startswith("cutouts/") for key in objects)
    assert any(key.startswith("renders/") for key in objects)
    for key in objects:
        (data_root()/key).unlink()  # Synthetic disposable cache only.
    assert client.get(pic["original_url"]).content==raw
    assert client.get(poster["url"]).content.startswith(b"\x89PNG")


def test_failed_object_upload_never_commits_photo(client,monkeypatch):
    p=product(client)
    def fail(path): raise OSError("test storage unavailable")
    monkeypatch.setattr(storage,"publish",fail)
    response=client.post("/api/photos",data={"product_id":p["id"],"method":"none"},files={"file":("test.png",transparent_png(),"image/png")})
    assert response.status_code==400
    assert client.get(f"/api/products/{p['id']}/photos").json()==[]


def test_portable_backup_restore_and_source_preservation(client,tmp_path,monkeypatch):
    p=product(client);pic=photo(client,p["id"])
    client.post("/api/sales",json={"product_id":p["id"],"qty":1})
    source=db_path();before=source.read_bytes()
    output=tmp_path/"transfer.zip"
    report=export_sqlite(source,output)
    assert report["tables"]["sales"]==1 and source.read_bytes()==before
    assert restore(output)["validated"]
    with pytest.raises(ValueError,match="not empty"):
        restore(output,apply=True)
    monkeypatch.setenv("ORBIT_DATA_DIR",str(tmp_path/"new-target"))
    assert restore(output,apply=True)["restored"]
    assert client.get(f"/api/products/{p['id']}").json()["stock"]==4
    assert client.get(pic["original_url"]).content==transparent_png()
    assert client.get("/api/sales").json()[0]["profit"]==1460
    assert backup(tmp_path/"second.zip")["tables"]["sales"]==1


def test_restore_rejects_unlisted_path_traversal(client,tmp_path):
    output=tmp_path/"good.zip";backup(output)
    bad=tmp_path/"bad.zip"
    bad.write_bytes(output.read_bytes())
    with zipfile.ZipFile(bad,"a") as archive: archive.writestr("../outside.txt","bad")
    with pytest.raises(ValueError,match="Unlisted"):
        inspect_bundle(bad)
    assert not (tmp_path.parent/"outside.txt").exists()


def test_restore_rejects_corrupt_media(client,tmp_path):
    p=product(client);photo(client,p["id"])
    output=tmp_path/"good.zip";backup(output)
    bad=tmp_path/"bad.zip"
    with zipfile.ZipFile(output) as source, zipfile.ZipFile(bad,"w") as target:
        for item in source.infolist():
            target.writestr(item.filename,source.read(item.filename) if item.filename=="database.json" else b"corrupt")
    with pytest.raises(ValueError,match="hash mismatch"):
        inspect_bundle(bad)
