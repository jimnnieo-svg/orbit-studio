"""Real browser E2E using synthetic data in a new ignored directory each run.
No user DB, existing photos, provider accounts or API keys are used.
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

from argon2 import PasswordHasher
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]


def main():
    output=ROOT/"browser_test_data"/"evidence"/uuid.uuid4().hex
    output.mkdir(parents=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    base=f"http://127.0.0.1:{port}"
    env={k:v for k,v in os.environ.items() if k not in ("DATABASE_URL","S3_ENDPOINT_URL","S3_BUCKET","S3_ACCESS_KEY_ID","S3_SECRET_ACCESS_KEY")}
    env.update(ORBIT_DATA_DIR=str(output/"data"),ORBIT_IGNORE_DOTENV="1",OPENAI_API_KEY="",
        ORBIT_MODE="local",ORBIT_STORAGE="local",ORBIT_ADMIN_USER="owner",
        ORBIT_ADMIN_PASSWORD_HASH=PasswordHasher().hash("browser-test-password"),ORBIT_PUBLIC_URL=base)
    image=Image.new("RGB",(320,320),"#fff9ef");draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((70,50,250,275),radius=35,fill="#a1c8d3",outline="#425b69",width=6)
    draw.ellipse((130,90,190,150),fill="#fff3f6",outline="#425b69",width=3)
    fixture=output/"synthetic-product.png";image.save(fixture)
    log=(output/"server.log").open("w",encoding="utf-8")
    process=None
    def start():
        return subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    def ready():
        for _ in range(100):
            if process.poll() is not None: raise RuntimeError("Test server exited; inspect server.log")
            try:
                with urllib.request.urlopen(base+"/healthz",timeout=1) as response:
                    if response.status==200:return
            except Exception: time.sleep(.2)
        raise RuntimeError("Test server not ready")
    checks=[];errors=[]
    try:
        process=start();ready()
        with sync_playwright() as pw:
            options={"headless":True}
            if os.name=="nt":options["channel"]=os.getenv("ORBIT_BROWSER_CHANNEL","chrome")
            browser=pw.chromium.launch(**options)
            context=browser.new_context(viewport={"width":1440,"height":1100},permissions=["clipboard-read","clipboard-write"])
            page=context.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
            page.on("dialog",lambda dialog:dialog.accept())
            page.goto(base);expect(page.locator("#login-form")).to_be_visible()
            page.locator("#username").fill("owner");page.locator("#password").fill("browser-test-password")
            page.locator("#login-form button").click()
            page.locator('[data-action="new-product"]').first.click()
            for key,value in {"name":"ORBIT 테스트 소품", "category":"테스트 소품", "sale_price":"3000", "purchase_cost":"1200", "inbound_shipping_unit":"150", "packaging_cost":"100", "fee_rate":"3", "options":"블루 1종", "condition":"새 상품 / 표면 흠집 있음", "measurements":"가로 4cm (직접 측정)", "delivery_terms":"택배 2,500원"}.items():
                page.locator(f"#prod-{key}").fill(value)
            page.locator('[name="stock"]').fill("5")
            page.locator('[name="notes"]').fill("표면 흠집을 확인해 주세요.")
            page.locator('#product-form button[type="submit"]').click()
            expect(page.locator("#upload-form")).to_be_visible()
            checks.append("관리자 로그인 · 상품 등록 → 사진 화면 연결")
            page.locator("#upload-files").set_input_files(str(fixture))
            page.locator("#upload-button").click()
            expect(page.locator('[data-action="review-photo"]')).to_have_count(1)
            page.locator('[data-action="review-photo"]').click()
            expect(page.locator('.compare-grid img')).to_have_count(2)
            page.locator('#modal-root [data-action="manual-mask"]').click()
            expect(page.locator("#mask-save")).to_be_enabled()
            box=page.locator("#mask-canvas").bounding_box()
            page.mouse.click(box["x"]+10,box["y"]+10)
            page.locator("#mask-save").click()
            expect(page.locator("#modal-root .modal")).to_have_count(0)
            page.locator('[data-action="review-photo"]').click()
            page.locator('[data-action="approve-photo"]').click()
            page.locator('#nav [data-tab="design"]').click()
            page.locator('[data-action="lock-template"]').click()
            expect(page.locator('[data-action="unlock-template"]')).to_be_visible()
            page.locator('#nav [data-tab="poster"]').click()
            page.locator('[data-action="create-poster"]').click()
            expect(page.locator('.media-preview')).to_be_visible()
            page.screenshot(path=str(output/"01-image-workflow.png"),full_page=True)
            checks.append("자동 누끼 · 수동 보정 · 원본/결과 비교 · 디자인 잠금 · 포스터 제작")
            page.locator('#nav [data-tab="draft"]').click()
            page.locator('#draft-channel').select_option(label="네이버 스마트스토어")
            page.locator('[data-action="create-draft"]').click()
            expect(page.locator('#draft-body')).to_contain_text("가로 4cm")
            body=page.locator('#draft-body').input_value()+"\n직접 검수 완료"
            page.locator('#draft-body').fill(body)
            page.locator('[data-action="save-draft"]').click()
            expect(page.locator('#toast-root')).to_contain_text("저장")
            page.locator('[data-action="copy-draft"]').click()
            expect(page.locator('#toast-root')).to_contain_text("복사")
            copied=page.evaluate("navigator.clipboard.readText()")
            assert body in copied.replace("\r\n","\n"), repr(copied)
            page.screenshot(path=str(output/"02-listing.png"),full_page=True)
            checks.append("스마트스토어 판매글 생성 · 수정 저장 · 실제 클립보드 복사")
            page.locator('#nav [data-tab="sales"]').click()
            for field,value in {"qty":"2","discount":"500","shipactual":"2000","shipcharged":"2500"}.items():
                page.locator(f"#sale-{field}").fill(value)
            page.locator('#sale-form button[type="submit"]').click()
            expect(page.locator('#toast-root')).to_contain_text("2,935원")
            sales=page.request.get(base+"/api/sales").json()
            assert sales[0]["profit"]==2935 and sales[0]["margin_pct"]==36.69
            products=page.request.get(base+"/api/products").json();pid=products[0]["id"]
            assert products[0]["stock"]==3
            photos=page.request.get(base+f"/api/products/{pid}/photos").json()
            assert photos[0]["original_sha256"]==hashlib.sha256(fixture.read_bytes()).hexdigest()
            assert page.request.get(base+photos[0]["original_url"]).body()==fixture.read_bytes()
            checks.append("판매 매출 8,000원 · 비용 5,065원 · 이익 2,935원 · 재고 5→3 · 원본 SHA-256 일치")
            page.locator('#nav [data-tab="dashboard"]').click()
            page.screenshot(path=str(output/"03-dashboard.png"),full_page=True)
            page.set_viewport_size({"width":390,"height":844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(output/"04-mobile.png"),full_page=True)
            checks.append("390px 모바일 대시보드 가로 넘침 없음")
            process.terminate();process.wait(timeout=15)
            process=start();ready();page.reload()
            expect(page.locator('#nav')).to_be_visible()
            page.locator('#nav [data-tab="draft"]').click()
            expect(page.locator('#draft-body')).to_have_value(body)
            page.locator('#nav [data-tab="poster"]').click()
            expect(page.locator('.media-preview')).to_be_visible()
            page.locator('#nav [data-tab="sales"]').click()
            page.locator('[data-action="cancel-sale"]').click()
            expect(page.locator('#toast-root')).to_contain_text("재고 2개 복구")
            assert page.request.get(base+f"/api/products/{pid}").json()["stock"]==5
            assert page.request.get(base+"/api/dashboard").json()["sales"]["profit"]==0
            checks.append("서버 프로세스 재시작 후 세션·상품·이미지·문구·판매 보존 / 취소 재고 복원")
            page.locator('#logout-button').click()
            expect(page.locator('#login-form')).to_be_visible()
            assert page.request.get(base+"/api/products").status==401
            assert not errors,errors
            checks.append("로그아웃 접근 차단 · JavaScript 실행 오류 0건")
            browser.close()
        report={"passed":len(checks),"failed":0,"checks":checks,"output":str(output)}
        (output/"result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False,indent=2))
    finally:
        if process and process.poll() is None:
            process.terminate();process.wait(timeout=15)
        log.close()

if __name__=="__main__":main()
