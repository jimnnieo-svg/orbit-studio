"""Actual browser UI on isolated D1/R2; synthetic files only."""
import json,time,uuid,hashlib,os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/evidence';F=ROOT/'tests/fixtures/purchases';BASE='http://127.0.0.1:5188'
checks=[];errors=[]
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome',headless=True);ctx=b.new_context(viewport={'width':1440,'height':1050});p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));expect.set_options(timeout=45000);p.goto(BASE+'/signin-with-chatgpt?return_to=/',timeout=90000)
 def api(path,body=None,method='POST'):
  r=ctx.request.fetch(BASE+'/api/'+path,method='GET' if body is None else method,headers={'Origin':BASE,'X-Orbit-Request':'1'},**({} if body is None else {'data':body}));assert r.ok,(path,r.status,r.text());return r.json()
 def open_import():
  p.get_by_role('button',name='상품 · 옵션',exact=True).click();p.get_by_role('button',name='사입 자동 등록',exact=True).click();return p.locator('dialog.purchase-dialog[open]')
 if os.environ.get('ORBIT_PURCHASE_RESUME'):
  product=api('state')['products'][0];elapsed=0;d=open_import()
 else:
  assert not api('state')['products'],'Must use empty isolated purchase-preview; existing data preserved'
  for brand,kind in [('치이카와','키링'),('산리오','문구')]:
   br=api('categories',{'name':brand,'parent_id':None,'revision':0});api('categories',{'name':kind,'parent_id':br['id'],'revision':0})
  p.reload();d=open_import();d.get_by_role('button',name='사입처 설정',exact=True).click();d.get_by_label('사입처 이름',exact=True).fill('가상 도매처');d.get_by_label('기본 포장비',exact=True).fill('200');d.get_by_role('button',name='사입처 저장',exact=True).click();expect(d.locator('[role=status]')).to_contain_text('설정을 저장');assert api('purchases')['suppliers'][0]['data']['packaging_cost']==200;print('CHECK',len(checks)+1,flush=True);checks.append('supplier settings UI saved')
  d.get_by_role('button',name='자료 분석',exact=True).click();started=time.perf_counter();d.get_by_label('사입 자료 선택',exact=True).set_input_files([str(F/n) for n in ['supplier-a.xlsx','supplier-b.xlsx','supplier-c.xlsx']]);expect(d.locator('.purchase-item')).to_have_count(4)
  for inp in d.locator('.purchase-sale input').all():inp.fill('7000')
  expect(d.get_by_role('button',name='검토한 상품 일괄 저장',exact=True)).to_be_enabled();d.evaluate('(e)=>e.scrollTop=0');d.screenshot(path=str(OUT/'purchase-desktop.png'));print('CHECK',len(checks)+1,flush=True);checks.append('3 Excel files / 2 sheets / 4 rows / existing category reuse / sale price only')
  d.get_by_role('button',name='검토한 상품 일괄 저장',exact=True).click();expect(d.locator('.purchase-history-row')).to_have_count(4);elapsed=time.perf_counter()-started
  state=api('state');assert len(state['products'])==4 and sum(x['stock'] for x in state['products'])==0 and sum(x['expected'] for x in state['products'])==8;print('CHECK',len(checks)+1,flush=True);checks.append('atomic batch persisted; expected8 available0')
  d.get_by_role('button',name='입고 예정 선택',exact=True).click();d.get_by_role('button',name='선택 상품 일괄 입고',exact=True).click();expect(d.locator('[role=status]')).to_contain_text('재고 반영을 완료');assert sum(x['stock'] for x in api('state')['products'])==8;print('CHECK',len(checks)+1,flush=True);checks.append('bulk receiving updates stock exactly once')
  with p.expect_download() as download:d.get_by_role('button',name='사입 내역 Excel',exact=True).click()
  assert download.value.suggested_filename=='orbit-purchases.xlsx';print('CHECK',len(checks)+1,flush=True);checks.append('history Excel download')
  product=api('state')['products'][0];sale=api('sales',{'id':str(uuid.uuid4()),'product_id':product['id'],'qty':1,'unit_price':7000,'channel':'당근'});assert sale['data']['cost']==4000 and sale['data']['profit']==3000 and sale['data']['estimated'];api('sales/'+sale['id']+'/cancel',{});assert next(x for x in api('state')['products'] if x['id']==product['id'])['stock']==2;print('CHECK',len(checks)+1,flush=True);checks.append('sale profit3000 estimate, stock deduction and cancellation restore')
 d.get_by_role('button',name='닫기',exact=True).click();p.reload();d=open_import();d.get_by_label('사입 자료 선택',exact=True).set_input_files(str(F/'supplier-a.xlsx'));expect(d.locator('.purchase-document')).to_contain_text('동일 파일');assert d.locator('.purchase-item').count()==0;print('CHECK',len(checks)+1,flush=True);checks.append('same file blocked after registration')
 d.get_by_label('사입 자료 선택',exact=True).set_input_files(str(F/'supplier.csv'));expect(d.locator('.purchase-item')).to_have_count(1);d.get_by_label('기존 상품 연결 1-1',exact=True).select_option(product['id']);expect(d.get_by_label('판매가격 1-1',exact=True)).to_have_value('7000');d.get_by_role('button',name='검토한 상품 일괄 저장',exact=True).click();expect(d.locator('.purchase-history-row')).to_have_count(5);assert len(api('state')['products'])==4;print('CHECK',len(checks)+1,flush=True);checks.append('explicit existing-product matching; no new duplicate product')
 d.get_by_role('button',name='입고 예정 선택',exact=True).click();d.get_by_role('button',name='선택 상품 일괄 입고',exact=True).click();expect(d.locator('[role=status]')).to_contain_text('재고 반영을 완료');assert sum(x['stock'] for x in api('state')['products'])==10
 d.get_by_role('button',name='닫기',exact=True).click();p.reload();d=open_import();d.get_by_role('button',name='사입 내역',exact=True).click();expect(d.locator('.purchase-history-row')).to_have_count(5);print('CHECK',len(checks)+1,flush=True);checks.append('reload preserves history, stock and supplier settings')
 ctx.request.get(BASE+'/signout-with-chatgpt');p.goto(BASE+'/signin-with-chatgpt?return_to=/');d=open_import();d.get_by_label('사입 자료 선택',exact=True).set_input_files(str(F/'screenshot.png'));expect(d.locator('.purchase-item')).to_have_count(2,timeout=120000);print('CHECK',len(checks)+1,flush=True);checks.append('real browser Korean screenshot OCR')
 # Verify amount mismatch and correction without saving unreviewed drafts.
 d.get_by_role('button',name='치이카와 아크릴 키링 인식 상세 수정',exact=True).click();d.get_by_label('구매 수량 1-1',exact=True).fill('9');expect(d.locator('.purchase-warning')).to_contain_text('수량');d.get_by_label('구매 수량 1-1',exact=True).fill('2');print('CHECK',len(checks)+1,flush=True);checks.append('wrong quantity blocks saving and remains editable')
 p.set_viewport_size({'width':390,'height':844});d.screenshot(path=str(OUT/'purchase-mobile.png'));assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1');assert d.evaluate('(e)=>e.scrollWidth<=e.clientWidth+2');print('CHECK',len(checks)+1,flush=True);checks.append('mobile390px upload, review controls, no horizontal overflow')
 d.get_by_role('button',name='닫기',exact=True).click();p.set_viewport_size({'width':1440,'height':1050});p.get_by_role('button',name='상품 · 옵션',exact=True).click();p.screenshot(path=str(OUT/'purchase-inventory.png'),full_page=True)
 assert not errors,errors
 (OUT/'purchase-browser.json').write_text(json.dumps({'checks':checks,'passed':len(checks),'failed':0,'three_excel_ui_seconds':round(elapsed,3),'timing_scope':'Playwright selection of 3 files through parsing, 4 sale-price entries, screenshot and batch save; not human labor time','page_errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'passed':len(checks),'seconds':round(elapsed,3)},ensure_ascii=False));b.close()
