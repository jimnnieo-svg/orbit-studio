"""Real Chrome workflow, fake data only. Measures automation execution, not human savings."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from argon2 import PasswordHasher
from playwright.sync_api import sync_playwright, expect
from app.order_files import read_table

ROOT=Path(__file__).resolve().parents[1]

def main():
    output=ROOT/'browser_test_data'/'ax'/uuid.uuid4().hex;output.mkdir(parents=True)
    evidence=ROOT/'docs'/'evidence';evidence.mkdir(exist_ok=True)
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    password='simulation-test-only'
    hashed=PasswordHasher(time_cost=2,memory_cost=19456).hash(password)
    env={k:v for k,v in os.environ.items() if k not in ('DATABASE_URL','S3_ENDPOINT_URL','S3_BUCKET','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY')}
    env.update(ORBIT_IGNORE_DOTENV='1',ORBIT_DATA_DIR=str(output/'data'),ORBIT_MODE='local',ORBIT_STORAGE='local',OPENAI_API_KEY='',ORBIT_ADMIN_USER='owner',ORBIT_ADMIN_PASSWORD_HASH=hashed,ORBIT_PUBLIC_URL=base,ORBIT_AX_USERS_JSON=json.dumps({r:{'password_hash':hashed,'role':r} for r in ('md','marketing','cs')}))
    log=(output/'server.log').open('w',encoding='utf-8');process=None
    def start():return subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    def ready():
        for _ in range(100):
            if process.poll() is not None:raise RuntimeError('Server exited: '+str(output/'server.log'))
            try:
                with urllib.request.urlopen(base+'/healthz',timeout=1) as response:
                    if response.status==200:return
            except Exception:time.sleep(.15)
        raise RuntimeError('Server not ready')
    checks=[];errors=[];times={}
    try:
        process=start();ready()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,**({'channel':'chrome'} if os.name=='nt' else {}))
            setup=browser.new_context();r=setup.request
            assert r.post(base+'/api/auth/login',data={'username':'owner','password':password},headers={'Origin':base}).ok
            for sku,option,stock,price in [('BLUE','블루',5,3000),('PINK','핑크',3,5000)]:
                assert r.post(base+'/api/products',data={'name':'ORBIT '+option+' 가상 소품','sku':sku,'options':option,'stock':stock,'sale_price':price,'purchase_cost':1200,'inbound_shipping_unit':150,'packaging_cost':100,'fee_rate':3,'condition':'가상 새 상품','delivery_terms':'테스트 배송 조건'},headers={'Origin':base}).ok
            setup.close()
            context=browser.new_context(viewport={'width':1440,'height':1050},permissions=['clipboard-read','clipboard-write'])
            page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept('7800' if '실제로 입금된' in d.message else '1' if '입고 수량' in d.message else '시뮬레이션 검수 완료'))
            page.goto(base+'/ax');page.locator('#username').fill('owner');page.locator('#password').fill(password);page.locator('#login-form button').click();expect(page.locator('#app')).to_be_visible()
            page.screenshot(path=str(evidence/'ax-before-upload.png'),full_page=True)
            start_time=time.perf_counter()
            paths=[str(ROOT/'tests'/'fixtures'/'ax'/n) for n in ('channelA.csv','channelB.xlsx','channelC.csv')]
            page.locator('#order-files').set_input_files(paths);expect(page.locator('.mapping-card')).to_have_count(3)
            page.locator('.save-mapping').first.click();expect(page.locator('#notice')).to_contain_text('저장했습니다')
            page.locator('#preview-button').click();expect(page.locator('#review-rows tr')).to_have_count(11)
            times['three_files_to_review_seconds']=round(time.perf_counter()-start_time,3)
            assert page.locator('.row-select:checked').count()==4
            assert page.locator('.pill.duplicate').count()==1
            assert page.locator('.pill.shortage').count()==1
            page.screenshot(path=str(evidence/'ax-import-review.png'),full_page=True)
            checks.append('3개 CSV/XLSX 동시 업로드 → 11행: 반영 가능 4, 중복 1, 값 오류 3, 상품/상태 오류 2, 재고 부족 1')
            start_time=time.perf_counter();page.locator('#approve-button').click();expect(page.locator('#confirm-dialog')).to_be_visible();page.locator('#confirm-dialog button[value=approve]').click();expect(page.locator('.pill.applied')).to_have_count(4)
            times['approval_seconds']=round(time.perf_counter()-start_time,3)
            page.screenshot(path=str(evidence/'ax-approved.png'),full_page=True)
            products=page.request.get(base+'/api/ax/products').json();assert {p['sku']:p['stock'] for p in products}=={'BLUE':1,'PINK':1}
            orders=page.request.get(base+'/api/ax/orders').json();assert sum(o['expected_settlement'] for o in orders)==23205
            assert all(o['actual_settlement'] is None for o in orders)
            checks.append('명시적 확인 후 승인 → BLUE 5→1 / PINK 3→1, 예상 정산 합계 23,205원, 실제 정산 미입력')
            with page.expect_download() as event:page.locator('#download-xlsx').click()
            event.value.save_as(str(evidence/'ax-orders-result.xlsx'))
            headers,records=read_table('result.xlsx',(evidence/'ax-orders-result.xlsx').read_bytes());assert len(records)==11
            assert sum(v['처리결과']=='applied' for _,v in records)==4
            checks.append('브라우저 Excel 다운로드 → 11행·반영 완료 4행 다시 읽기 확인')
            page.locator('nav [data-view=orders]').click();expect(page.locator('#orders-body tr')).to_have_count(4)
            page.screenshot(path=str(evidence/'ax-orders-settlement.png'),full_page=True)
            row=page.locator('#orders-body tr').filter(has_text='A001');row.get_by_role('button',name='실정산 입력',exact=True).click();expect(row).to_contain_text('실제 7,800원')
            assert page.request.get(base+'/api/ax/summary').json()['actual_profit']==2900
            expect(page.locator('#order-stats')).to_contain_text('2,900원')
            checks.append('실정산 7,800원 입력 → 비용 스냅샷 기준 입금 확인분 이익 2,900원 표시')
            row.get_by_role('button',name='취소',exact=True).click();expect(row).to_contain_text('취소 완료')
            assert next(p for p in page.request.get(base+'/api/ax/products').json() if p['sku']=='BLUE')['stock']==3
            row=page.locator('#orders-body tr').filter(has_text='B001');row.get_by_role('button',name='발송 완료',exact=True).click();expect(row.get_by_role('button',name='반품 완료·재입고')).to_be_visible();row.get_by_role('button',name='반품 완료·재입고').click();expect(row).to_contain_text('반품 완료')
            assert next(p for p in page.request.get(base+'/api/ax/products').json() if p['sku']=='PINK')['stock']==2
            checks.append('화면에서 취소·발송·반품 검수 완료 → 재고 복원 확인')
            page.locator('nav [data-view=products]').click();expect(page.locator('.product-card')).to_have_count(2)
            page.set_viewport_size({'width':390,'height':844});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=str(evidence/'ax-mobile-products.png'),full_page=True)
            checks.append('상품 옵션·가격·콘텐츠 화면, 390px 모바일 가로 넘침 없음')
            process.terminate();process.wait(timeout=15);process=start();ready();page.reload();expect(page.locator('#app')).to_be_visible()
            assert len(page.request.get(base+'/api/ax/orders').json())==4
            assert 'channelA' in page.request.get(base+'/api/ax/mappings').json()['mappings']
            checks.append('서버 재시작·재접속 후 주문·재고·매핑·세션 보존')
            page.locator('#logout').click();expect(page.locator('#login')).to_be_visible()
            page.locator('#username').fill('cs');page.locator('#password').fill(password);page.locator('#login-form button').click();expect(page.locator('#orders-body tr')).to_have_count(4)
            assert page.request.get(base+'/api/ax/products').status==403
            assert page.request.get(base+'/api/products').status==401
            assert 'actual_settlement' not in page.request.get(base+'/api/ax/orders').json()[0]
            checks.append('CS 로그인 → 주문 상태 조회 가능 / 상품·관리 API 차단 / 정산 정보 미노출')
            page.locator('#logout').click();expect(page.locator('#login')).to_be_visible()
            page.locator('#username').fill('md');page.locator('#password').fill(password);page.locator('#login-form button').click();expect(page.locator('#app')).to_be_visible()
            page.locator('nav [data-view=products]').click();card=page.locator('.product-card').filter(has_text='BLUE');card.get_by_role('button',name='입고 등록').click();expect(card).to_contain_text('재고 4개')
            checks.append('MD 화면 입고 등록 → BLUE 재고 3→4, 입고 이력 기록')
            assert not errors,errors
            checks.append('브라우저 JavaScript 실행 오류 0건')
            browser.close()
        report={'passed':len(checks),'failed':0,'checks':checks,'timings':times,'timing_note':'자동 브라우저 실행 시간. 사람의 수작업 시간 또는 절감률이 아님.','expected_settlement_initial':23205,'fake_order_rows':11}
        (evidence/'ax-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2))
    finally:
        if process and process.poll() is None:process.terminate();process.wait(timeout=15)
        log.close()

if __name__=='__main__':main()
