"""AX HTTP interface. All business routes require explicit server-side roles."""
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from .db import ROOT, connect, now, rows
from . import ax_auth as access
from . import orders as rules
from .ax_db import transaction
from .order_files import MAX_FILE, read_table, export_csv, export_xlsx

router=APIRouter()
manage=access.require('admin','md')

@router.get('/ax')
def ax_home():return FileResponse(ROOT/'web'/'ax.html')

@router.post('/api/ax/login')
def login(body:access.Login,request:Request,response:Response):return access.login(body,request,response)

@router.get('/api/ax/session')
def session(user=Depends(access.principal)):return user

@router.post('/api/ax/logout')
def logout(request:Request,response:Response,user=Depends(access.principal)):
    with connect() as con:con.execute('DELETE FROM ax_sessions WHERE id=?',(hashlib.sha256(request.cookies.get(access.COOKIE,'').encode()).hexdigest(),))
    response.delete_cookie(access.COOKIE);return {'ok':True}

@router.get('/api/ax/mappings')
def mappings(user=Depends(manage)):
    with connect() as con:saved={r['id']:json.loads(r['mapping']) for r in con.execute('SELECT * FROM ax_mappings')}
    return {'fields':rules.FIELDS,'required':rules.REQUIRED,'mappings':saved}

class Mapping(BaseModel):
    channel:str=Field(min_length=1,max_length=40)
    mapping:dict[str,str]

@router.put('/api/ax/mappings')
def save_mapping(body:Mapping,user=Depends(manage)):
    try:rules.validate_mapping(body.mapping)
    except ValueError as exc:raise HTTPException(400,str(exc))
    with connect() as con:
        transaction(con)
        if con.execute('SELECT id FROM ax_mappings WHERE id=?',(body.channel,)).fetchone():con.execute('UPDATE ax_mappings SET mapping=?,updated_at=? WHERE id=?',(rules.dumps(body.mapping),now(),body.channel))
        else:con.execute('INSERT INTO ax_mappings(id,mapping,updated_at) VALUES(?,?,?)',(body.channel,rules.dumps(body.mapping),now()))
        con.commit()
    return {'ok':True}

async def uploaded(files):
    if not 1<=len(files)<=10:raise HTTPException(400,'한 번에 1~10개 파일을 선택해 주세요.')
    result=[]
    for file in files:
        content=await file.read(MAX_FILE+1)
        name=Path(file.filename or 'orders.csv').name[:150]
        try:headers,records=read_table(name,content);error=''
        except Exception as exc:
            headers,records=[],[];error=str(exc) if isinstance(exc,ValueError) else '파일 형식을 읽을 수 없습니다.'
        result.append({'filename':name,'sha256':hashlib.sha256(content).hexdigest(),'headers':headers,'records':records,'error':error})
    return result

@router.post('/api/ax/inspect')
async def inspect(files:list[UploadFile]=File(...),user=Depends(manage)):
    parsed=await uploaded(files)
    return [{'filename':f['filename'],'headers':f['headers'],'rows':len(f['records']),'error':f['error'],'mapping':rules.mapping_for(f['headers'])} for f in parsed]

@router.post('/api/ax/imports')
async def import_files(files:list[UploadFile]=File(...),settings:str=Form(...),user=Depends(manage)):
    try:configs=[Mapping.model_validate(x) for x in json.loads(settings)]
    except Exception:raise HTTPException(400,'파일별 채널과 매핑을 확인해 주세요.')
    if len(configs)!=len(files):raise HTTPException(400,'파일별 채널이 필요합니다.')
    parsed=await uploaded(files);batch_id=rules.new_id();duplicates=[]
    with connect() as con:
        transaction(con)
        con.execute('INSERT INTO ax_batches(id,status,created_at,actor) VALUES(?,?,?,?)',(batch_id,'draft',now(),user['username']))
        for f,cfg in zip(parsed,configs):
            prior=con.execute('SELECT batch_id FROM ax_files WHERE channel=? AND sha256=?',(cfg.channel,f['sha256'])).fetchone()
            if prior:
                duplicates.append({'filename':f['filename'],'batch_id':prior['batch_id']});rules.event(con,user['username'],'duplicate_file',{'filename':f['filename'],'previous_batch':prior['batch_id']},batch_id);continue
            fid=rules.new_id();error=f['error']
            if not error:
                try:rules.validate_mapping(cfg.mapping,f['headers'])
                except ValueError as exc:error=str(exc)
            con.execute('INSERT INTO ax_files(id,batch_id,channel,filename,sha256,error) VALUES(?,?,?,?,?,?)',(fid,batch_id,cfg.channel,f['filename'],f['sha256'],error))
            if error:rules.event(con,user['username'],'file_error',{'filename':f['filename'],'error':error},batch_id);continue
            for number,raw in f['records']:
                try:d=rules.normalize(raw,cfg.mapping,cfg.channel);outcome='pending';problem=''
                except ValueError as exc:
                    d={k:str(raw.get(v,'')) for k,v in cfg.mapping.items() if v};d['channel']=cfg.channel;outcome='invalid';problem=str(exc)
                con.execute('INSERT INTO ax_rows(id,batch_id,file_id,row_number,data,outcome,error) VALUES(?,?,?,?,?,?,?)',(rules.new_id(),batch_id,fid,number,rules.dumps(d),outcome,problem))
            rules.event(con,user['username'],'file_parsed',{'filename':f['filename'],'rows':len(f['records']),'mapping':cfg.mapping},batch_id)
        con.commit()
    result=batch_detail(batch_id,user);result['duplicate_files']=duplicates;return result

@router.get('/api/ax/imports')
def history(user=Depends(manage)):
    with connect() as con:return rows(con.execute('SELECT * FROM ax_batches ORDER BY created_at DESC LIMIT 100'))

@router.get('/api/ax/imports/{batch_id}')
def batch_detail(batch_id:str,user=Depends(manage)):
    with connect() as con:
        b=con.execute('SELECT * FROM ax_batches WHERE id=?',(batch_id,)).fetchone()
        if not b:raise HTTPException(404,'처리 이력이 없습니다.')
        return {'batch':dict(b),'files':rows(con.execute('SELECT * FROM ax_files WHERE batch_id=?',(batch_id,))),'rows':rules.review_batch(con,batch_id),'events':rows(con.execute('SELECT * FROM ax_events WHERE batch_id=? ORDER BY created_at',(batch_id,)))}

class Approval(BaseModel):
    row_ids:list[str]=Field(min_length=1,max_length=20000)

@router.post('/api/ax/imports/{batch_id}/approve')
def approve(batch_id:str,body:Approval,user=Depends(manage)):return rules.approve(batch_id,body.row_ids,user['username'])

@router.get('/api/ax/orders')
def order_list(q:str='',user=Depends(access.require('admin','md','cs'))):
    with connect() as con:
        records=rows(con.execute('SELECT o.*,p.name product_name FROM ax_orders o JOIN products p ON p.id=o.product_id WHERE o.order_id LIKE ? ORDER BY o.updated_at DESC LIMIT 1000',('%'+q[:100]+'%',)))
    for r in records:
        r['data']=json.loads(r['data'])
        if user['role']=='cs':
            keep={k:r[k] for k in ('id','channel','order_id','line_id','status','product_name','updated_at')};keep['qty']=r['data']['qty'];r.clear();r.update(keep)
    return records

class Transition(BaseModel):
    status:str=Field(pattern='^(shipped|cancelled|returned)$')
    version:int=Field(ge=1)
    reason:str=Field(min_length=2,max_length=200)

@router.post('/api/ax/orders/{order_id}/status')
def transition(order_id:str,body:Transition,user=Depends(manage)):
    try:
        with connect() as con:
            transaction(con);old=con.execute('SELECT * FROM ax_orders WHERE id=?',(order_id,)).fetchone()
            if not old:raise HTTPException(404,'주문이 없습니다.')
            if old['version']!=body.version:raise HTTPException(409,'주문 상태가 변경되었습니다. 새로 조회해 주세요.')
            data=json.loads(old['data']);data['status']=body.status;rules.apply_order(con,data,user['username'],None)
            rules.event(con,user['username'],'status_reason',{'reason':body.reason},order_id=order_id);con.commit()
    except ValueError as exc:raise HTTPException(409,str(exc))
    return {'ok':True}

class Settlement(BaseModel):
    actual_settlement:int=Field(ge=0,le=10000000000000)
    version:int=Field(ge=1)

@router.put('/api/ax/orders/{order_id}/settlement')
def settlement(order_id:str,body:Settlement,user=Depends(manage)):
    with connect() as con:
        transaction(con)
        changed=con.execute('UPDATE ax_orders SET actual_settlement=?,version=version+1,updated_at=? WHERE id=? AND version=?',(body.actual_settlement,now(),order_id,body.version)).rowcount
        if not changed:raise HTTPException(409,'주문이 없거나 변경되었습니다.')
        rules.event(con,user['username'],'settlement',{'amount':body.actual_settlement},order_id=order_id);con.commit()
    return {'ok':True}

@router.get('/api/ax/summary')
def summary(user=Depends(manage)):
    # Use frozen sale costs, never the current product price/cost. Fee is already
    # deducted from settlement; do not subtract it a second time.
    with connect() as con:
        records=rows(con.execute("SELECT o.status,o.actual_settlement,o.expected_settlement,s.* FROM ax_orders o JOIN sales s ON s.id=o.sale_id WHERE o.status IN ('paid','shipped')"))
        stock=con.execute('SELECT COALESCE(SUM(stock),0) total,COUNT(*) products FROM products WHERE active=1').fetchone()
    actual_profit=0; settled=0
    for r in records:
        if r['actual_settlement'] is not None:
            actual_profit+=r['actual_settlement']-r['qty']*(r['purchase_unit']+r['inbound_unit']+r['packaging_unit'])-r['shipping_actual'];settled+=1
    revenue=sum(r['revenue'] for r in records);profit=sum(r['profit'] for r in records)
    return {'orders':len(records),'revenue':revenue,'expected_settlement':sum(r['expected_settlement'] for r in records),'expected_profit':profit,'expected_margin_pct':round(profit/revenue*100,2) if revenue else 0,'actual_profit':actual_profit if settled else None,'settled_orders':settled,'unsettled_orders':len(records)-settled,'stock':stock['total'],'products':stock['products']}

class StockReceipt(BaseModel):
    qty:int=Field(ge=1,le=100000)
    expected_stock:int=Field(ge=0)
    reason:str=Field(min_length=2,max_length=180)

@router.post('/api/ax/products/{product_id}/receive')
def receive_stock(product_id:int,body:StockReceipt,user=Depends(manage)):
    with connect() as con:
        transaction(con)
        updated=con.execute('UPDATE products SET stock=stock+?,updated_at=? WHERE id=? AND active=1 AND stock=?',(body.qty,now(),product_id,body.expected_stock)).rowcount
        if not updated:raise HTTPException(409,'재고가 변경되었습니다. 새로 조회 후 입고해 주세요.')
        con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,created_at) VALUES(?,?,?,?)',(product_id,body.qty,body.reason,now()))
        rules.event(con,user['username'],'stock_received',{'product_id':product_id,'qty':body.qty,'reason':body.reason});con.commit()
    return {'ok':True}

@router.get('/api/ax/products')
def product_list(user=Depends(access.require('admin','md','marketing'))):
    with connect() as con:return rows(con.execute('SELECT id,name,sku,options,stock,sale_price,condition,measurements,delivery_terms,notes FROM products WHERE active=1 ORDER BY id DESC'))

@router.get('/api/ax/products/export')
def product_export(channel:str='스마트스토어',ids:str='',user=Depends(access.require('admin','md','marketing'))):
    if channel not in ('당근','번개장터','스마트스토어'):raise HTTPException(400,'지원하지 않는 채널입니다.')
    products=product_list(user);selected={x for x in ids.split(',') if x}
    headers=['채널','상품코드','상품명','옵션','판매가','재고','상태','실측','배송조건','판매문구']
    records=[]
    for p in products:
        if selected and str(p['id']) not in selected:continue
        copy='\n'.join(str(v) for v in (p['name'],f"{p['sale_price']:,}원",p['options'],p['condition'],p['measurements'],p['delivery_terms'],p['notes']) if v)
        records.append([channel,p['sku'],p['name'],p['options'],p['sale_price'],p['stock'],p['condition'],p['measurements'],p['delivery_terms'],copy])
    return download(export_xlsx(headers,records),'orbit-products.xlsx')

@router.get('/api/ax/imports/{batch_id}/export')
def export_batch(batch_id:str,format:str='xlsx',user=Depends(manage)):
    result=batch_detail(batch_id,user)
    headers=['채널','주문번호','주문행번호','상품코드','옵션','수량','판매단가','수수료율','주문상태','예상정산액','실정산액','처리결과','오류']
    values=[]
    with connect() as con:
        for r in result['rows']:
            d=r['data'];old=rules.existing(con,d) if all(d.get(k) for k in ('channel','order_id','line_id')) else None
            expected=old['expected_settlement'] if old else r.get('expected_settlement','');actual=old['actual_settlement'] if old else d.get('actual_settlement','')
            values.append([d.get(k,'') for k in ('channel','order_id','line_id','sku','option','qty','unit_price','fee_rate','status')]+[expected,actual,r['outcome'],r['error']])
    if format not in ('xlsx','csv'):raise HTTPException(400,'xlsx 또는 csv 형식을 선택해 주세요.')
    return download(export_xlsx(headers,values) if format=='xlsx' else export_csv(headers,values),'orbit-orders.'+format)

def download(content,name):
    mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if name.endswith('.xlsx') else 'text/csv; charset=utf-8'
    return StreamingResponse(iter([content]),media_type=mime,headers={'Content-Disposition':f'attachment; filename="{name}"'})
