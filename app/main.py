"""ORBIT STUDIO — local-first one-person seller assistant.
Start: python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
"""
import base64
import io
import json
import mimetypes
import os
import re
import shutil
import sqlite3
import uuid
import zipfile
from datetime import date, datetime
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .db import ROOT, DEFAULT_TEMPLATE, connect, data_root, db_path, get_template, init_db, now, path_for, rows
from .calc import estimated_unit, sale_financials
from .images import THEMES, crop_photo, make_cutout, open_image, render_poster, save_original

from .config import load_env
load_env()

from . import storage
from .auth import AccessControl, router as auth_router, validate_config, cloud

@asynccontextmanager
async def lifespan(app):
    validate_config()
    init_db()
    from .ax_db import init_ax_db
    from .ax_auth import validate_users
    validate_users()
    init_ax_db()
    yield

app = FastAPI(lifespan=lifespan, title='ORBIT STUDIO', description='Original-preserving listing, stock, sales and profit automation', version='0.2.0')
app.add_middleware(AccessControl)
app.include_router(auth_router)
from .ax import router as ax_router
app.include_router(ax_router)
app.mount('/static', StaticFiles(directory=str(ROOT/'web')), name='static')

class ProductIn(BaseModel):
    name: str = Field(min_length=1,max_length=140)
    category: str = Field(default='',max_length=80)
    sku: str = Field(default='',max_length=80)
    sale_price: int = Field(default=0,ge=0,le=100_000_000)
    purchase_cost: int = Field(default=0,ge=0,le=100_000_000)
    inbound_shipping_unit: int = Field(default=0,ge=0,le=100_000_000)
    packaging_cost: int = Field(default=0,ge=0,le=100_000_000)
    fee_rate: float = Field(default=0,ge=0,le=100)
    shipping_cost_estimate: int = Field(default=0,ge=0,le=100_000_000)
    shipping_charged_estimate: int = Field(default=0,ge=0,le=100_000_000)
    stock: int = Field(default=0,ge=0,le=10_000_000)
    low_stock_threshold: int = Field(default=3,ge=0,le=100_000)
    notes: str = Field(default='',max_length=2400)
    options: str = Field(default='',max_length=1000)
    condition: str = Field(default='',max_length=1000)
    measurements: str = Field(default='',max_length=500)
    delivery_terms: str = Field(default='',max_length=1000)

class ProductEdit(BaseModel):
    name: str = Field(min_length=1,max_length=140)
    category: str = Field(default='',max_length=80)
    sku: str = Field(default='',max_length=80)
    sale_price: int = Field(default=0,ge=0,le=100_000_000)
    purchase_cost: int = Field(default=0,ge=0,le=100_000_000)
    inbound_shipping_unit: int = Field(default=0,ge=0,le=100_000_000)
    packaging_cost: int = Field(default=0,ge=0,le=100_000_000)
    fee_rate: float = Field(default=0,ge=0,le=100)
    shipping_cost_estimate: int = Field(default=0,ge=0,le=100_000_000)
    shipping_charged_estimate: int = Field(default=0,ge=0,le=100_000_000)
    low_stock_threshold: int = Field(default=3,ge=0,le=100_000)
    notes: str = Field(default='',max_length=2400)
    options: str = Field(default='',max_length=1000)
    condition: str = Field(default='',max_length=1000)
    measurements: str = Field(default='',max_length=500)
    delivery_terms: str = Field(default='',max_length=1000)

class TemplateChange(BaseModel):
    name: str = Field(min_length=1,max_length=120)
    preset: Literal['pink','cream','lavender','sky','mint'] = 'pink'
    title: str = Field(default='귀여운 소품 모음',max_length=90)
    subtitle: str = Field(default='번호로 선택할 수 있어요 ♡',max_length=120)
    layout: str = Field(default='auto',max_length=60)
    decorations: bool = True

class BackgroundPrompt(BaseModel):
    description: str = Field(min_length=5,max_length=700)

class DesignChat(BaseModel):
    message: str = Field(min_length=1,max_length=2000)
    history: list[dict] = Field(default_factory=list,max_length=15)

class DraftRequest(BaseModel):
    use_ai: bool = False
    channel: Literal['당근','번개장터','네이버 스마트스토어','기타'] = '당근'
    extra_notes: str = Field(default='',max_length=1000)

class DraftEdit(BaseModel):
    channel: str = Field(default='당근',max_length=30)
    title: str = Field(min_length=1,max_length=140)
    body: str = Field(min_length=1,max_length=8000)

class StockAdjust(BaseModel):
    product_id: int = Field(ge=1)
    change: int = Field(ge=-999_999,le=999_999)
    reason: str = Field(min_length=2,max_length=180)

class SaleRequest(BaseModel):
    product_id: int = Field(ge=1)
    qty: int = Field(ge=1,le=99_999)
    channel: str = Field(default='당근',max_length=40)
    unit_price: int | None = Field(default=None,ge=0)
    discount: int = Field(default=0,ge=0)
    shipping_actual: int = Field(default=0,ge=0)
    shipping_charged: int = Field(default=0,ge=0)

class CropRequest(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=5)
    height: int = Field(gt=5)
    method: Literal['none','auto','grabcut','rembg'] = 'auto'

class PosterRequest(BaseModel):
    product_id: int = Field(ge=1)
    photo_ids: list[int] = Field(min_length=1,max_length=20)
    comparison_photo_id: int | None = None
    layout_override: str | None = None


def needed_product(con, product_id):
    row=con.execute('SELECT * FROM products WHERE id=? AND active=1', (product_id,)).fetchone()
    if not row:
        raise HTTPException(404,'상품을 찾을 수 없습니다.')
    return dict(row)


def enrich(p):
    e = estimated_unit(p)
    p.update(estimated_profit=e['profit'], estimated_margin_pct=e['margin_pct'], estimated_revenue=e['revenue'])
    return p


def needed_photo(con, photo_id):
    row=con.execute('SELECT * FROM photos WHERE id=?',(photo_id,)).fetchone()
    if not row: raise HTTPException(404,'사진을 찾을 수 없습니다.')
    return dict(row)


def mediaurl(relative):
    return '/media/'+str(relative).replace('\\','/') if relative else None


def verified_source(photo):
    try:
        return storage.verify_original(photo)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def photo_view(row):
    p=dict(row)
    p['original_url'] = mediaurl(p['original_path'])
    p['cutout_url'] = mediaurl(p.get('cutout_path'))
    p['review_required']=bool(p['review_required'])
    return p

@app.get('/healthz')
def healthz():
    with connect() as con:
        con.execute('SELECT 1').fetchone()
    return {'ok': True}

@app.get('/login')
def login_page():
    return FileResponse(ROOT/'web'/'login.html')

@app.get('/')
def home():
    return FileResponse(ROOT/'web'/'index.html')

@app.get('/media/{bucket}/{filename}')
def media(bucket: str, filename: str):
    if bucket not in ('originals','cutouts','renders') or not re.fullmatch(r'[\w.\-]+',filename):
        raise HTTPException(404,'파일이 없습니다.')
    if storage.enabled():
        return FileResponse(storage.local_file(f'{bucket}/{filename}'))
    path = data_root() / bucket / filename
    if not path.is_file(): raise HTTPException(404,'파일이 없습니다.')
    return FileResponse(path)

@app.get('/api/health')
def health():
    try:
        import rembg
        background='rembg + GrabCut'
    except ImportError:
        background='GrabCut (rembg 미설치)'
    return {'ok':True,'app_version':'0.2.0','gpt_configured':bool(os.getenv('OPENAI_API_KEY')),
            'model':os.getenv('OPENAI_MODEL','gpt-5.4-mini'), 'cutout_engine':background,
            'privacy':'비공개 클라우드 저장소 사용' if cloud() else '사용자 PC에 저장 (선택한 GPT 요청만 외부 전송)'}

@app.get('/api/template')
def template(): return get_template()

@app.put('/api/template')
def update_template(body: TemplateChange):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT locked,version FROM template WHERE id=1').fetchone()
        if row['locked']:
            con.rollback(); raise HTTPException(409,'템플릿이 잠겨 있어요. 명시적으로 잠금 해제한 뒤 수정할 수 있습니다.')
        settings=body.model_dump()
        prev=json.loads(con.execute('SELECT settings FROM template WHERE id=1').fetchone()[0])
        if prev.get('background_path'): settings['background_path']=prev['background_path']
        con.execute('UPDATE template SET settings=?, version=?, updated_at=? WHERE id=1',
            (json.dumps(settings,ensure_ascii=False),row['version']+1,now()))
        con.commit()
    return get_template()

@app.post('/api/template/background')
async def add_template_background(file: UploadFile=File(...)):
    """Import a decorative-only background. It is never regenerated per product."""
    with connect() as con:
        locked=con.execute('SELECT locked FROM template WHERE id=1').fetchone()[0]
    if locked:
        raise HTTPException(409,'디자인 잠금을 먼저 명시적으로 해제해야 합니다.')
    raw=await file.read()
    try: rel,digest=save_original(raw,file.filename or 'background.png')
    except ValueError as exc: raise HTTPException(400,str(exc))
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT settings,version,locked FROM template WHERE id=1').fetchone()
        if row['locked']:
            con.rollback(); raise HTTPException(409,'템플릿 잠금 중에는 배경을 바꿀 수 없습니다.')
        obj=json.loads(row['settings']);obj['background_path']=rel
        con.execute('UPDATE template SET settings=?,version=?,updated_at=? WHERE id=1',
            (json.dumps(obj,ensure_ascii=False),row['version']+1,now()))
        con.commit()
    return {**get_template(),'background_url':mediaurl(rel),'sha256':digest}

@app.post('/api/template/background/generate')
def gpt_generate_template_background(body:BackgroundPrompt):
    """Generate *only* the one-time decorative template background; never a product."""
    if not os.getenv('OPENAI_API_KEY'):
        raise HTTPException(503,'디자인 배경 생성에는 별도의 OpenAI API 키가 필요해요.')
    with connect() as con:
        row=con.execute('SELECT locked,version,settings FROM template WHERE id=1').fetchone()
        if row['locked']:
            raise HTTPException(409,'디자인 잠금을 해제한 뒤 새 배경을 생성할 수 있어요.')
        preset=json.loads(row['settings']).get('preset','pink')
    image_prompt=(
        'Create a sophisticated yet adorable square, repeatable decorative background '
        'for a Korean kawaii accessories shop product listing template. '
        'Only background design, with very light pastel checkered texture, delicate hearts, '
        'ribbons, sparkles, small corner ornamentation and plenty of generous EMPTY space. '
        'No text, no numbers, no price, no logos, no watermark, no products, no recognizable '
        'copyrighted characters, no merchandise illustrations. Every object for sale will '
        'be composited later using unmodified photos; this image MUST contain NO merchandise. '
        f'Palette preset: {preset}. Seller design request: {body.description}. '
        'High visual polish, clean ecommerce template, subtle pastel colors, 1:1 ratio.'
    )
    try:
        from openai import OpenAI
        response=OpenAI(api_key=os.getenv('OPENAI_API_KEY')).images.generate(
            model=os.getenv('OPENAI_IMAGE_MODEL','gpt-image-2.6-flare'),
            prompt=image_prompt, n=1, size='1024x1024')
        encoded=response.data[0].b64_json
        if not encoded: raise ValueError('빈 이미지 결과')
        raw=base64.b64decode(encoded)
        relative,digest=save_original(raw,'gpt-background.png')
    except Exception as exc:
        raise HTTPException(502,'GPT 배경 이미지 생성에 실패했어요. API 키·모델 접근 권한·사용료를 확인해 주세요. '+str(exc)[:120]) from exc
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT locked,version,settings FROM template WHERE id=1').fetchone()
        if row['locked']:
            con.rollback(); raise HTTPException(409,'배경 생성 중 디자인이 잠겼어요. 생성한 배경은 템플릿에 적용하지 않았습니다.')
        settings=json.loads(row['settings']);settings['background_path']=relative
        con.execute('UPDATE template SET settings=?,version=?,updated_at=? WHERE id=1',
                    (json.dumps(settings,ensure_ascii=False),row['version']+1,now()))
        con.commit()
    return {**get_template(),'generated_by':'OpenAI image API','sha256':digest}

@app.post('/api/template/background/reset')
def remove_template_background():
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT settings,version,locked FROM template WHERE id=1').fetchone()
        if row['locked']:
            con.rollback(); raise HTTPException(409,'템플릿 잠금 중에는 배경을 바꿀 수 없습니다.')
        obj=json.loads(row['settings']);obj.pop('background_path',None)
        con.execute('UPDATE template SET settings=?,version=?,updated_at=? WHERE id=1',
            (json.dumps(obj,ensure_ascii=False),row['version']+1,now()))
        con.commit()
    return get_template()

@app.post('/api/template/lock')
def lock_template():
    with connect() as con:
        con.execute('UPDATE template SET locked=1,locked_at=?,updated_at=? WHERE id=1',(now(),now()))
    return get_template()

@app.post('/api/template/unlock')
def unlock_template():
    with connect() as con:
        con.execute('UPDATE template SET locked=0,locked_at=NULL,updated_at=? WHERE id=1',(now(),))
    return get_template()

@app.get('/api/design/messages')
def design_messages():
    with connect() as con:
        result=rows(con.execute('SELECT * FROM design_messages ORDER BY id DESC LIMIT 80'))
    return list(reversed(result))

@app.post('/api/design/chat')
def design_chat(req: DesignChat):
    if not os.getenv('OPENAI_API_KEY'):
        raise HTTPException(503,'GPT 미연결: PC에서 .env의 OPENAI_API_KEY를 설정한 뒤 재실행하세요. 디자인 선택과 판매 관리는 지금도 작동합니다.')
    try:
        from openai import OpenAI
        prompt=('당신은 소규모 소품샵의 친절하고 섬세한 한국어 편집 디자이너입니다. '
            '사용자가 디자인을 처음 확정하도록 색상, 레이아웃, 제목을 제안하세요. '
            '원본 상품 사진의 캐릭터·무늬·색상 변경 절대 금지. 임의 크기 수치, 사실 확인 안 된 가격, 재고 생성 금지. '
            '다음 JSON만 반환하세요: {"reply":"설명", "preset":"pink|cream|lavender|sky|mint 또는 빈 문자열", "title":"추천 제목 또는 빈 문자열", "layout":"auto 혹은 4,5 같은 배치 또는 빈 문자열"}. '
            '사용자가 디자인을 잠근 상태라면 수정을 수행하지 않고 제안만 합니다.')
        historic = '\n'.join(f"{x.get('role','user')}: {str(x.get('text',''))[:900]}" for x in req.history[-8:])
        result=OpenAI(api_key=os.getenv('OPENAI_API_KEY')).responses.create(
            model=os.getenv('OPENAI_MODEL','gpt-5.4-mini'), instructions=prompt,
            input=f"현재 템플릿: {json.dumps(get_template(),ensure_ascii=False)}\n이전 대화:\n{historic}\n사용자: {req.message}")
        raw = result.output_text.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
        try: out = json.loads(raw)
        except json.JSONDecodeError: out={'reply':result.output_text,'preset':'','title':'','layout':''}
        reply=str(out.get('reply',''))
        with connect() as con:
            con.execute('INSERT INTO design_messages(role,text,created_at) VALUES(?,?,?)',('user',req.message,now()))
            con.execute('INSERT INTO design_messages(role,text,created_at) VALUES(?,?,?)',('assistant',reply,now()))
        return {'reply':reply,'suggestion': {
            'preset':out.get('preset','') if out.get('preset','') in THEMES else '',
            'title':str(out.get('title',''))[:80],
            'layout':str(out.get('layout',''))[:20]}}
    except Exception as exc:
        raise HTTPException(502,'GPT 요청에 실패했어요. API 키·요금·모델 설정을 확인해 주세요. 세부 오류: '+str(exc)[:160]) from exc

@app.get('/api/products')
def products():
    with connect() as con:
        out=rows(con.execute('SELECT * FROM products WHERE active=1 ORDER BY updated_at DESC'))
        counts={r['product_id']:r['n'] for r in con.execute("SELECT product_id, COUNT(*) n FROM photos GROUP BY product_id")}
    for p in out:
        enrich(p)
        p['photos_count']=counts.get(p['id'],0)
    return out

@app.post('/api/products')
def add_product(body: ProductIn):
    values=body.model_dump()
    ts=now()
    columns=list(values)
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        cur=con.execute(f"INSERT INTO products ({','.join(columns)},created_at,updated_at) VALUES ({','.join(['?']*len(columns))},?,?)",[values[k] for k in columns]+[ts,ts])
        pid=cur.lastrowid
        if values['stock']:
            con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,created_at) VALUES(?,?,?,?)', (pid,values['stock'],'초기 등록',ts))
        con.commit()
    return get_product(pid)

@app.get('/api/products/{product_id}')
def get_product(product_id: int):
    with connect() as con: p=needed_product(con,product_id)
    return enrich(p)

@app.put('/api/products/{product_id}')
def edit_product(product_id: int, body: ProductEdit):
    values=body.model_dump(); ts=now()
    with connect() as con:
        needed_product(con,product_id)
        columns=list(values)
        con.execute(f"UPDATE products SET {','.join(f'{k}=?' for k in columns)},updated_at=? WHERE id=?", [values[k] for k in columns]+[ts,product_id])
    return get_product(product_id)

@app.delete('/api/products/{product_id}')
def archive_product(product_id: int):
    with connect() as con:
        needed_product(con,product_id)
        con.execute('UPDATE products SET active=0,updated_at=? WHERE id=?',(now(),product_id))
    return {'ok':True,'archived':True}

@app.post('/api/stock/adjust')
def stock_adjust(body: StockAdjust):
    if body.change==0: raise HTTPException(400,'변경 수량은 0일 수 없어요.')
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        p=needed_product(con,body.product_id)
        if p['stock']+body.change<0:
            con.rollback(); raise HTTPException(400,'재고가 음수가 될 수 없습니다.')
        con.execute('UPDATE products SET stock=stock+?,updated_at=? WHERE id=?',(body.change,now(),body.product_id))
        con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,created_at) VALUES(?,?,?,?)',(body.product_id,body.change,body.reason,now()))
        con.commit()
    return get_product(body.product_id)

@app.get('/api/stock/movements')
def stock_moves(product_id: int | None=None):
    with connect() as con:
        if product_id:
            return rows(con.execute('SELECT * FROM stock_movements WHERE product_id=? ORDER BY id DESC LIMIT 100',(product_id,)))
        return rows(con.execute('SELECT m.*,p.name product_name FROM stock_movements m JOIN products p ON p.id=m.product_id ORDER BY m.id DESC LIMIT 100'))

@app.post('/api/photos')
async def upload_photo(product_id: int = Form(...), role: str = Form('item'), method: str = Form('auto'), file: UploadFile = File(...)):
    if role not in ('item','comparison'): raise HTTPException(400,'잘못된 사진 역할이에요.')
    if method not in ('none','auto','grabcut','rembg'): raise HTTPException(400,'잘못된 누끼 방식이에요.')
    with connect() as con: needed_product(con,product_id)
    data=await file.read(15 * 1024 * 1024 + 1)
    try:
        orig,digest=save_original(data,file.filename or '')
        cut,used,review=await run_in_threadpool(make_cutout,data_root()/orig,method)
    except (ValueError, OSError) as e:
        raise HTTPException(400,str(e))
    with connect() as con:
        sort_order=con.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM photos WHERE product_id=?',(product_id,)).fetchone()[0]
        cur=con.execute('''INSERT INTO photos(product_id,role,original_path,original_sha256,cutout_path,method,review_required,sort_order,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)''',(product_id,role,orig,digest,cut,used,int(review),sort_order,now()))
        rec=dict(con.execute('SELECT * FROM photos WHERE id=?',(cur.lastrowid,)).fetchone())
    return photo_view(rec)

@app.get('/api/products/{product_id}/photos')
def get_photos(product_id: int):
    with connect() as con:
        needed_product(con,product_id)
        recs=rows(con.execute('SELECT * FROM photos WHERE product_id=? ORDER BY sort_order,id',(product_id,)))
    return [photo_view(p) for p in recs]

@app.post('/api/photos/{photo_id}/crop')
def crop_uploaded_photo(photo_id:int, req:CropRequest):
    with connect() as con: photo=needed_photo(con,photo_id)
    try:
        orig, sha, cut, method, review=crop_photo(verified_source(photo),req.x,req.y,req.width,req.height,req.method)
    except ValueError as e: raise HTTPException(400,str(e))
    with connect() as con:
        sort_order=con.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM photos WHERE product_id=?',(photo['product_id'],)).fetchone()[0]
        cur=con.execute('''INSERT INTO photos(product_id,role,original_path,original_sha256,cutout_path,method,review_required,sort_order,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)''',(photo['product_id'],photo['role'],orig,sha,cut,method,int(review),sort_order,now()))
        return photo_view(dict(con.execute('SELECT * FROM photos WHERE id=?',(cur.lastrowid,)).fetchone()))

@app.post('/api/photos/{photo_id}/reprocess')
def reprocess_photo(photo_id: int, method:Literal['none','auto','grabcut','rembg']='auto'):
    with connect() as con: p=needed_photo(con,photo_id)
    try: cut, used, review=make_cutout(verified_source(p),method)
    except ValueError as e: raise HTTPException(400,str(e))
    with connect() as con:
        con.execute('UPDATE photos SET cutout_path=?, method=?,review_required=? WHERE id=?',(cut,used,int(review),photo_id))
        updated=dict(con.execute('SELECT * FROM photos WHERE id=?',(photo_id,)).fetchone())
    return photo_view(updated)

@app.post('/api/photos/{photo_id}/mask')
async def save_manual_mask(photo_id:int, file: UploadFile=File(...)):
    """Accept only manually edited alpha; reconstruct RGB from unchanged original file."""
    from PIL import Image, ImageChops
    with connect() as con: photo=needed_photo(con,photo_id)
    source_path=verified_source(photo)
    raw=await file.read()
    if len(raw)>40_000_000: raise HTTPException(413,'마스크 파일이 너무 커요.')
    try:
        with Image.open(io.BytesIO(raw)) as src:
            mask=src.convert('RGBA').getchannel('A').copy()
        original=open_image(source_path)
    except Exception as exc:
        raise HTTPException(400,'손상된 이미지 마스크입니다.') from exc
    if mask.size!=original.size:
        raise HTTPException(400,'마스크 해상도가 원본 이미지와 달라요.')
    if not mask.getbbox():
        raise HTTPException(400,'상품이 모두 투명하게 제거되어 저장하지 않았어요.')
    original_alpha=original.getchannel('A')
    combined=ImageChops.darker(mask,original_alpha)
    if not combined.getbbox():
        raise HTTPException(400,'상품이 모두 투명하여 저장하지 않았어요.')
    original.putalpha(combined)
    path=path_for('cutouts') / f'{uuid.uuid4().hex}.png'
    original.save(path)
    storage.publish(path)
    with connect() as con:
        con.execute('UPDATE photos SET cutout_path=?, method=?,review_required=0 WHERE id=?',
          (str(path.relative_to(data_root())),'manual-alpha',photo_id))
        return photo_view(dict(con.execute('SELECT * FROM photos WHERE id=?',(photo_id,)).fetchone()))

@app.post('/api/photos/{photo_id}/review')
def review_photo(photo_id: int):
    with connect() as con:
        photo=needed_photo(con, photo_id)
        verified_source(photo)
        con.execute('UPDATE photos SET review_required=0 WHERE id=?', (photo_id,))
        return photo_view(dict(con.execute('SELECT * FROM photos WHERE id=?', (photo_id,)).fetchone()))

@app.delete('/api/photos/{photo_id}')
def delete_photo(photo_id: int):
    with connect() as con:
        needed_photo(con,photo_id)
        con.execute('DELETE FROM photos WHERE id=?',(photo_id,))
    return {'ok':True}

@app.post('/api/poster/generate')
def generate_poster(req:PosterRequest):
    if len(set(req.photo_ids))!=len(req.photo_ids):
        raise HTTPException(400,'중복 사진은 사용할 수 없어요. 동일 디자인 재고는 수량으로 관리해 주세요.')
    with connect() as con:
        p=needed_product(con,req.product_id)
        photos=[needed_photo(con,i) for i in req.photo_ids]
        if any(x['product_id']!=req.product_id or x['role']!='item' for x in photos):
            raise HTTPException(400,'다른 상품 또는 비교용 사진이 섞여 있어요.')
        comparison=needed_photo(con,req.comparison_photo_id) if req.comparison_photo_id else None
        if comparison and (comparison['product_id']!=req.product_id or comparison['role']!='comparison'):
            raise HTTPException(400,'비교 사진이 다른 상품에 속해 있어요.')
    for photo in photos + ([comparison] if comparison else []):
        verified_source(photo)
    templ=get_template()
    settings=templ['settings'].copy()
    if templ['locked'] and req.layout_override and req.layout_override.strip()!=settings.get('layout','auto'):
        raise HTTPException(409,'잠긴 디자인의 배치는 변경할 수 없습니다. 디자인 설정에서 잠금을 해제해 주세요.')
    if req.layout_override:
        settings['layout']=req.layout_override.strip()[:60]
    manifest={'photos':[{'sha256':x['original_sha256'],'method':x['method'],'review_required':bool(x['review_required'])} for x in photos],
              'comparison_sha256': comparison['original_sha256'] if comparison else None,
              'template_version':templ['version'],'template_locked':templ['locked'],
              'settings':settings, 'product':{k:p.get(k,'') for k in ('name','sale_price','options','condition','measurements','delivery_terms','notes')}}
    try:
        image=render_poster(settings=settings,product=p,photo_items=photos,comparison_photo=comparison,
             draft=not templ['locked'],source_note=(p['notes'][:65] if p['notes'] else None))
    except ValueError as e: raise HTTPException(400,str(e))
    with connect() as con:
        cur=con.execute('INSERT INTO posters(product_id,path,template_version,source_manifest,created_at) VALUES(?,?,?,?,?)',
          (req.product_id,'renders/'+image.name,templ['version'],json.dumps(manifest,ensure_ascii=False),now()))
    return {'id':cur.lastrowid,'url':mediaurl('renders/'+image.name),'manifest':manifest,
            'review_required':any(x['review_required'] for x in photos) or bool(comparison and comparison['review_required']),
            'draft':not templ['locked'],
            'message':'원본 RGB를 재생성하지 않고 합성했어요. 자동 누끼 경계는 반드시 검수해 주세요.'}

@app.get('/api/products/{product_id}/posters')
def posters(product_id:int):
    with connect() as con:
        needed_product(con,product_id)
        recs=rows(con.execute('SELECT * FROM posters WHERE product_id=? ORDER BY id DESC LIMIT 30',(product_id,)))
    for r in recs:
        r['url']=mediaurl(r['path']); r['source_manifest']=json.loads(r['source_manifest'])
    return recs


def local_copy(p,channel,extra):
    title=f"{p['name']} | {p['sale_price']:,}원"
    lines=[f"{p['name']} 판매합니다.", '',
           f"판매가: 개당 {p['sale_price']:,}원",f"현재 재고: {p['stock']}개",'']
    if p['category']:
        lines.append(f"상품 종류: {p['category']}")
    for key,label in [('options','옵션'),('condition','상품 상태'),('measurements','실측 정보'),('delivery_terms','배송 조건')]:
        if p.get(key): lines.append(f"{label}: {p[key]}")
    if p['notes']:
        lines.extend(['구매 전 확인 사항:',p['notes'],''])
    if extra:
        lines.append('추가 안내: '+extra)
    lines.extend(['원하시는 디자인과 수량은 채팅으로 문의해 주세요.',
                  '상품의 실제 디자인과 상태는 첨부 사진을 확인해 주세요.'])
    if channel=='네이버 스마트스토어':
        lines.append('옵션과 상품 정보를 확인한 뒤 주문해 주세요.')
    if channel=='번개장터':
        lines=[line.replace('♡','').replace('🎀','') for line in lines]
    return title,'\n'.join(lines)

@app.post('/api/products/{product_id}/draft')
def write_draft(product_id:int,body:DraftRequest):
    with connect() as con: p=needed_product(con,product_id)
    text_title, text_body = local_copy(p,body.channel,body.extra_notes)
    ai_used=False
    if body.use_ai and os.getenv('OPENAI_API_KEY'):
        # AI selects a writing tone only. Product claims and numbers are always
        # assembled from stored facts, never from untrusted model-generated prose.
        try:
            from openai import OpenAI
            res=OpenAI(api_key=os.getenv('OPENAI_API_KEY')).responses.create(
                model=os.getenv('OPENAI_MODEL','gpt-5.4-mini'),
                instructions='판매 채널과 요청에 맞는 문체를 골라 JSON {"tone":"friendly|concise|formal"}만 반환하세요. 상품 사실은 생성하지 마세요.',
                input=json.dumps({'channel':body.channel,'request':body.extra_notes},ensure_ascii=False))
            obj=json.loads(res.output_text.strip().removeprefix('```json').removesuffix('```').strip())
            intros={'friendly':'안녕하세요. 상품 정보를 안내드려요.',
                    'concise':'상품 안내', 'formal':'구매 전 상품 정보를 확인해 주세요.'}
            intro=intros[obj['tone']]
            text_body=intro+'\n\n'+text_body
            ai_used=True
        except Exception:
            pass  # Keep the complete local copy on invalid output or network failure.
    with connect() as con:
        cur=con.execute('INSERT INTO drafts(product_id,channel,title,body,ai_generated,created_at) VALUES(?,?,?,?,?,?)',
         (product_id,body.channel,text_title,text_body,int(ai_used),now()))
    return {'id':cur.lastrowid,'title':text_title,'body':text_body,'channel':body.channel,
            'mode':'GPT 문체 선택 · DB 정보 사용' if ai_used else '로컬 템플릿'}

@app.post('/api/products/{product_id}/drafts')
def save_draft(product_id:int, body:DraftEdit):
    with connect() as con:
        needed_product(con,product_id)
        cur=con.execute('INSERT INTO drafts(product_id,channel,title,body,ai_generated,created_at) VALUES(?,?,?,?,0,?)',
                        (product_id,body.channel,body.title,body.body,now()))
    return {'ok':True,'id':cur.lastrowid}

@app.get('/api/products/{product_id}/drafts')
def drafts(product_id:int):
    with connect() as con:
        needed_product(con,product_id)
        return rows(con.execute('SELECT * FROM drafts WHERE product_id=? ORDER BY id DESC LIMIT 30',(product_id,)))

@app.get('/api/sales')
def sales():
    with connect() as con:
        return rows(con.execute('SELECT s.*,p.name product_name FROM sales s JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 300'))

@app.post('/api/sales')
def add_sale(body:SaleRequest):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        p=needed_product(con,body.product_id)
        if p['stock']<body.qty:
            con.rollback(); raise HTTPException(409,f"재고 부족: 현재 {p['stock']}개, 요청 {body.qty}개")
        unit=body.unit_price if body.unit_price is not None else p['sale_price']
        try:
            result=sale_financials(qty=body.qty,unit_price=unit,
              purchase_unit=p['purchase_cost'],inbound_unit=p['inbound_shipping_unit'],
              packaging_unit=p['packaging_cost'],fee_rate=p['fee_rate'],
              discount=body.discount,shipping_actual=body.shipping_actual,
              shipping_charged=body.shipping_charged)
        except ValueError as e:
            con.rollback(); raise HTTPException(400,str(e))
        sold_at=now()
        cur=con.execute('''INSERT INTO sales(product_id,qty,channel,unit_price,discount,shipping_actual,shipping_charged,
            fee_rate,purchase_unit,inbound_unit,packaging_unit,revenue,cost,profit,margin_pct,sold_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
             (body.product_id,body.qty,body.channel,unit,body.discount,body.shipping_actual,body.shipping_charged,
              p['fee_rate'],p['purchase_cost'],p['inbound_shipping_unit'],p['packaging_cost'],result['revenue'],
              result['total_cost'],result['profit'],result['margin_pct'],sold_at))
        con.execute('UPDATE products SET stock=stock-?,updated_at=? WHERE id=?',(body.qty,sold_at,body.product_id))
        con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,sale_id,created_at) VALUES(?,?,?,?,?)',
                    (body.product_id,-body.qty,f'{body.channel} 판매',cur.lastrowid,sold_at))
        con.commit()
    return {'id':cur.lastrowid,**result,'remaining_stock':p['stock']-body.qty}

@app.post('/api/sales/{sale_id}/cancel')
def cancel_sale(sale_id:int):
    with connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute('SELECT * FROM sales WHERE id=?',(sale_id,)).fetchone()
        if not row:
            con.rollback(); raise HTTPException(404,'판매 내역이 없습니다.')
        s=dict(row)
        if con.execute('SELECT id FROM ax_orders WHERE sale_id=?',(sale_id,)).fetchone():
            raise HTTPException(409,'AX 주문 관리 화면에서 취소·반품해 주세요.')
        if s['status']!='complete':
            con.rollback(); raise HTTPException(409,'이미 취소된 판매 내역입니다.')
        con.execute("UPDATE sales SET status='cancelled',cancelled_at=? WHERE id=?",(now(),sale_id))
        con.execute('UPDATE products SET stock=stock+?,updated_at=? WHERE id=?',(s['qty'],now(),s['product_id']))
        con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,sale_id,created_at) VALUES(?,?,?,?,?)',
                    (s['product_id'],s['qty'],'판매 취소·재고 복구',sale_id,now()))
        con.commit()
    return {'ok':True,'restored_qty':s['qty']}

@app.get('/api/dashboard')
def dashboard():
    with connect() as con:
        stats=dict(con.execute('''SELECT COUNT(*) products,COALESCE(SUM(stock),0) stock_total,
        COALESCE(SUM(CASE WHEN stock<=low_stock_threshold THEN 1 ELSE 0 END),0) low_stock
        FROM products WHERE active=1''').fetchone())
        totals=dict(con.execute('''SELECT COUNT(*) transactions,COALESCE(SUM(qty),0) units_sold,
        COALESCE(SUM(revenue),0) revenue,COALESCE(SUM(profit),0) profit,COALESCE(SUM(cost),0) cost
        FROM sales WHERE status='complete' ''').fetchone())
        by_day=rows(con.execute("SELECT SUBSTR(sold_at,1,10) AS day,SUM(revenue) revenue,SUM(profit) profit FROM sales WHERE status='complete' GROUP BY SUBSTR(sold_at,1,10) ORDER BY day DESC LIMIT 14"))
        recent=rows(con.execute('SELECT s.*,p.name product_name FROM sales s JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 8'))
        low=rows(con.execute('SELECT id,name,stock,low_stock_threshold FROM products WHERE active=1 AND stock<=low_stock_threshold ORDER BY stock ASC LIMIT 15'))
    return {'inventory':stats,'sales':totals,'margin_pct':round(totals['profit']/totals['revenue']*100,2) if totals['revenue'] else 0,
            'days':list(reversed(by_day)),'recent':recent,'low_stock':low}

@app.get('/api/export/sales.csv')
def export_sales_csv():
    import csv
    import io
    with connect() as con:
        recs=rows(con.execute('SELECT s.id,p.name product,s.qty,s.channel,s.unit_price,s.discount,s.shipping_actual,s.shipping_charged,s.revenue,s.cost,s.profit,s.margin_pct,s.status,s.sold_at FROM sales s JOIN products p ON p.id=s.product_id ORDER BY s.id'))
    f=io.StringIO(); fields=['id','product','qty','channel','unit_price','discount','shipping_actual','shipping_charged','revenue','cost','profit','margin_pct','status','sold_at']
    writer=csv.DictWriter(f,fieldnames=fields); writer.writeheader(); writer.writerows(recs)
    return StreamingResponse(iter([f.getvalue().encode('utf-8-sig')]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="orbit_sales.csv"'})

@app.get('/api/export/backup.zip')
def export_backup():
    if os.getenv('DATABASE_URL') or storage.enabled():
        raise HTTPException(409,'클라우드 백업은 운영용 백업 명령과 DB 복구 절차를 사용해 주세요.')
    zip_path=path_for('exports')/f'orbit_backup_{datetime.now():%Y%m%d_%H%M%S}.zip'
    snap=path_for('exports')/f'backup_{uuid.uuid4().hex}.db'
    with connect() as src:
        dst=sqlite3.connect(snap)
        try: src.backup(dst)
        finally: dst.close()
    with zipfile.ZipFile(zip_path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.write(snap,'orbit.db')
        for bucket in ('originals','cutouts','renders'):
            for p in path_for(bucket).iterdir():
                if p.is_file(): z.write(p,f'{bucket}/{p.name}')
        z.writestr('BACKUP_README.txt','ORBIT STUDIO local backup. Restore only into a stopped app after making a separate backup. Files include uploaded originals.')
    snap.unlink(missing_ok=True)
    return FileResponse(zip_path,filename=zip_path.name,media_type='application/zip')
