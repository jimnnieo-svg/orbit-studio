"""Regression cases for Phase 1; all records/images are synthetic."""
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.db import connect, data_root, init_db
from app.main import app
from test_app import BASE, product, transparent_png


def photo(client, pid, raw=None, method="none"):
    raw = raw or transparent_png()
    response = client.post("/api/photos", data={"product_id": pid, "method": method},
                           files={"file": ("synthetic.png", raw, "image/png")})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("channel", ["당근", "번개장터", "네이버 스마트스토어"])
def test_verified_listing_facts(client, channel):
    p = client.post("/api/products", json={**BASE, "options": "블루 1종",
        "condition": "새 상품 / 표면 흠집 있음", "measurements": "가로 4cm (직접 측정)",
        "delivery_terms": "택배 3,000원, 제주 추가 3,000원"}).json()
    response = client.post(f"/api/products/{p['id']}/draft", json={"channel": channel})
    assert response.status_code == 200, response.text
    for fact in ["블루 1종", "표면 흠집 있음", "가로 4cm", "제주 추가 3,000원"]:
        assert fact in response.json()["body"]


def test_ai_requires_explicit_opt_in_even_with_key(client, monkeypatch):
    import openai
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-no-network")
    calls = []
    def forbidden(**kwargs):
        calls.append(kwargs)
        raise AssertionError("Unexpected paid call")
    monkeypatch.setattr(openai, "OpenAI", forbidden)
    p = product(client)
    res = client.post(f"/api/products/{p['id']}/draft", json={"channel": "당근"})
    assert res.status_code == 200
    assert calls == []


def test_ai_untrusted_claims_fall_back_to_verified_copy(client, monkeypatch):
    import openai
    from types import SimpleNamespace
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-no-network")
    fake = SimpleNamespace(responses=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        output_text=json.dumps({"title": "정품 99cm", "body": "정품 99cm, 3,000원"}))))
    monkeypatch.setattr(openai, "OpenAI", lambda **kw: fake)
    p = product(client)
    result = client.post(f"/api/products/{p['id']}/draft", json={"use_ai": True}).json()
    assert "99cm" not in result["body"] and "정품" not in result["title"]
    assert BASE["notes"] in result["body"]
    assert result["mode"].startswith("로컬")
    fake.responses.create=lambda **kw: SimpleNamespace(output_text='{"tone":"friendly"}')
    accepted=client.post(f"/api/products/{p['id']}/draft",json={"use_ai":True}).json()
    assert accepted['mode'].startswith('GPT')
    assert BASE['notes'] in accepted['body'] and '3,000원' in accepted['body']


def test_locked_layout_cannot_be_overridden(client):
    p = product(client); pic = photo(client, p["id"])
    client.post("/api/template/lock")
    res = client.post("/api/poster/generate", json={"product_id": p["id"],
        "photo_ids": [pic["id"]], "layout_override": "1"})
    assert res.status_code == 409


def test_hash_tampering_blocks_render(client):
    p = product(client); pic = photo(client, p["id"])
    path = data_root() / pic["original_path"]
    path.write_bytes(path.read_bytes() + b"tampered-test-fixture")
    response = client.post("/api/poster/generate", json={"product_id": p["id"], "photo_ids": [pic["id"]]})
    assert response.status_code == 409


def test_repeated_manual_save_does_not_erase_semitransparent_edges(client):
    raw = io.BytesIO(); Image.new("RGBA", (24, 24), (40, 100, 200, 128)).save(raw, format="PNG")
    p = product(client); pic = photo(client, p["id"], raw.getvalue())
    mask = raw.getvalue()
    for _ in range(2):
        res = client.post(f"/api/photos/{pic['id']}/mask", files={"file": ("mask.png", mask, "image/png")})
        assert res.status_code == 200
        mask = client.get(res.json()["cutout_url"]).content
        assert Image.open(io.BytesIO(mask)).getpixel((10, 10)) == (40, 100, 200, 128)


def test_full_workflow_restart_and_cost_snapshot(client):
    p = product(client); raw = transparent_png(); pic = photo(client, p["id"], raw)
    reviewed = client.post(f"/api/photos/{pic['id']}/review")
    assert reviewed.status_code == 200
    assert not reviewed.json()["review_required"]
    locked = client.post("/api/template/lock").json()
    poster = client.post("/api/poster/generate", json={"product_id": p["id"], "photo_ids": [pic["id"]]}).json()
    assert not poster["draft"]
    assert poster["manifest"]["template_version"] == locked["version"]
    assert poster["manifest"]["product"]["sale_price"] == BASE["sale_price"]
    draft = client.post(f"/api/products/{p['id']}/draft", json={"channel": "네이버 스마트스토어"}).json()
    assert client.post(f"/api/products/{p['id']}/drafts", json={
        "channel": draft["channel"], "title": draft["title"], "body": draft["body"] + "\n직접 검수 완료"}).status_code == 200
    sale = client.post("/api/sales", json={"product_id": p["id"], "qty": 2,
        "discount": 500, "shipping_actual": 2000, "shipping_charged": 2500}).json()
    assert (sale["revenue"], sale["total_cost"], sale["profit"], sale["margin_pct"]) == (8000, 5065, 2935, 36.69)
    assert client.put(f"/api/products/{p['id']}", json={**BASE, "purchase_cost": 9999}).status_code == 200
    init_db()
    with TestClient(app) as restarted:
        assert restarted.get(f"/api/products/{p['id']}").json()["stock"] == 3
        assert restarted.get("/api/sales").json()[0]["profit"] == 2935
        assert restarted.get("/api/sales").json()[0]["purchase_unit"] == 1200
        assert restarted.get(f"/api/products/{p['id']}/drafts").json()[0]["body"].endswith("직접 검수 완료")
        assert restarted.get(f"/api/products/{p['id']}/posters").json()[0]["id"] == poster["id"]
        assert restarted.get(pic["original_url"]).content == raw
        assert hashlib.sha256(raw).hexdigest() == pic["original_sha256"]
        assert restarted.post(f"/api/sales/{sale['id']}/cancel").status_code == 200
        assert restarted.get(f"/api/products/{p['id']}").json()["stock"] == 5
        assert restarted.get("/api/dashboard").json()["sales"]["profit"] == 0


def test_concurrent_sales_never_oversell(client):
    p = client.post("/api/products", json={**BASE, "stock": 1}).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post("/api/sales", json={"product_id": p["id"], "qty": 1}), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert client.get(f"/api/products/{p['id']}").json()["stock"] == 0


def test_database_migration_preserves_existing_rows(client):
    p = product(client)
    init_db(); init_db()
    saved = client.get(f"/api/products/{p['id']}").json()
    assert saved["stock"] == 5 and saved["name"] == BASE["name"]


def test_legacy_product_columns_are_added_without_data_loss(client):
    p=product(client)
    with connect() as con:
        for name in ('options','condition','measurements','delivery_terms'):
            con.execute(f'ALTER TABLE products DROP COLUMN {name}')
    init_db()
    restored=client.get(f"/api/products/{p['id']}").json()
    assert restored['stock']==5 and restored['sale_price']==3000
    assert all(restored[k]=='' for k in ('options','condition','measurements','delivery_terms'))


def test_concurrent_cancel_restores_only_once(client):
    p=product(client)
    sale=client.post('/api/sales',json={'product_id':p['id'],'qty':2}).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:client.post(f"/api/sales/{sale['id']}/cancel"),range(2)))
    assert sorted(r.status_code for r in responses)==[200,409]
    assert client.get(f"/api/products/{p['id']}").json()['stock']==5
