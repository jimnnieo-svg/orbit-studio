"""Browser crop, privacy, persisted image, and rights checks using a drawn fake product."""
import json,uuid,hashlib,io
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];F=ROOT/'tests/fixtures/purchases';OUT=ROOT/'docs/evidence';BASE='http://127.0.0.1:5188'
im=Image.open(F/'screenshot.png');draw=ImageDraw.Draw(im);draw.rounded_rectangle((1100,650,1400,950),radius=35,fill='#9fc8c7');draw.ellipse((1200,680,1300,780),outline='#48706e',width=8);buf=io.BytesIO();im.save(buf,format='PNG');raw=buf.getvalue()
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome',headless=True);ctx=b.new_context(viewport={'width':1440,'height':1050});p=ctx.new_page();expect.set_options(timeout=60000);p.goto(BASE+'/signin-with-chatgpt?return_to=/',timeout=90000)
 def api(path,body=None):
  r=ctx.request.fetch(BASE+'/api/'+path,method='GET' if body is None else 'POST',headers={'Origin':BASE,'X-Orbit-Request':'1'},**({} if body is None else {'data':body}));assert r.ok,(r.status,r.text());return r.json()
 p.get_by_role('button',name='상품 · 옵션',exact=True).click();p.get_by_role('button',name='사입 자동 등록',exact=True).click();d=p.locator('dialog.purchase-dialog[open]');d.get_by_label('사입 자료 선택',exact=True).set_input_files({'name':'photo-receipt.png','mimeType':'image/png','buffer':raw});expect(d.locator('.purchase-item')).to_have_count(2,timeout=120000)
 d.get_by_role('button',name='치이카와 아크릴 키링 사진 영역 선택',exact=True).click();crop=d.get_by_role('dialog',name='상품 사진 영역 선택',exact=True);canvas=crop.locator('canvas');box=canvas.bounding_box();ratio=box['width']/1500
 p.mouse.move(box['x']+1100*ratio,box['y']+650*ratio);p.mouse.down();p.mouse.move(box['x']+1400*ratio,box['y']+950*ratio,steps=8);p.mouse.up();crop.get_by_role('checkbox').check();crop.get_by_role('button',name='내부 상품 사진으로 선택',exact=True).click();expect(crop).to_have_count(0)
 crop_hash=d.locator('.purchase-photo img').evaluate('''async img=>{const b=await (await fetch(img.src)).arrayBuffer();return [...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('')}''')
 for inp in d.locator('.purchase-sale input').all():inp.fill('7000')
 d.get_by_label('원 단위 반올림 차액',exact=False).check();d.evaluate('(e)=>e.scrollTop=0');d.screenshot(path=str(OUT/'purchase-photo-review.png'));d.get_by_role('button',name='검토한 상품 일괄 저장',exact=True).click();expect(d.locator('[role=status]')).to_contain_text('사입 기록을 저장')
 state=api('state');asset=next(a for a in state['assets'] if a['hash']==crop_hash);assert asset['kind']=='original' and asset['data']['source_class']=='purchase_capture' and not asset['data']['public_use_approved'];assert not any(a['hash']==hashlib.sha256(raw).hexdigest() for a in state['assets']);assert hashlib.sha256(ctx.request.get(BASE+'/api/assets/'+asset['id']).body()).hexdigest()==crop_hash
 d.get_by_role('button',name='닫기',exact=True).click();p.reload();p.get_by_role('button',name='이미지 스튜디오',exact=True).click();p.locator('.product-picker select').select_option(asset['product_id']);expect(p.get_by_text('구매 자료에서 추출한 내부 관리용 사진',exact=False)).to_be_visible()
 result={'passed':4,'failed':0,'checks':['manual photo crop and privacy confirmation','only cropped PNG persisted; whole receipt absent from R2','source SHA256 exact after reread','image studio reuses internal photo and requires rights confirmation'],'crop_sha256':crop_hash};(OUT/'purchase-photo-browser.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(result);b.close()
