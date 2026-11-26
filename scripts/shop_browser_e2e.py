"""Synthetic-only customer/seller flow on isolated loopback Sites preview."""
import hashlib,io,json,sys,time
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.order_files import read_table
BASE='http://127.0.0.1:5187'; OUT=ROOT/'docs/evidence'
def main():
 checks=[];errors=[];expect.set_options(timeout=30000)
 with sync_playwright() as pw:
  browser=pw.chromium.launch(channel='chrome',headless=True)
  admin=browser.new_context(viewport={'width':1440,'height':1000});seller=admin.new_page();seller.on('pageerror',lambda e:errors.append(str(e)));seller.goto(BASE+'/signin-with-chatgpt?return_to=/',wait_until='domcontentloaded',timeout=60000);expect(seller.get_by_role('heading',name='업무 대시보드',exact=True)).to_be_visible()
  def api(path,body=None,method='POST',context=admin):
   r=context.request.fetch(BASE+'/api/'+path,method='GET' if body is None else method,headers={'Origin':BASE,'X-Orbit-Request':'1'},**({} if body is None else {'data':body}));assert r.ok,(path,r.status,r.text());return r.json()
  if '--reconnect' in sys.argv:
   state=api('state');orders=api('shop/admin/orders');assert len(orders)==2 and {o['status'] for o in orders}=={'returned','cancelled'};assert all(p['stock']==5 for p in state['products']);assert len(state['assets'])==6
   for a in state['assets']:
    if a['kind']=='original':assert hashlib.sha256(admin.request.get(BASE+'/api/assets/'+a['id']).body()).hexdigest()==a['hash']
   seller.get_by_role('button',name='고객 주문 · 배송',exact=True).click();expect(seller.get_by_role('button',name=orders[0]['id'][:8],exact=True)).to_be_visible();seller.get_by_role('button',name=orders[0]['id'][:8],exact=True).click();seller.screenshot(path=str(OUT/'order-intake-seller.png'),full_page=True);seller.set_viewport_size({'width':390,'height':844});assert seller.evaluate('document.documentElement.scrollWidth<=innerWidth');seller.screenshot(path=str(OUT/'order-intake-mobile-seller.png'),full_page=True)
   customer=admin.new_page();customer.set_viewport_size({'width':1440,'height':1000});customer.goto(BASE+'/shop');expect(customer.locator('.shop-card')).to_have_count(2);customer.wait_for_function("[...document.querySelectorAll('.shop-card img')].length===2 && [...document.querySelectorAll('.shop-card img')].every(i=>i.complete&&i.naturalWidth>0)");customer.screenshot(path=str(OUT/'order-intake-storefront.png'),full_page=True);customer.set_viewport_size({'width':390,'height':844});assert customer.evaluate('document.documentElement.scrollWidth<=innerWidth');customer.screenshot(path=str(OUT/'order-intake-mobile-storefront.png'),full_page=True)
   customer.set_viewport_size({'width':1440,'height':1000})
   for button in customer.get_by_role('button',name='장바구니 담기',exact=True).all():button.click()
   for label,value in {'수령인 (가상)':'가상 고객','연락처 (가상)':'010-0000-0000','우편번호':'00000','주소 (가상)':'가상시 테스트로 123'}.items():customer.get_by_label(label,exact=True).fill(value)
   customer.get_by_role('button',name='최종 주문 확인',exact=True).click();expect(customer.get_by_role('heading',name='주문 내용 확인')).to_be_visible();customer.screenshot(path=str(OUT/'order-intake-review.png'),full_page=True)
   report=json.loads((OUT/'order-intake-browser-results.json').read_text(encoding='utf-8'));entry='서버 종료·재시작 후 새 로그인: 주문2·사진6·원본 해시·취소/반품·재고 보존'
   if entry not in report['checks']:report['checks'].append(entry)
   report['passed']=len(report['checks']);(OUT/'order-intake-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False));browser.close();return
  assert not api('state')['products'],'Requires empty isolated preview; do not modify existing data'
  products=[]
  for name,sku,option,color in [('가상 블루 파우치','SHOP-BLUE','블루','#9fb8d5'),('가상 핑크 파우치','SHOP-PINK','핑크','#dfb2c2')]:
   p=api('products',{'name':name,'sku':sku,'options':option,'stock':5,'sale_price':3000,'purchase_cost':1200,'inbound_shipping_unit':150,'packaging_cost':100,'fee_bps':300,'condition':'가상 새 상품','delivery_terms':'가상 택배 또는 방문 수령'})
   products.append(p)
  seller.get_by_role('button',name='브랜드 디자인',exact=True).click();seller.get_by_role('button',name='디자인 저장',exact=True).click();seller.get_by_role('button',name='확정 · 잠금',exact=True).click();expect(seller.get_by_role('button',name='잠금 해제')).to_be_visible()
  for p,color in zip(products,['#9fb8d5','#dfb2c2']):
   seller.get_by_role('button',name='이미지 스튜디오',exact=True).click();seller.get_by_label('작업할 상품').select_option(p['id'])
   img=Image.new('RGB',(420,500),'white');ImageDraw.Draw(img).rounded_rectangle((70,110,350,380),radius=38,fill=color);buf=io.BytesIO();img.save(buf,format='PNG');original=buf.getvalue()
   seller.get_by_label('원본 사진 업로드').set_input_files({'name':p['data']['sku']+'.png','mimeType':'image/png','buffer':original});seller.get_by_role('button',name='단색 배경 자동 제거').click();seller.get_by_role('button',name='검수 완료 · 보정본 저장').click();expect(seller.get_by_role('button',name='판매 이미지 제작')).to_be_enabled();seller.get_by_role('button',name='판매 이미지 제작').click();expect(seller.get_by_alt_text('완성 판매 이미지')).to_be_visible()
   source=next(a for a in api('state')['assets'] if a['product_id']==p['id'] and a['kind']=='original');assert source['hash']==hashlib.sha256(original).hexdigest();assert admin.request.get(BASE+'/api/assets/'+source['id']).body()==original
  checks.append('상품2개·원본 업로드·마스크 검수·잠긴 템플릿 판매 이미지·SHA-256 보존')
  seller.get_by_role('button',name='고객 주문 · 배송',exact=True).click();seller.get_by_text('판매 페이지 상품 연결',exact=True).click()
  for p in products:
   select=seller.get_by_label(p['data']['name']+' 판매 사진');asset=next(a for a in api('state')['assets'] if a['product_id']==p['id'] and a['kind']=='render');select.select_option(asset['id']);form=select.locator('..');form.get_by_role('checkbox').check();form.get_by_role('button',name='연결 저장',exact=True).click();expect(seller.locator('#customer-order-notice')).not_to_have_text('처리 중입니다…')
  checks.append('기존 상품·옵션·가격·완성 사진을 판매 페이지에 연결')
  customer=browser.new_context(viewport={'width':1440,'height':1000});page=customer.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(BASE+'/shop');expect(page.locator('.shop-card')).to_have_count(2);assert customer.request.get(BASE+'/api/state').status==401
  page.wait_for_function("[...document.querySelectorAll('.shop-card img')].every(i=>i.complete&&i.naturalWidth>0)");page.screenshot(path=str(OUT/'order-intake-storefront.png'),full_page=True)
  page.get_by_role('link',name='로그인',exact=True).click();expect(page.locator('.shop-card')).to_have_count(2)
  page.get_by_role('button',name='상세 · 옵션 선택').first.click();expect(page.get_by_label('상품 옵션')).to_be_visible();page.get_by_role('button',name='상세 닫기').click()
  for button in page.get_by_role('button',name='장바구니 담기',exact=True).all():button.click()
  for label,value in {'수령인 (가상)':'가상 고객','연락처 (가상)':'010-0000-0000','우편번호':'00000','주소 (가상)':'가상시 테스트로 123'}.items():page.get_by_label(label,exact=True).fill(value)
  page.get_by_role('button',name='최종 주문 확인',exact=True).click();expect(page.get_by_role('heading',name='주문 내용 확인')).to_be_visible();page.screenshot(path=str(OUT/'order-intake-review.png'),full_page=True)
  page.get_by_role('button',name='가상 주문 접수',exact=True).click();expect(page.get_by_role('status')).to_contain_text('주문 접수 완료');order=api('shop/admin/orders')[0];assert len(order['lines'])==2;assert all(p['stock']==5 for p in api('state')['products']);assert len(api('state')['sales'])==0
  checks.append('고객 상세·옵션·장바구니·배송 정보·최종 확인·두 상품 가상 접수 / 결제 전 판매0')
  expect(seller.get_by_role('button',name=order['id'][:8],exact=True)).to_be_visible(timeout=30000);seller.get_by_role('button',name=order['id'][:8],exact=True).click()
  checks.append('판매자 15초 자동 갱신으로 신규 주문 표시 / 복사·Excel 업로드 불필요')
  def transition(action,title):
   seller.get_by_label('주문 처리 작업',exact=True).select_option(action);seller.get_by_role('button',name='선택 처리 적용',exact=True).click();expect(seller.get_by_role('heading',name='주문 처리 · '+title,exact=True)).to_be_visible()
  seller.get_by_label('결제 확인 근거',exact=True).fill('SIM-BROWSER-PAID');seller.get_by_label('발송 배송비',exact=True).fill('3000');seller.get_by_role('checkbox',name='판매자가 결제 내역을 직접 확인했습니다').check();transition('confirm_payment','결제 확인');assert all(p['stock']==4 for p in api('state')['products']);summary=api('shop/admin/summary');assert summary['revenue']==9000 and summary['profit']==2920 and summary['expected_settlement']==8820
  checks.append('판매자 수동 결제 확인 / 재고5→4씩 / 매출9,000·예상정산8,820·이익2,920원')
  transition('prepare','배송 준비')
  with seller.expect_download() as event:seller.get_by_role('button',name='배송 Excel 다운로드',exact=True).click()
  dl=event.value;table=read_table('shipping.xlsx',Path(dl.path()).read_bytes());assert len(table.rows)==2 if hasattr(table,'rows') else len(table[1])==2;dl.delete()
  checks.append('배송 준비 목록과 배송 Excel 다운로드')
  seller.get_by_label('택배사',exact=True).fill('가상택배');seller.get_by_label('운송장 번호',exact=True).fill('SIM-12345');transition('ship','발송 완료');transition('complete','거래 완료');seller.get_by_label('실제 입금액',exact=True).fill('8700');transition('settle','거래 완료');assert api('shop/admin/summary')['actual_profit']==2800
  page.get_by_role('button',name='내 주문 확인',exact=True).click();expect(page.get_by_text('가상택배 · SIM-12345',exact=True)).to_be_visible();seller.screenshot(path=str(OUT/'order-intake-seller.png'),full_page=True)
  checks.append('운송장 저장·거래 완료·실입금8,700원 분리 / 고객 자신의 배송 상태 확인')
  transition('return','반품');assert all(p['stock']==5 for p in api('state')['products']);assert api('shop/admin/summary')['revenue']==0
  checks.append('반품 수령 후 재고4→5씩 복구 / 취소 매출 제외')
  # A second synthetic order verifies paid cancellation separately.
  body={'request_key':__import__('uuid').uuid4().__str__(),'items':[{'product_id':products[0]['id'],'qty':1,'unit_price':3000}],'shipping_method':'pickup','delivery':{'name':'가상 고객','phone':'010-0000-0000','postal':'00000','address':'가상시 테스트로 123'}}
  cancelled=api('shop/orders',body,context=customer);cancelled=api('shop/admin/orders/'+cancelled['id'],{'version':cancelled['version'],'action':'confirm_payment','confirmed':True,'reference':'SIM-CANCEL'});api('shop/admin/orders/'+cancelled['id'],{'version':cancelled['version'],'action':'cancel'});assert all(p['stock']==5 for p in api('state')['products'])
  checks.append('별도 가상 주문 결제 확인 후 취소 / 재고 정확히 복원')
  for tab,name in [(page,'storefront'),(seller,'seller')]:
   tab.set_viewport_size({'width':390,'height':844});assert tab.evaluate('document.documentElement.scrollWidth<=innerWidth');tab.screenshot(path=str(OUT/f'order-intake-mobile-{name}.png'),full_page=True)
  checks.append('PC 1440px·모바일390px 고객/판매자 화면 overflow 없음')
  page.reload();page.get_by_role('button',name='내 주문 확인',exact=True).click();expect(page.get_by_text('취소',exact=True)).to_be_visible();assert len(api('shop/admin/orders'))==2 and len(api('state')['assets'])==6
  checks.append('재접속 후 주문2·사진6·취소/반품·재고 보존')
  assert not errors,errors
  report={'passed':len(checks),'failed':0,'checks':checks,'browser_errors':errors,'environment':'isolated local Sites D1/R2 with loopback mock identity','physical_phone':False,'published':False,'manual_time_seconds':None,'savings_rate':None}
  (OUT/'order-intake-browser-results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False));browser.close()
if __name__=='__main__':main()
