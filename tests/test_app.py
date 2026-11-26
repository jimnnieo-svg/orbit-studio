import io
import hashlib
from PIL import Image,ImageDraw

BASE={'name':'치이카와 키링','category':'키링','sku':'K-1','sale_price':3000,
      'purchase_cost':1200,'inbound_shipping_unit':150,'packaging_cost':100,
      'fee_rate':3.0,'shipping_cost_estimate':0,'stock':5,
      'notes':'공장 제작 특성상 스크래치가 있습니다. 예민하신 분들은 피해주세요.'}

def product(client):
    resp=client.post('/api/products',json=BASE); assert resp.status_code==200,resp.text
    return resp.json()

def transparent_png():
    im=Image.new('RGBA',(120,100),(0,0,0,0));d=ImageDraw.Draw(im)
    d.ellipse((20,10,101,94),fill=(100,180,239,255),outline=(20,35,50,255),width=3)
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

def test_home_health(client):
    assert client.get('/').status_code==200
    h=client.get('/api/health').json()
    assert h['ok'] and not h['gpt_configured']
    assert client.get('/static/app.js').status_code==200

def test_inventory_transactions_and_cancellation(client):
    p=product(client)
    assert p['stock']==5
    assert p['estimated_profit']==1460  # 3000 - (1200+150+100) - 90 fee
    resp=client.post('/api/sales',json={'product_id':p['id'],'qty':2,'channel':'당근','discount':500,'shipping_actual':2000,'shipping_charged':2500})
    assert resp.status_code==200,resp.text
    row=resp.json()
    assert row['remaining_stock']==3
    assert row['revenue']==8000
    assert row['marketplace_fee']==165
    assert row['profit']==8000-(2*1450+2000+165)
    assert client.get('/api/products/'+str(p['id'])).json()['stock']==3
    check=client.post('/api/sales',json={'product_id':p['id'],'qty':4,'channel':'당근'})
    assert check.status_code==409 and '재고 부족' in check.text
    assert client.post(f"/api/sales/{row['id']}/cancel").status_code==200
    assert client.get(f"/api/products/{p['id']}").json()['stock']==5
    assert client.post(f"/api/sales/{row['id']}/cancel").status_code==409
    assert client.get('/api/dashboard').json()['sales']['profit']==0
    assert client.get('/api/stock/movements').status_code==200

def test_stock_audit_and_archive(client):
    p=product(client)
    assert client.post('/api/stock/adjust',json={'product_id':p['id'],'change':-6,'reason':'손실'}).status_code==400
    assert client.post('/api/stock/adjust',json={'product_id':p['id'],'change':4,'reason':'입고 4개'}).json()['stock']==9
    mov=client.get('/api/stock/movements').json()
    assert mov[0]['qty_change']==4
    assert client.delete(f"/api/products/{p['id']}").status_code==200
    assert client.get(f"/api/products/{p['id']}").status_code==404

def test_template_lock_version(client):
    original=client.get('/api/template').json()
    assert original['locked'] is False
    new=dict(original['settings']);new['title']='고정 템플릿'
    result=client.put('/api/template',json=new)
    assert result.status_code==200
    assert result.json()['version']==original['version']+1
    assert client.post('/api/template/lock').json()['locked'] is True
    new['title']='잘못 변경'
    blocked=client.put('/api/template',json=new)
    assert blocked.status_code==409
    assert client.get('/api/template').json()['settings']['title']=='고정 템플릿'
    assert client.post('/api/template/unlock').json()['locked'] is False

def test_photo_provenance_cutout_crop_poster_draft_backup(client):
    p=product(client);original=transparent_png();sha=hashlib.sha256(original).hexdigest()
    resp=client.post('/api/photos',data={'product_id':str(p['id']),'role':'item','method':'auto'},files={'file':('img.png',original,'image/png')})
    assert resp.status_code==200,resp.text
    pic=resp.json();assert pic['original_sha256']==sha
    assert pic['method']=='existing-alpha'
    assert client.get(pic['original_url']).content==original
    crop=client.post(f"/api/photos/{pic['id']}/crop",json={'x':10,'y':10,'width':100,'height':80,'method':'none'})
    assert crop.status_code==200,crop.text
    cropped=crop.json();assert cropped['original_sha256']!=sha
    assert len(client.get(f"/api/products/{p['id']}/photos").json())==2
    duplicate=client.post('/api/poster/generate',json={'product_id':p['id'],'photo_ids':[pic['id'],pic['id']]})
    assert duplicate.status_code==400
    templ=client.post('/api/template/lock').json();assert templ['locked']
    poster=client.post('/api/poster/generate',json={'product_id':p['id'],'photo_ids':[pic['id'],cropped['id']]})
    assert poster.status_code==200,poster.text
    pr=poster.json();assert not pr['draft']
    assert pr['manifest']['photos'][0]['sha256']==sha
    image=Image.open(io.BytesIO(client.get(pr['url']).content));assert image.size==(1440,1440)
    assert client.get(pic['original_url']).content==original
    draft=client.post(f"/api/products/{p['id']}/draft",json={'channel':'번개장터'}).json()
    assert draft['mode'].startswith('로컬')
    assert '스크래치' in draft['body'] and '3,000원' in draft['body']
    backup=client.get('/api/export/backup.zip')
    assert backup.status_code==200 and backup.content[:2]==b'PK'

def test_gpt_error_is_honest(client):
    resp=client.post('/api/design/chat',json={'message':'핑크 디자인 추천해 줘'})
    assert resp.status_code==503
    assert 'GPT 미연결' in resp.text
