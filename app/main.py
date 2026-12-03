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
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .db import ROOT, DEFAULT_TEMPLATE, connect, data_root, db_path, get_template, init_db, now, path_for, rows
from .calc import estimated_unit, sale_financials
from .images import THEMES, crop_photo, make_cutout, open_image, render_poster, save_original
from .reconcile import (build as build_reconcile, kst_today, load_latest, load_session,
                        parse_csv, sample_input, sample_payload, save as save_reconcile)

# Load only local config variables, never store API keys in the database.
_env_file = ROOT / '.env'
if _env_file.exists():
    for _line in _env_file.read_text(encoding='utf-8-sig').splitlines():
        _line = _line.strip()
        if not _line or _line.startswith('#') or '=' not in _line: continue
        _k, _v = _line.split('=', 1)
        if _k in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'OPENAI_IMAGE_MODEL', 'ORBIT_DATA_DIR'):
            os.environ.setdefault(_k, _v.strip().strip('\"').strip("'"))

init_db()
app = FastAPI(title='ORBIT STUDIO', description='Original-preserving listing, stock, sales and profit automation', version='0.2.0')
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
    channel: Literal['당근','번개장터','기타'] = '당근'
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

class ChannelIn(BaseModel):
    channel: str = Field(min_length=1,max_length=20)
    order_count: int = Field(default=0,ge=0,le=1_000_000)
    gross_sales: int = Field(default=0,ge=0,le=1_000_000_000)
    commission: int = Field(default=0,ge=0,le=1_000_000_000)
    delivery_fee: int = Field(default=0,ge=0,le=1_000_000_000)
    cancel_refund: int = Field(default=0,ge=0,le=1_000_000_000)
    # 배달앱 매출요약지의 '주문 취소 금액·건수' (취소환급과 다른 칸)
    cancel_amount: int = Field(default=0,ge=0,le=1_000_000_000)
    cancel_count: int = Field(default=0,ge=0,le=1_000_000)
    # 배민 '한그릇' 금액·건수
    han_greut_amount: int = Field(default=0,ge=0,le=1_000_000_000)
    han_greut_count: int = Field(default=0,ge=0,le=1_000_000)
    coupon_support: int = Field(default=0,ge=0,le=1_000_000_000)
    other_adjustment: int = Field(default=0,ge=-1_000_000_000,le=1_000_000_000)
    net_payout: int | None = Field(default=None,ge=0,le=1_000_000_000)
    confirmed: bool = Field(default=False)   # 0원·0건도 확인해 입력한 채널
    note: str = Field(default='',max_length=300)

class CancelIn(BaseModel):
    channel: str = Field(min_length=1,max_length=20)
    order_no: str = Field(default='',max_length=60)
    cancel_type: Literal['full','partial'] = 'full'
    order_amount: int = Field(default=0,ge=0,le=100_000_000)
    partial_amount: int = Field(default=0,ge=0,le=100_000_000)
    delivery_tip: int = Field(default=0,ge=0,le=100_000_000)
    commission_rate: float | None = Field(default=None,ge=0,le=100)
    cancel_fee: int = Field(default=0,ge=0,le=100_000_000)
    actual_refund: int = Field(default=0,ge=0,le=100_000_000)
    note: str = Field(default='',max_length=300)

class ExpenseIn(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    amount: int = Field(default=0,ge=0,le=1_000_000_000)

class ReconcileIn(BaseModel):
    business_date: date = Field(default_factory=kst_today)
    store_name: str = Field(default='치킨집 매장',max_length=80)
    pos_total: int = Field(default=0,ge=0,le=1_000_000_000)
    hall_sales: int = Field(default=0,ge=0,le=1_000_000_000)
    # 공책 구조: 홀·포장·네이버 = OKPOS 카드 + 현금·계좌이체 + 네이버포장
    card_sales: int = Field(default=0,ge=0,le=1_000_000_000)
    cash_sales: int = Field(default=0,ge=0,le=1_000_000_000)
    naver_amount: int = Field(default=0,ge=0,le=1_000_000_000)
    naver_count: int = Field(default=0,ge=0,le=1_000_000)
    self_delivery_count: int = Field(default=0,ge=0,le=1_000_000)
    expenses: list[ExpenseIn] = Field(default_factory=list,max_length=40)
    book_total: int = Field(default=0,ge=0,le=1_000_000_000)   # 공책에 적은 총매출(검산용)
    tolerance: int = Field(default=100,ge=0,le=100_000)
    pos_tolerance: int = Field(default=10_000,ge=0,le=1_000_000)
    channels: list[ChannelIn] = Field(default_factory=list,max_length=4)
    cancels: list[CancelIn] = Field(default_factory=list,max_length=200)
    memo: str = Field(default='',max_length=1000)

class SampleRequest(BaseModel):
    business_date: date | None = None
    demo_cancel: bool = False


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


def photo_view(row):
    p=dict(row)
    p['original_url'] = mediaurl(p['original_path'])
    p['cutout_url'] = mediaurl(p.get('cutout_path'))
    p['review_required']=bool(p['review_required'])
    return p

@app.get('/')
def home():
    return FileResponse(ROOT/'web'/'index.html')

@app.get('/media/{bucket}/{filename}')
def media(bucket: str, filename: str):
    if bucket not in ('originals','cutouts','renders') or not re.fullmatch(r'[\w.\-]+',filename):
        raise HTTPException(404,'파일이 없습니다.')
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
            'privacy':'사용자 PC에 저장, 외부 서버 업로드 없음 (GPT 상담을 호출한 경우 텍스트는 OpenAI API로 전송)'}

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
    data=await file.read()
    try:
        orig,digest=save_original(data,file.filename or '')
        cut,used,review=make_cutout(data_root()/orig,method)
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
        orig, sha, cut, method, review=crop_photo(data_root()/photo['original_path'],req.x,req.y,req.width,req.height,req.method)
    except ValueError as e: raise HTTPException(400,str(e))
    with connect() as con:
        sort_order=con.execute('SELECT COALESCE(MAX(sort_order),0)+1 FROM photos WHERE product_id=?',(photo['product_id'],)).fetchone()[0]
        cur=con.execute('''INSERT INTO photos(product_id,role,original_path,original_sha256,cutout_path,method,review_required,sort_order,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)''',(photo['product_id'],photo['role'],orig,sha,cut,method,int(review),sort_order,now()))
        return photo_view(dict(con.execute('SELECT * FROM photos WHERE id=?',(cur.lastrowid,)).fetchone()))

@app.post('/api/photos/{photo_id}/reprocess')
def reprocess_photo(photo_id: int, method:Literal['none','auto','grabcut','rembg']='auto'):
    with connect() as con: p=needed_photo(con,photo_id)
    try: cut, used, review=make_cutout(data_root()/p['original_path'],method)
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
    raw=await file.read()
    if len(raw)>40_000_000: raise HTTPException(413,'마스크 파일이 너무 커요.')
    try:
        with Image.open(io.BytesIO(raw)) as src:
            mask=src.convert('RGBA').getchannel('A').copy()
        original=open_image(data_root()/photo['original_path'])
    except Exception as exc:
        raise HTTPException(400,'손상된 이미지 마스크입니다.') from exc
    if mask.size!=original.size:
        raise HTTPException(400,'마스크 해상도가 원본 이미지와 달라요.')
    if not mask.getbbox():
        raise HTTPException(400,'상품이 모두 투명하게 제거되어 저장하지 않았어요.')
    original_alpha=original.getchannel('A')
    combined=ImageChops.multiply(mask,original_alpha)
    original.putalpha(combined)
    path=path_for('cutouts') / f'{uuid.uuid4().hex}.png'
    original.save(path)
    with connect() as con:
        con.execute('UPDATE photos SET cutout_path=?, method=?,review_required=0 WHERE id=?',
          (str(path.relative_to(data_root())),'manual-alpha',photo_id))
        return photo_view(dict(con.execute('SELECT * FROM photos WHERE id=?',(photo_id,)).fetchone()))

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
        if comparison and comparison['product_id']!=req.product_id:
            raise HTTPException(400,'비교 사진이 다른 상품에 속해 있어요.')
    templ=get_template()
    settings=templ['settings'].copy()
    if req.layout_override:
        settings['layout']=req.layout_override.strip()[:60]
    manifest={'photos':[{'sha256':x['original_sha256'],'method':x['method'],'review_required':bool(x['review_required'])} for x in photos],
              'comparison_sha256': comparison['original_sha256'] if comparison else None,
              'template_version':templ['version'],'template_locked':templ['locked']}
    try:
        image=render_poster(settings=settings,product=p,photo_items=photos,comparison_photo=comparison,
             draft=not templ['locked'],source_note=(p['notes'][:65] if p['notes'] else None))
    except ValueError as e: raise HTTPException(400,str(e))
    with connect() as con:
        cur=con.execute('INSERT INTO posters(product_id,path,template_version,source_manifest,created_at) VALUES(?,?,?,?,?)',
          (req.product_id,'renders/'+image.name,templ['version'],json.dumps(manifest,ensure_ascii=False),now()))
    return {'id':cur.lastrowid,'url':mediaurl('renders/'+image.name),'manifest':manifest,
            'review_required':any(x['review_required'] for x in photos) or (comparison and bool(comparison['review_required'])),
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
    if p['notes']:
        lines.extend(['구매 전 확인 사항:',p['notes'],''])
    if extra:
        lines.append('추가 안내: '+extra)
    lines.extend(['원하시는 디자인과 수량은 채팅으로 문의해 주세요.',
                  '상품의 실제 디자인과 상태는 첨부 사진을 확인해 주세요.'])
    if channel=='번개장터':
        lines=[line.replace('♡','').replace('🎀','') for line in lines]
    return title,'\n'.join(lines)

@app.post('/api/products/{product_id}/draft')
def write_draft(product_id:int,body:DraftRequest):
    with connect() as con: p=needed_product(con,product_id)
    text_title, text_body = local_copy(p,body.channel,body.extra_notes)
    ai_used=False
    if os.getenv('OPENAI_API_KEY'):
        try:
            from openai import OpenAI
            instructions=('한국의 소규모 굿즈 판매자가 바로 복사할 수 있는 상품 판매글을 한국어로 작성. '
              '반드시 JSON {"title":"...","body":"..."} 만 반환. '
              '공식 라이선스/정품/미개봉 여부, 크기, 택배 가능 여부 등 제공되지 않은 사실을 지어내지 마세요. '
              '하자·스크래치가 적혀 있다면 반드시 원문 취지를 유지해 포함. '
              '재고, 가격 수치는 입력 정보만 사용. 판매채널이 번개장터이면 이모지는 사용하지 마세요.')
            prompt=json.dumps({'channel':body.channel,'product':p,'extra_notes':body.extra_notes},ensure_ascii=False)
            res=OpenAI(api_key=os.getenv('OPENAI_API_KEY')).responses.create(
               model=os.getenv('OPENAI_MODEL','gpt-5.4-mini'),instructions=instructions,input=prompt)
            raw=res.output_text.strip().removeprefix('```json').removeprefix('```').removesuffix('```').strip()
            obj=json.loads(raw)
            text_title=str(obj['title'])[:140]; text_body=str(obj['body'])[:8000]
            if str(p['sale_price']) not in text_body.replace(',',''):
                raise ValueError('가격 숫자가 누락돼 로컬 안전 문안을 사용합니다.')
            if p['notes'] and '스크래치' in p['notes'] and '스크래치' not in text_body:
                raise ValueError('스크래치 안내 누락으로 로컬 안전 문안을 사용합니다.')
            ai_used=True
        except Exception:
            pass  # Clear local fallback; never claim GPT generated it.
    with connect() as con:
        cur=con.execute('INSERT INTO drafts(product_id,channel,title,body,ai_generated,created_at) VALUES(?,?,?,?,?,?)',
         (product_id,body.channel,text_title,text_body,int(ai_used),now()))
    return {'id':cur.lastrowid,'title':text_title,'body':text_body,'channel':body.channel,
            'mode':'GPT' if ai_used else '로컬 템플릿 (GPT 미연결 또는 요청 실패)'}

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
        by_day=rows(con.execute("SELECT SUBSTR(sold_at,1,10) day,SUM(revenue) revenue,SUM(profit) profit FROM sales WHERE status='complete' GROUP BY SUBSTR(sold_at,1,10) ORDER BY day DESC LIMIT 14"))
        recent=rows(con.execute('SELECT s.*,p.name product_name FROM sales s JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 8'))
        low=rows(con.execute('SELECT id,name,stock,low_stock_threshold FROM products WHERE active=1 AND stock<=low_stock_threshold ORDER BY stock ASC LIMIT 15'))
    return {'inventory':stats,'sales':totals,'margin_pct':round(totals['profit']/totals['revenue']*100,2) if totals['revenue'] else 0,
            'days':list(reversed(by_day)),'recent':recent,'low_stock':low}

@app.get('/api/reconcile/latest')
def reconcile_latest():
    return load_latest()

@app.get('/api/reconcile/sessions')
def reconcile_history(limit: int = 10):
    limit = max(1, min(limit, 50))
    with connect() as con:
        return rows(con.execute('''SELECT id,business_date,store_name,source,total_sales,
            expense_total,net_balance,self_delivery_count,
            expected_deposit_total,actual_deposit_total,red_count,red_amount,warn_count,created_at
            FROM reconcile_sessions ORDER BY id DESC LIMIT ?''',(limit,)))

@app.get('/api/reconcile/sessions/{session_id}')
def reconcile_session_detail(session_id: int):
    try:
        return load_session(session_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc

@app.get('/api/reconcile/example')
def reconcile_example(demo_cancel: bool = False):
    """실제 12/2 마감 공책·영수증 구조의 입력값(저장하지 않음)."""
    return sample_input(demo_cancel=demo_cancel)

@app.post('/api/reconcile/sample')
def reconcile_sample(body: SampleRequest | None = None):
    """실제 12/2 마감 공책 구조(922,900 / −510,800 / 412,100)를 즉시 검산·저장한다.

    demo_cancel=True이면 취소 환급 빨간불 예시 1건을 더한다.
    """
    payload = sample_payload(body.business_date if body else None,
                             body.demo_cancel if body else False)
    return save_reconcile(payload, 'sample')

@app.post('/api/reconcile/check')
def reconcile_check(body: ReconcileIn):
    """직접 입력한 마감 숫자를 대조·검산하고 저장한다."""
    try:
        payload = build_reconcile(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return save_reconcile(payload, 'manual')

def _meta_int(value, default=0):
    if value in (None, ''):
        return default
    return int(str(value).replace(',', '').replace('원', '').strip())

@app.post('/api/reconcile/import')
async def reconcile_import(file: UploadFile = File(...), business_date: str = Form(''),
                           pos_total: int = Form(0), hall_sales: int = Form(0),
                           store_name: str = Form('치킨집 매장'), memo: str = Form('')):
    """CSV(엑셀 정산표) 또는 JSON 파일로 마감 검산을 가져온다."""
    raw = await file.read()
    if len(raw) > 2_000_000:
        raise HTTPException(413, '가져올 파일은 2MB 이하로 올려주세요.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise HTTPException(400, 'CSV는 UTF-8로 저장한 파일을 올려주세요.') from exc
    name = (file.filename or '').lower()
    try:
        if name.endswith('.json') or text.lstrip().startswith('{'):
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ValueError('JSON은 객체 형식이어야 합니다.')
            payload_in = {
                'business_date': data.get('business_date') or business_date or kst_today().isoformat(),
                'store_name': data.get('store_name') or store_name,
                'pos_total': _meta_int(data.get('pos_total'), pos_total),
                'hall_sales': _meta_int(data.get('hall_sales'), hall_sales),
                'card_sales': _meta_int(data.get('card_sales')),
                'cash_sales': _meta_int(data.get('cash_sales')),
                'naver_amount': _meta_int(data.get('naver_amount')),
                'naver_count': _meta_int(data.get('naver_count')),
                'self_delivery_count': _meta_int(data.get('self_delivery_count')),
                'expenses': data.get('expenses') or [],
                'book_total': _meta_int(data.get('book_total')),
                'channels': data.get('channels') or [],
                'cancels': data.get('cancels') or [],
                'memo': data.get('memo') or memo,
                'tolerance': _meta_int(data.get('tolerance'), 100),
                'pos_tolerance': _meta_int(data.get('pos_tolerance'), 10_000),
            }
        else:
            meta, channels, cancels, expenses = parse_csv(text)
            payload_in = {
                'business_date': meta.get('business_date') or business_date or kst_today().isoformat(),
                'store_name': meta.get('store_name') or store_name,
                'pos_total': _meta_int(meta.get('pos_total'), pos_total),
                'hall_sales': _meta_int(meta.get('hall_sales'), hall_sales),
                'card_sales': _meta_int(meta.get('card_sales')),
                'cash_sales': _meta_int(meta.get('cash_sales')),
                'naver_amount': _meta_int(meta.get('naver_amount')),
                'naver_count': _meta_int(meta.get('naver_count')),
                'self_delivery_count': _meta_int(meta.get('self_delivery_count')),
                'expenses': expenses,
                'book_total': _meta_int(meta.get('book_total')),
                'channels': channels, 'cancels': cancels,
                'memo': meta.get('memo') or memo,
                'tolerance': _meta_int(meta.get('tolerance'), 100),
                'pos_tolerance': _meta_int(meta.get('pos_tolerance'), 10_000),
            }
        payload = build_reconcile(**payload_in)
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(400, f'가져오기를 확인해 주세요: {exc}') from exc
    return save_reconcile(payload, 'import')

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
