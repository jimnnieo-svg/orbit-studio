"""Channel-independent order rules and atomic, reviewed import workflow.
No customer names/addresses/phone numbers are read into the canonical model.
"""
import hashlib
import json
import re
import uuid
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from .db import connect, now, rows
from .calc import sale_financials, won
from .ax_db import transaction

FIELDS = {'order_id':'주문번호','line_id':'주문행번호','sku':'상품코드','option':'옵션','qty':'수량','unit_price':'판매단가','fee_rate':'수수료율','discount':'할인','shipping_charged':'받은배송비','shipping_actual':'발송배송비','status':'주문상태','actual_settlement':'실정산액'}
REQUIRED = ('order_id','line_id','sku','qty','unit_price','fee_rate','status')
ALIASES = {
'order_id':['주문번호','주문ID','Order No','order_id'], 'line_id':['주문행번호','주문상품번호','Line','line_id'],
'sku':['상품코드','판매자상품코드','SKU','sku'], 'option':['옵션','옵션명','Option','option'],
'qty':['수량','주문수량','Qty','qty'], 'unit_price':['판매단가','단가','Unit Price','unit_price'],
'fee_rate':['수수료율','수수료(%)','Fee %','fee_rate'], 'discount':['할인','할인액','Discount','discount'],
'shipping_charged':['받은배송비','고객배송비','Shipping Paid','shipping_charged'],
'shipping_actual':['발송배송비','실배송비','Shipping Cost','shipping_actual'],
'status':['주문상태','상태','Status','status'], 'actual_settlement':['실정산액','입금액','Settlement','actual_settlement']}
STATES={'결제완료':'paid','판매':'paid','paid':'paid','배송완료':'shipped','발송완료':'shipped','shipped':'shipped','취소':'cancelled','취소완료':'cancelled','cancelled':'cancelled','반품완료':'returned','returned':'returned'}
ACTIVE=('paid','shipped')

def dumps(v): return json.dumps(v,ensure_ascii=False,sort_keys=True)
def new_id(): return str(uuid.uuid4())

def mapping_for(headers, saved=None):
    return {key: (saved.get(key,'') if saved else next((h for h in aliases if h in headers),'')) for key,aliases in ALIASES.items()}

def validate_mapping(mapping,headers=None):
    if not isinstance(mapping,dict) or any(k not in FIELDS for k in mapping): raise ValueError('지원하지 않는 표준 필드입니다.')
    if any(not mapping.get(k) for k in REQUIRED): raise ValueError('필수 열 매핑을 모두 지정해 주세요.')
    selected=[v for v in mapping.values() if v]
    if len(set(selected))!=len(selected):raise ValueError('하나의 열을 여러 표준 필드에 연결할 수 없습니다.')
    if any(not isinstance(v,str) or len(v)>120 for v in selected):raise ValueError('열 이름을 확인해 주세요.')
    if headers and any(v not in headers for v in selected):raise ValueError('저장된 매핑과 파일 열 이름이 다릅니다.')
    return mapping

def numeric(value,label,integer=True,max_value=100000000):
    value=str(value).strip()
    if not re.fullmatch(r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?',value): raise ValueError(f'{label}: 0 이상의 숫자가 필요합니다.')
    number=Decimal(value.replace(',',''))
    if number>max_value or (integer and number!=int(number)):raise ValueError(f'{label}: 범위 또는 정수 조건을 확인해 주세요.')
    return int(number) if integer else float(number)

def normalize(raw,mapping,channel):
    def value(k):return str(raw.get(mapping.get(k,''),'')).strip()
    d={'channel':channel}
    for key in ('order_id','line_id','sku'):
        text=value(key)
        if not text or len(text)>80 or text.startswith(('=','+','-','@','#')) or re.fullmatch(r'\d+(?:\.\d+)?[Ee][+-]?\d+',text):raise ValueError(FIELDS[key]+': 식별값 누락 또는 잘못된 값입니다.')
        d[key]=text
    d['option']=value('option')
    d['qty']=numeric(value('qty'),'수량',max_value=100000)
    if not d['qty']:raise ValueError('수량은 1 이상이어야 합니다.')
    d['unit_price']=numeric(value('unit_price'),'판매단가')
    d['fee_rate']=numeric(value('fee_rate'),'수수료율',integer=False,max_value=100)
    for key in ('discount','shipping_charged','shipping_actual'):d[key]=numeric(value(key) or '0',FIELDS[key])
    d['status']=STATES.get(value('status').lower())
    if not d['status']:raise ValueError('지원하지 않는 주문 상태입니다.')
    d['actual_settlement']=numeric(value('actual_settlement'),'실정산액') if value('actual_settlement') else None
    if d['discount']>d['qty']*d['unit_price']:raise ValueError('할인은 상품 금액을 초과할 수 없습니다.')
    return d

def order_key(d):return (d['channel'],d['order_id'],d['line_id'])
def existing(con,d):return con.execute('SELECT * FROM ax_orders WHERE channel=? AND order_id=? AND line_id=?',order_key(d)).fetchone()

def resolve_product(con,d):
    candidates=rows(con.execute('SELECT * FROM products WHERE sku=? AND active=1',(d['sku'],)))
    exact=[p for p in candidates if p['options'].strip()==d['option']]
    if len(exact)!=1:raise ValueError('상품코드·옵션이 등록 상품과 일치하지 않거나 중복됩니다.')
    return exact[0]

def evaluate(con,d):
    old=existing(con,d)
    if not old:
        p=resolve_product(con,d)
        if d['status'] not in ACTIVE:raise ValueError('기존 판매가 없는 취소·반품입니다.')
        return p,None,'new'
    p=dict(con.execute('SELECT * FROM products WHERE id=?',(old['product_id'],)).fetchone())
    previous=json.loads(old['data'])
    for key in ('sku','option','qty','unit_price','fee_rate','discount','shipping_charged','shipping_actual'):
        if d[key]!=previous[key]:raise ValueError('기존 주문과 상품·금액이 충돌합니다. 별도 확인이 필요합니다.')
    if old['status']==d['status']:
        if d['actual_settlement'] is not None and d['actual_settlement']!=old['actual_settlement']:return p,dict(old),'settlement'
        return p,dict(old),'duplicate'
    allowed={'paid':('shipped','cancelled'), 'shipped':('returned',), 'cancelled':(), 'returned':()}
    if d['status'] not in allowed[old['status']]:raise ValueError('허용되지 않은 상태 전환입니다. 발송 후에는 반품 완료로 처리해 주세요.')
    return p,dict(old),'transition'

def review_batch(con,batch_id):
    recs=rows(con.execute('SELECT * FROM ax_rows WHERE batch_id=? ORDER BY file_id,row_number',(batch_id,)))
    stock={};seen={}
    for r in recs:
        d=json.loads(r['data']);r['data']=d
        if r['outcome'] in ('invalid','applied'):continue
        try:
            p,old,action=evaluate(con,d)
            if order_key(d) in seen:
                identical=seen[order_key(d)]==d
                r.update(outcome='duplicate' if identical else 'conflict',error='이번 업로드에 동일 주문행이 있습니다.' if identical else '이번 업로드의 같은 주문행에 서로 다른 값이 있습니다.');continue
            seen[order_key(d)]=d
            if action=='duplicate':r.update(outcome='duplicate',error='이미 반영된 동일 주문입니다.');continue
            available=stock.setdefault(p['id'],p['stock'])
            delta=-d['qty'] if action=='new' else (d['qty'] if action=='transition' and d['status'] in ('cancelled','returned') else 0)
            if available+delta<0:r.update(outcome='shortage',error=f"재고 부족: {available}개 / 필요 {d['qty']}개");continue
            stock[p['id']]=available+delta
            r.update(outcome='ready',error='',action=action)
            net=d['qty']*d['unit_price']-d['discount']
            r['expected_settlement']=net+d['shipping_charged']-won(Decimal(net)*Decimal(str(d['fee_rate']))/100) if d['status'] in ACTIVE else 0
        except ValueError as exc:r.update(outcome='conflict',error=str(exc))
    return recs

def event(con,actor,action,detail,batch_id=None,order_id=None):
    con.execute('INSERT INTO ax_events(id,order_id,batch_id,actor,action,detail,created_at) VALUES(?,?,?,?,?,?,?)',(new_id(),order_id,batch_id,actor,action,dumps(detail),now()))

def apply_order(con,d,actor,batch_id):
    p,old,action=evaluate(con,d)
    if action=='duplicate':raise ValueError('다른 승인에서 이미 처리한 주문입니다. 미리보기를 새로 불러와 주세요.')
    stamp=now();oid=old['id'] if old else new_id()
    if action=='new':
        changed=con.execute('UPDATE products SET stock=stock-?,updated_at=? WHERE id=? AND stock>=?',(d['qty'],stamp,p['id'],d['qty'])).rowcount
        if not changed:raise ValueError(f"재고 부족: {p['name']}")
        f=sale_financials(qty=d['qty'],unit_price=d['unit_price'],discount=d['discount'],purchase_unit=p['purchase_cost'],inbound_unit=p['inbound_shipping_unit'],packaging_unit=p['packaging_cost'],fee_rate=d['fee_rate'],shipping_actual=d['shipping_actual'],shipping_charged=d['shipping_charged'])
        cur=con.execute('''INSERT INTO sales(product_id,qty,channel,unit_price,discount,shipping_actual,shipping_charged,fee_rate,purchase_unit,inbound_unit,packaging_unit,revenue,cost,profit,margin_pct,sold_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(p['id'],d['qty'],d['channel'],d['unit_price'],d['discount'],d['shipping_actual'],d['shipping_charged'],d['fee_rate'],p['purchase_cost'],p['inbound_shipping_unit'],p['packaging_cost'],f['revenue'],f['total_cost'],f['profit'],f['margin_pct'],stamp))
        sid=cur.lastrowid
        con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,sale_id,created_at) VALUES(?,?,?,?,?)',(p['id'],-d['qty'],'AX 주문 승인',sid,stamp))
        expected=f['revenue']-f['marketplace_fee']
        con.execute('INSERT INTO ax_orders(id,channel,order_id,line_id,product_id,data,status,sale_id,expected_settlement,actual_settlement,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(oid,*order_key(d),p['id'],dumps(d),d['status'],sid,expected,d['actual_settlement'],stamp))
    else:
        expected=old['expected_settlement']
        if action=='transition' and d['status'] in ('cancelled','returned'):
            sale=con.execute('SELECT * FROM sales WHERE id=?',(old['sale_id'],)).fetchone()
            if not sale or sale['status']!='complete':raise ValueError('연결된 판매 상태가 변경되었습니다. 확인이 필요합니다.')
            con.execute("UPDATE sales SET status='cancelled',cancelled_at=? WHERE id=?",(stamp,old['sale_id']))
            con.execute('UPDATE products SET stock=stock+?,updated_at=? WHERE id=?',(d['qty'],stamp,p['id']))
            con.execute('INSERT INTO stock_movements(product_id,qty_change,reason,sale_id,created_at) VALUES(?,?,?,?,?)',(p['id'],d['qty'],'AX '+d['status'],old['sale_id'],stamp));expected=0
        actual=d['actual_settlement'] if d['actual_settlement'] is not None else old['actual_settlement']
        con.execute('UPDATE ax_orders SET data=?,status=?,expected_settlement=?,actual_settlement=?,version=version+1,updated_at=? WHERE id=?',(dumps(d),d['status'],expected,actual,stamp,oid))
    event(con,actor,action,{'status':d['status']},batch_id,oid)

def approve(batch_id,selected,actor):
    if not selected or len(selected)!=len(set(selected)):raise HTTPException(400,'반영할 주문행을 선택해 주세요.')
    try:
        with connect() as con:
            transaction(con)
            batch=con.execute('SELECT * FROM ax_batches WHERE id=?',(batch_id,)).fetchone()
            if not batch:raise HTTPException(404,'업로드 내역이 없습니다.')
            if batch['status']=='approved':return {'ok':True,'already_approved':True}
            preview=review_batch(con,batch_id);lookup={r['id']:r for r in preview}
            if all(i in lookup and lookup[i]['outcome']=='applied' for i in selected):return {'ok':True,'already_approved':True}
            if any(i not in lookup or lookup[i]['outcome']!='ready' for i in selected):raise ValueError('반영할 수 없는 행이 포함되어 있습니다. 다시 검토해 주세요.')
            # Same deterministic order as preview; all selected rows commit or none do.
            for row in preview:
                if row['id'] in selected:
                    apply_order(con,row['data'],actor,batch_id)
                    con.execute("UPDATE ax_rows SET outcome='applied',error='' WHERE id=?",(row['id'],))
                elif row['outcome']!='invalid':con.execute('UPDATE ax_rows SET outcome=?,error=? WHERE id=?',(row['outcome'],row['error'],row['id']))
            remaining=any(r['id'] not in selected and r['outcome'] in ('ready','shortage','conflict') for r in preview)
            con.execute('UPDATE ax_batches SET status=?,approved_at=? WHERE id=?',('partial' if remaining else 'approved',now(),batch_id));event(con,actor,'approve',{'rows':len(selected)},batch_id);con.commit()
        return {'ok':True,'applied':len(selected)}
    except ValueError as exc:
        with connect() as con:event(con,actor,'approval_failed',{'error':str(exc)},batch_id)
        raise HTTPException(409,str(exc)) from exc
