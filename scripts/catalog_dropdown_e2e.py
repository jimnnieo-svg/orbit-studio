"""Focused dropdown acceptance on the isolated visual preview after catalog_browser_e2e."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/evidence';BASE='http://127.0.0.1:5188'
def main():
 checks=[];errors=[]
 with sync_playwright() as pw:
  browser=pw.chromium.launch(channel='chrome',headless=True)
  ctx=browser.new_context(viewport={'width':1440,'height':1000});page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(BASE+'/signin-with-chatgpt?return_to=/',timeout=90000);expect.set_options(timeout=30000)
  def state():
   r=ctx.request.get(BASE+'/api/state');assert r.ok;return r.json()
  def picker(scope,label):
   scope.get_by_role('combobox',name=label,exact=True).click()
   return scope.get_by_role('dialog',name=label+' 선택창',exact=True)
  def add(scope,label,name):
   pop=picker(scope,label);pop.get_by_role('button',name='+ 새 분류 추가',exact=True).click()
   pop.get_by_label(label+' 저장할 이름',exact=True).fill(name)
   pop.get_by_role('button',name='추가 · 선택',exact=True).click()
   expect(pop.get_by_role('button',name=name,exact=True)).to_be_visible()
   pop.get_by_role('button',name=name,exact=True).click()
  original=next(p for p in state()['products'] if p['data']['sku']=='MOOD-001')
  page.get_by_role('button',name='상품 · 옵션',exact=True).click()
  page.get_by_role('button',name=original['data']['name']+' 상세 및 수정',exact=True).click()
  dialog=page.locator('dialog.catalog-dialog[open]').first
  dialog.get_by_label('상품명',exact=True).fill('입력 유지 검증 파우치')
  for brand in ['가상 브랜드 A','가상 브랜드 B']:
   add(dialog,'대분류 브랜드',brand)
   expect(dialog.get_by_role('combobox',name='중분류 상품 종류',exact=True)).to_contain_text('미지정')
   for child in ['파우치','헤어 소품']:add(dialog,'중분류 상품 종류',child)
  expect(dialog.get_by_label('상품명',exact=True)).to_have_value('입력 유지 검증 파우치')
  cats=state()['categories'];brands=[c for c in cats if c['name'] in ['가상 브랜드 A','가상 브랜드 B']]
  assert len(brands)==2
  for b in brands:assert len([c for c in cats if c['parent_id']==b['id']])==2
  checks.append('선택창 내부에서 브랜드2개·각 중분류2개 추가, 입력 중 상품 내용 유지')
  pop=picker(dialog,'중분류 상품 종류');pop.get_by_label('중분류 상품 종류 찾기',exact=True).fill('헤어')
  expect(pop.get_by_role('button',name='파우치',exact=True)).to_have_count(0)
  pop.get_by_role('button',name='헤어 소품 이름 수정',exact=True).click();pop.get_by_label('중분류 상품 종류 저장할 이름',exact=True).fill('헤어 액세서리')
  pop.get_by_role('button',name='이름 저장',exact=True).click();expect(pop.get_by_role('button',name='헤어 액세서리',exact=True)).to_be_visible()
  pop.get_by_role('button',name='헤어 액세서리',exact=True).click()
  checks.append('선택창 검색·중분류 이름 수정·선택, 브랜드별 중분류 범위')
  pop=picker(dialog,'중분류 상품 종류');pop.get_by_role('button',name='+ 새 분류 추가',exact=True).click();pop.get_by_label('중분류 상품 종류 저장할 이름',exact=True).fill('파우치')
  pop.get_by_role('button',name='추가 · 선택',exact=True).click();expect(pop.get_by_role('alert')).to_contain_text('같은 이름')
  pop.get_by_role('button',name='취소',exact=True).click();pop.get_by_label('중분류 상품 종류 찾기',exact=True).press('Escape');expect(dialog).to_be_visible()
  checks.append('동일 브랜드 내 중복 이름 차단 / Escape는 선택창만 닫음')
  dialog.get_by_label('상품명',exact=True).fill(original['data']['name']);dialog.get_by_role('button',name='상품 저장',exact=True).click();expect(dialog).to_have_count(0)
  saved=next(p for p in state()['products'] if p['id']==original['id']);assert saved['data']['photo_ids']==original['data']['photo_ids'];assert saved['stock']==original['stock']
  checks.append('새 분류와 기존 상품 저장, 기존 사진 연결·재고 유지')
  pop=picker(page,'대분류 브랜드 검색');pop.get_by_label('대분류 브랜드 검색 찾기',exact=True).fill('가상 브랜드 B')
  pop.get_by_role('button',name='가상 브랜드 B 이름 수정',exact=True).click();pop.get_by_label('대분류 브랜드 검색 저장할 이름',exact=True).fill('가상 브랜드 B 수정')
  pop.get_by_role('button',name='이름 저장',exact=True).click();expect(pop.get_by_role('button',name='가상 브랜드 B 수정',exact=True)).to_be_visible();pop.get_by_role('button',name='가상 브랜드 B 수정',exact=True).click()
  expect(page.locator('.catalog-row')).to_have_count(1);expect(page.locator('.catalog-row')).to_contain_text('가상 브랜드 B 수정')
  pop=picker(page,'중분류 상품 종류 검색');pop.get_by_label('중분류 상품 종류 검색 찾기',exact=True).fill('액세');pop.get_by_role('button',name='헤어 액세서리',exact=True).click()
  expect(page.locator('.catalog-row')).to_have_count(1)
  checks.append('목록 필터 선택창에서 브랜드 수정·검색·선택, 즉시 목록 갱신')
  page.screenshot(path=str(OUT/'catalog-release-desktop.png'),full_page=True)
  page.set_viewport_size({'width':390,'height':844});page.get_by_role('button',name='필터 · 정렬',exact=True).click()
  pop=picker(page,'중분류 상품 종류 검색');expect(pop).to_be_visible()
  box=pop.bounding_box();assert box['x']>=0 and box['x']+box['width']<=390
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
  page.screenshot(path=str(OUT/'catalog-release-mobile-picker.png'),full_page=True);pop.get_by_label('중분류 상품 종류 검색 찾기',exact=True).press('Escape')
  page.get_by_role('button',name=original['data']['name']+' 상세 및 수정',exact=True).click();dialog=page.locator('dialog.catalog-dialog[open]').first
  pop=picker(dialog,'중분류 상품 종류');box=pop.bounding_box();assert box['x']>=0 and box['x']+box['width']<=390
  pop.get_by_label('중분류 상품 종류 찾기',exact=True).press('Escape');expect(dialog).to_be_visible()
  dialog.get_by_role('button',name='닫기',exact=True).click()
  checks.append('390px 모바일 목록·상품 편집 선택창 넘침 없음')
  page.get_by_role('link',name='로그아웃',exact=True).click();page.goto(BASE+'/signin-with-chatgpt?return_to=/');page.get_by_role('button',name='상품 · 옵션',exact=True).click()
  current=next(p for p in state()['products'] if p['id']==original['id']);assert current['data']['brand_id']==saved['data']['brand_id'];assert current['data']['type_id']==saved['data']['type_id']
  assert any(c['name']=='가상 브랜드 B 수정' for c in state()['categories'])
  page.get_by_role('button',name=original['data']['name']+' 상세 및 수정',exact=True).click();dialog=page.locator('dialog.catalog-dialog[open]').first
  expect(dialog.get_by_role('combobox',name='중분류 상품 종류',exact=True)).to_contain_text('헤어 액세서리')
  page.set_viewport_size({'width':1440,'height':1000});pop=picker(dialog,'대분류 브랜드');pop.screenshot(path=str(OUT/'catalog-release-dropdown.png'))
  checks.append('재로그인 후 생성·수정한 분류와 상품 연결 영구 보존')
  assert not errors,errors
  result={'passed_groups':len(checks),'failed':0,'checks':checks,'browser_errors':errors,'environment':'isolated local Sites D1/R2, local mock login','online':False,'physical_mobile':False}
  (OUT/'catalog-release-dropdown-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False));browser.close()
if __name__=='__main__':main()
