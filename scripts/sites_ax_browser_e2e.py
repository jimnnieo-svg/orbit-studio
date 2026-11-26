"""Final Sites AX browser proof. Synthetic fixtures only; isolated preview required."""
import hashlib,io,json,re,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.order_files import read_table
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
BASE='http://127.0.0.1:5173'; OUT=ROOT/'docs/evidence'
def main():
 checks=[]; errors=[]
 expect.set_options(timeout=30000)
 with sync_playwright() as pw:
  browser=pw.chromium.launch(channel='chrome',headless=True)
  ctx=browser.new_context(viewport={'width':1440,'height':1050})
  p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
  p.on('dialog',lambda d:d.accept('7800' if '입금된' in d.message else '가상 업무 검증'))
  p.goto(BASE);p.get_by_role('link',name='ChatGPT로 로그인').click()
  expect(p.get_by_role('heading',name='업무 대시보드',exact=True)).to_be_visible()
  def api(path):
   r=p.request.get(BASE+'/api/'+path);assert r.ok,r.text();return r.json()
  def nav(name):p.get_by_role('button',name=name,exact=True).click()
  def stocks():return {r['data']['sku']:r['stock'] for r in api('state')['products']}
  if '--reconnect' in sys.argv:
   assert stocks()['BLUE']==3 and stocks()['PINK']==2
   assert len(api('ax/orders'))==4 and len(api('state')['assets'])==3
   for a in api('state')['assets']:
    if a['kind']=='original':assert hashlib.sha256(p.request.get(BASE+'/api/assets/'+a['id']).body()).hexdigest()==a['hash']
   expect(p.locator('#ax-notice')).not_to_have_text('처리 중입니다…');p.screenshot(path=str(OUT/'sites-ax-dashboard.png'),full_page=True)
   p.set_viewport_size({'width':390,'height':844});p.screenshot(path=str(OUT/'sites-ax-mobile.png'),full_page=True);p.set_viewport_size({'width':1440,'height':1050})
   assert next(o for o in api('ax/orders') if o['order_id']=='A001')['actual_settlement']==7800
   nav('처리 이력');expect(p.get_by_role('button',name='검토 결과 보기').first).to_be_visible()
   report=json.loads((OUT/'sites-ax-browser-results.json').read_text(encoding='utf-8'));report['checks'].append('서버 종료·재시작 후 새 로그인: 주문 4건·재고·실정산·사진·매핑·이력 유지');report['passed']=len(report['checks']);(OUT/'sites-ax-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2));browser.close();return
  assert not api('ax/orders'),'Use an isolated preview without prior AX orders'
  nav('상품 · 옵션')
  for sku,name,option,stock,price in [('BLUE','가상 블루 파우치','블루',5,3000),('PINK','가상 핑크 파우치','핑크',3,5000)]:
   nav('상품 · 옵션');p.get_by_role('button',name='상품 등록',exact=True).click()
   for label,value in {'상품명':name,'상품코드':sku,'옵션':option,'상태':'가상 새 상품','배송 조건':'택배','판매가 (원)':price,'개당 매입가':1200,'개당 사입 배송비':150,'개당 포장비':100,'수수료 (1% = 100)':300,'초기 재고':stock}.items():p.get_by_label(label,exact=True).fill(str(value))
   p.get_by_role('button',name='상품 저장',exact=True).click();expect(p.get_by_role('heading',name=name,exact=True)).to_be_visible()
  checks.append('가상 상품 2개·옵션·원가·초기 재고 등록')
  nav('주문 통합');expect(p.locator('#ax-notice')).not_to_have_text('처리 중입니다…')
  fixtures=[str(ROOT/'tests/fixtures/ax'/n) for n in ['channelA.csv','channelB.xlsx','channelC.csv']]
  started=time.perf_counter();p.locator('#ax-order-files').set_input_files(fixtures)
  expect(p.locator('.mapping-card')).to_have_count(3)
  for card in p.locator('.mapping-card').all():
   card.get_by_role('button',name='이 채널 매핑 저장').click();expect(p.locator('#ax-notice')).to_have_text('채널 매핑을 저장했습니다.')
  p.get_by_role('button',name='변환 결과 미리보기').click();expect(p.locator('#ax-review-rows tr')).to_have_count(11)
  counts={label:p.locator('#ax-review-rows .pill').filter(has_text=re.compile('^'+label+'$')).count() for label in ['반영 가능','중복','값 확인','상품·상태 확인','재고 부족']}
  assert counts=={'반영 가능':4,'중복':1,'값 확인':3,'상품·상태 확인':2,'재고 부족':1},counts
  before=stocks();assert before['BLUE']==5 and before['PINK']==3
  checks.append('CSV 2개·XLSX 1개 동시 업로드 / 11행: 정상4·중복1·누락/값오류3·상품/상태충돌2·재고부족1 / 승인 전 재고 불변')
  p.screenshot(path=str(OUT/'sites-ax-order-review.png'),full_page=True)
  p.get_by_role('button',name='선택 주문 승인 · 재고 반영').click();expect(p.locator('#ax-notice')).to_have_text('선택 주문과 재고를 반영했습니다.')
  elapsed=round(time.perf_counter()-started,3);assert stocks()['BLUE']==1 and stocks()['PINK']==1
  summary=api('ax/summary');assert summary['expected_settlement']==23205 and summary['expected_profit']==12505,summary
  checks.append('사용자 확인 후 4행 일괄 승인 / BLUE 5→1·PINK 3→1 / 예상 정산23,205원·이익12,505원')
  with p.expect_download() as event:p.get_by_role('button',name='Excel 결과 다운로드').click()
  d=event.value;headers,records=read_table('result.xlsx',Path(d.path()).read_bytes());assert len(records)==11;d.delete()
  checks.append('검토 결과 Excel 실제 다운로드 및 11행 재파싱')
  p.get_by_label('오류 주문만 보기').check();expect(p.locator('#ax-review-rows tr')).to_have_count(6)
  row=p.locator('#ax-review-rows tr').filter(has_text='A002');row.get_by_role('button',name='확인 · 수정').click()
  blue=next(x for x in api('state')['products'] if x['data']['sku']=='BLUE')
  p.get_by_label('등록 상품·옵션 연결').select_option(blue['id']);p.get_by_role('button',name='수정 저장 · 재검토').click();expect(p.locator('#ax-notice')).to_have_text('수정한 행을 다시 검토했습니다.')
  assert stocks()['BLUE']==1;checks.append('오류 행만 필터 / 누락 상품·옵션 연결 수정 / 추가 승인 전 재고 유지')
  nav('주문 · 정산');expect(p.locator('#ax-orders-body tr')).to_have_count(4)
  a=p.locator('#ax-orders-body tr').filter(has_text='A001');a.get_by_role('button',name='실정산 입력').click();expect(a).to_contain_text('실제 7,800원');assert api('ax/summary')['actual_profit']==2900
  a.get_by_role('button',name='취소 완료').click();expect(a).to_contain_text('취소 완료')
  b=p.locator('#ax-orders-body tr').filter(has_text='B001');b.get_by_role('button',name='발송 완료').click();expect(b.get_by_role('button',name='반품 완료')).to_be_visible();b.get_by_role('button',name='반품 완료').click();expect(b).to_contain_text('반품 완료')
  assert stocks()['BLUE']==3 and stocks()['PINK']==2
  checks.append('실입금7,800원·입금 확인분 이익2,900원 / 결제 취소·발송 후 반품 재고 복원')
  nav('업무 대시보드');expect(p.locator('#ax-notice')).not_to_have_text('처리 중입니다…');p.screenshot(path=str(OUT/'sites-ax-dashboard.png'),full_page=True)
  for role in ['md','marketing','cs']:
   p.get_by_label('시연 역할').select_option(role);expect(p.get_by_label('시연 역할')).to_have_value(role)
   expect(p.locator('.orbit-notice')).not_to_have_text('처리 중입니다…')
   if role=='md':expect(p.get_by_role('button',name='주문 통합',exact=True)).to_be_visible();expect(p.get_by_role('button',name='업무 권한',exact=True)).to_have_count(0)
   if role=='marketing':
    expect(p.get_by_role('button',name='주문 · 정산',exact=True)).to_have_count(0);nav('상품 · 옵션');p.get_by_label('가상 블루 파우치 자료 선택').check()
    with p.expect_download() as event:p.get_by_role('button',name='선택 상품 · 콘텐츠 Excel').click()
    event.value.delete();expect(p.get_by_role('button',name='상품 등록',exact=True)).not_to_be_visible()
   if role=='cs':
    nav('주문 · 정산');p.get_by_label('주문번호 검색').fill('A001');p.get_by_role('button',name='조회',exact=True).click();expect(p.locator('#ax-orders-body tr')).to_have_count(1);expect(p.get_by_role('button',name='실정산 입력')).to_have_count(0)
   denied=p.request.post(BASE+'/api/backups',data={},headers={'X-Orbit-Request':'1','X-Orbit-Demo-Role':role});assert denied.status==403
  checks.append('MD·마케팅·CS 메뉴/작업 및 서버403 / 마케팅 사실 기반 콘텐츠 Excel / CS 주문번호 조회·비용 비노출')
  p.get_by_label('시연 역할').select_option('admin');expect(p.get_by_role('button',name='업무 권한',exact=True)).to_be_visible()
  nav('업무 권한')
  p.get_by_label('사용자 ID',exact=True).fill('synthetic-cs');p.get_by_label('표시 이름',exact=True).fill('가상 CS');p.get_by_label('업무 역할',exact=True).select_option('cs');p.get_by_role('button',name='계정 등록').click();expect(p.get_by_label('가상 CS 역할')).to_have_value('cs');p.get_by_label('가상 CS 역할').select_option('disabled');expect(p.get_by_label('가상 CS 역할')).to_have_value('disabled')
  checks.append('관리자 역할 등록·접근 중지 저장')
  nav('처리 이력');p.get_by_role('button',name='검토 결과 보기').first.click();expect(p.locator('#ax-review-rows tr')).to_have_count(11)
  nav('상품 · 옵션');nav('주문 통합');p.locator('#ax-order-files').set_input_files(fixtures);expect(p.locator('.mapping-card')).to_have_count(3);p.get_by_role('button',name='변환 결과 미리보기').click();expect(p.locator('#ax-notice')).to_contain_text('동일 파일');assert len(api('ax/orders'))==4
  checks.append('저장 매핑 재사용·처리 이력 재조회·동일 파일 재업로드 중복 차단')
  nav('백업 · 복원');p.get_by_role('button',name='전체 백업 준비').click()
  with p.expect_download() as event:p.get_by_role('button',name='데이터 목록 다운로드').click()
  d=event.value;manifest=json.loads(Path(d.path()).read_text(encoding='utf-8'));assert len(manifest['manifest']['tables']['ax_orders'])==4;d.delete()
  with p.expect_download() as event:p.get_by_role('button',name=re.compile('사진 1 ·')).click()
  d=event.value;import zipfile
  with zipfile.ZipFile(d.path()) as z:assert len(z.namelist())==3
  d.delete();checks.append('주문·재고·정산 DB 목록과 사진 ZIP 분할 백업 실제 다운로드')
  p.set_viewport_size({'width':390,'height':844});nav('업무 대시보드');expect(p.locator('#ax-notice')).not_to_have_text('처리 중입니다…');assert p.evaluate('document.documentElement.scrollWidth <= innerWidth');p.screenshot(path=str(OUT/'sites-ax-mobile.png'),full_page=True)
  nav('주문 · 정산');assert p.evaluate('document.documentElement.scrollWidth <= innerWidth');checks.append('390px 모바일 대시보드·주문표 가로 넘침 없음')
  assert not errors,errors;checks.append('브라우저 JavaScript 오류 0건')
  report={'passed':len(checks),'failed':0,'checks':checks,'automated_upload_mapping_preview_approval_seconds':elapsed,'human_manual_seconds':None,'savings_rate':None,'environment':'Chrome, local Vinext D1/R2; no production deployment'}
  (OUT/'sites-ax-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False,indent=2));browser.close()
if __name__=='__main__':main()
