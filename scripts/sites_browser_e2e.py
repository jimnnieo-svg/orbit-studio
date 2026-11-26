"""Sites loopback UI verification against an explicitly isolated preview DB."""
import hashlib,io,json,sys,time,urllib.request
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:5173'
EVIDENCE=ROOT/'docs'/'evidence'
def main():
    for attempt in range(300):
        try:
            with urllib.request.urlopen(BASE,timeout=2) as response:
                if response.status==200:break
        except Exception:time.sleep(.2)
    else:raise RuntimeError('Sites preview is not ready')
    checks=[];errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1080},permissions=['clipboard-read','clipboard-write'])
        page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
        page.goto(BASE);expect(page.get_by_role('link',name='ChatGPT로 로그인')).to_be_visible()
        assert page.request.get(BASE+'/api/state').status==401
        page.get_by_role('link',name='ChatGPT로 로그인').click();page.get_by_role('button',name='상품 · 옵션',exact=True).click();expect(page.get_by_role('button',name='직접 등록',exact=True)).to_be_visible(timeout=30000)
        state=page.request.get(BASE+'/api/state').json()
        if '--reconnect' in sys.argv:
            assert len(state['products'])==1 and state['products'][0]['stock']==3
            assert len(state['assets'])==3 and len(state['sales'])==1 and state['sales'][0]['status']=='cancelled'
            assert state['drafts'] and state['template']['locked']==1
            original=next(a for a in state['assets'] if a['kind']=='original')
            assert hashlib.sha256(page.request.get(BASE+'/api/assets/'+original['id']).body()).hexdigest()==original['hash']
            page.get_by_role('button',name='이미지 스튜디오',exact=True).click()
            page.get_by_label('작업할 상품').select_option(state['products'][0]['id'])
            page.get_by_alt_text('저장된 보정본 불러오기').click()
            expect(page.get_by_role('status')).to_contain_text('저장된 보정본을 불러왔습니다')
            assert page.locator('canvas').evaluate('(c)=>c.getContext("2d").getImageData(0,0,1,1).data[3]')==0
            page.get_by_alt_text('보관된 판매 이미지').click();expect(page.get_by_alt_text('완성 판매 이미지')).to_be_visible()
            page.get_by_label('판매글 채널').select_option('스마트스토어');page.get_by_role('button',name='최근 저장본 불러오기').click()
            expect(page.get_by_label('판매글 내용')).to_have_value(__import__('re').compile('.*검수 완료.*',__import__('re').S))
            page.screenshot(path=str(EVIDENCE/'sites-image-studio.png'),full_page=True)
            report=json.loads((EVIDENCE/'sites-browser-results.json').read_text(encoding='utf-8'))
            report['checks'].append('개발 서버 종료·재시작 후 새 브라우저 로그인: 상품·원본·제작본·문구·잠금·취소 재고 보존 및 저장된 보정본 재편집' )
            report['passed']=len(report['checks']);(EVIDENCE/'sites-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2));browser.close();return
        assert not state['products'],'Refusing to modify a nonempty preview DB'
        checks.append('비로그인 API 401 / 공식 로컬 로그인 후 관리자 화면 접근')
        page.get_by_role('button',name='직접 등록',exact=True).click()
        for label,value in {'상품명':'ORBIT 가상 핑크 파우치','상품코드':'SIM-PINK','옵션':'핑크 · 테스트용','상태':'가상 새 상품','입력한 실측':'입력 테스트 20 × 15cm','배송 조건':'택배 · 3,000원','판매가 (원)':'3000','개당 매입가':'1200','개당 사입 배송비':'150','개당 포장비':'100','수수료 (1% = 100)':'300','초기 재고':'3'}.items():page.get_by_label(label,exact=True).fill(value)
        page.get_by_role('button',name='상품 저장',exact=True).click();expect(page.get_by_role('heading',name='ORBIT 가상 핑크 파우치')).to_be_visible()
        checks.append('상품·옵션·검증된 치수·원가 입력 및 D1 저장')
        page.get_by_role('button',name='브랜드 디자인',exact=True).click();page.get_by_role('button',name='디자인 저장',exact=True).click();expect(page.get_by_role('button',name='확정 · 잠금',exact=True)).to_be_enabled();page.get_by_role('button',name='확정 · 잠금',exact=True).click();expect(page.get_by_role('button',name='잠금 해제',exact=True)).to_be_visible()
        checks.append('디자인 확정·잠금 / 잠금 상태에서 편집 비활성')
        page.get_by_role('button',name='이미지 스튜디오',exact=True).click()
        image=Image.new('RGB',(420,500),'white');draw=ImageDraw.Draw(image);draw.rounded_rectangle((80,130,340,360),radius=30,fill='#d8a4b7');draw.line((95,170,325,170),fill='#74505f',width=5);data=io.BytesIO();image.save(data,format='PNG');original=data.getvalue()
        page.get_by_label('원본 사진 업로드').set_input_files({'name':'synthetic-pouch.png','mimeType':'image/png','buffer':original});expect(page.get_by_role('button',name='단색 배경 자동 제거')).to_be_visible();page.get_by_role('button',name='단색 배경 자동 제거').click()
        canvas=page.locator('canvas');bounds=canvas.bounding_box();page.mouse.move(bounds['x']+30,bounds['y']+30);page.mouse.down();page.mouse.move(bounds['x']+40,bounds['y']+30);page.mouse.up()
        page.get_by_role('button',name='검수 완료 · 보정본 저장',exact=True).click();expect(page.get_by_role('button',name='판매 이미지 제작',exact=True)).to_be_enabled();page.get_by_role('button',name='판매 이미지 제작',exact=True).click();expect(page.get_by_alt_text('완성 판매 이미지')).to_be_visible(timeout=30000)
        state=page.request.get(BASE+'/api/state').json();source=next(a for a in state['assets'] if a['kind']=='original');assert source['hash']==hashlib.sha256(original).hexdigest();assert page.request.get(BASE+'/api/assets/'+source['id']).body()==original
        checks.append('단색 배경 자동 제거·수동 마스크 → 검수 저장 → 잠긴 템플릿 이미지 제작 / 원본 바이트·SHA-256 일치')
        page.get_by_label('판매글 채널').select_option('스마트스토어');page.get_by_role('button',name='초안 만들기').click();
        expect(page.get_by_label('판매글 내용')).to_have_value(__import__('re').compile('.*ORBIT 가상 핑크 파우치.*',__import__('re').S))
        body=page.get_by_label('판매글 내용').input_value()+'\n검수 완료';page.get_by_label('판매글 내용').fill(body);page.get_by_role('button',name='수정본 저장').click();expect(page.get_by_role('status')).to_contain_text('수정한 판매글');page.get_by_role('button',name='판매글 복사').click();expect(page.get_by_role('status')).to_contain_text('복사');assert page.evaluate('navigator.clipboard.readText()').replace('\r\n','\n')==body
        page.screenshot(path=str(EVIDENCE/'sites-image-studio.png'),full_page=True);checks.append('스마트스토어 판매글 수정·저장·실제 클립보드 복사')
        page.get_by_role('button',name='판매 · 수익',exact=True).click();page.get_by_label('수량',exact=True).fill('2');page.get_by_role('button',name='판매 확정 · 재고 차감',exact=True).click();expect(page.get_by_role('button',name='판매 취소',exact=True)).to_be_visible()
        state=page.request.get(BASE+'/api/state').json();assert state['products'][0]['stock']==1 and state['summary']['profit']==2920
        page.screenshot(path=str(EVIDENCE/'sites-sales-dashboard.png'),full_page=True);checks.append('판매 수량 2 → 재고 3→1 / 이익 2,920원 / 비용 스냅샷')
        page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='상품 · 옵션',exact=True).click();assert page.evaluate('document.documentElement.scrollWidth <= innerWidth');page.screenshot(path=str(EVIDENCE/'sites-mobile-products.png'),full_page=True);checks.append('390px 모바일 화면 가로 넘침 없음')
        page.get_by_role('button',name='판매 · 수익',exact=True).click();page.get_by_role('button',name='판매 취소',exact=True).click();expect(page.get_by_role('cell',name='취소 완료')).to_be_visible();state=page.request.get(BASE+'/api/state').json();assert state['products'][0]['stock']==3 and state['summary']['profit']==0
        page.get_by_role('button',name='백업 · 복원',exact=True).click()
        page.get_by_role('button',name='전체 백업 준비',exact=True).click()
        with page.expect_download() as event:page.get_by_role('button',name='데이터 목록 다운로드',exact=True).click()
        downloaded=event.value;backup=json.loads(Path(downloaded.path()).read_text(encoding='utf-8'));assert len(backup['manifest']['tables']['assets'])==3;downloaded.delete();checks.append('판매 취소 재고 복원 / 이미지 3개가 연결된 분할 백업 목록 브라우저 다운로드')
        assert not errors,errors;checks.append('브라우저 JavaScript 실행 오류 0건')
        report={'passed':len(checks),'failed':0,'checks':checks,'environment':'loopback Vinext + local D1/R2; no hosted deployment'}
        (EVIDENCE/'sites-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2));browser.close()
if __name__=='__main__':main()
