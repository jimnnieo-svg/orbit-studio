import io
from PIL import Image,ImageDraw
from app.db import connect

def translucent_test_png():
    im=Image.new('RGBA',(120,110),(0,0,0,0)); d=ImageDraw.Draw(im)
    d.rectangle((20,20,90,90),fill=(42,140,220,255))
    b=io.BytesIO();im.save(b,format='PNG');return b.getvalue()

def test_manual_alpha_mask_keeps_source_rgb(client):
    p=client.post('/api/products',json={'name':'수동 누끼 테스트','sale_price':1000,'stock':2}).json()
    original=translucent_test_png()
    pic=client.post('/api/photos',data={'product_id':p['id'],'method':'none'},files={'file':('original.png',original,'image/png')}).json()
    mask=Image.open(io.BytesIO(original)).convert('RGBA')
    alpha=mask.getchannel('A')
    for y in range(40,60):
        for x in range(40,60): alpha.putpixel((x,y),0)
    mask.putalpha(alpha)
    buffer=io.BytesIO(); mask.save(buffer,format='PNG')
    saved=client.post(f"/api/photos/{pic['id']}/mask",files={'file':('mask.png',buffer.getvalue(),'image/png')})
    assert saved.status_code==200,saved.text
    result=saved.json(); assert result['method']=='manual-alpha' and not result['review_required']
    assert client.get(pic['original_url']).content==original
    edited=Image.open(io.BytesIO(client.get(result['cutout_url']).content)).convert('RGBA')
    orig=Image.open(io.BytesIO(original)).convert('RGBA')
    assert edited.getpixel((30,30))==orig.getpixel((30,30))
    assert edited.getpixel((48,48))[:3]==orig.getpixel((48,48))[:3]
    assert edited.getpixel((48,48))[3]==0

def test_custom_background_is_locked_and_persistent(client):
    initial=client.get('/api/template').json()
    photo=translucent_test_png()
    uploaded=client.post('/api/template/background',files={'file':('bg.png',photo,'image/png')})
    assert uploaded.status_code==200,uploaded.text
    bg=uploaded.json()['settings']['background_path']
    assert client.get('/api/template').json()['settings']['background_path']==bg
    settings=dict(initial['settings']);settings['title']='새로운 디자인'
    assert client.put('/api/template',json=settings).json()['settings']['background_path']==bg
    assert client.post('/api/template/lock').json()['locked']
    assert client.post('/api/template/background/reset').status_code==409

def test_background_gpt_disabled_without_key(client):
    res=client.post('/api/template/background/generate',json={'description':'파스텔 핑크 체크와 리본'})
    assert res.status_code==503
    assert 'API' in res.text
