import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import Counter
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from app.main import app
from app.db import connect
from app.order_files import read_table, export_xlsx, export_csv
from app.orders import mapping_for

FIXTURES=Path(__file__).parent/'fixtures'/'ax'

@pytest.fixture
def ax(client,monkeypatch):
    hashed=PasswordHasher(time_cost=2,memory_cost=19456).hash('test-password')
    monkeypatch.setenv('ORBIT_ADMIN_USER','owner')
    monkeypatch.setenv('ORBIT_ADMIN_PASSWORD_HASH',hashed)
    monkeypatch.setenv('ORBIT_AX_USERS_JSON',json.dumps({r:{'password_hash':hashed,'role':r} for r in ('md','marketing','cs')}))
    client.headers['Origin']='http://testserver'
    assert client.post('/api/auth/login',json={'username':'owner','password':'test-password'}).status_code==200
    for sku,option,stock,price in [('BLUE','블루',5,3000),('PINK','핑크',3,5000)]:
        assert client.post('/api/products',json={'name':sku+' 가상 소품','sku':sku,'options':option,'stock':stock,'sale_price':price,'purchase_cost':1200,'inbound_shipping_unit':150,'packaging_cost':100,'fee_rate':3}).status_code==200
    return client


def stage(client,entries=None):
    if entries is None:entries=[(p.name,p.read_bytes(),p.stem) for p in sorted(FIXTURES.glob('channel*')) if p.suffix in ('.csv','.xlsx')]
    files=[];settings=[]
    for name,content,channel in entries:
        headers,_=read_table(name,content)
        settings.append({'channel':channel,'mapping':mapping_for(headers)})
        files.append(('files',(name,content,'application/octet-stream')))
    response=client.post('/api/ax/imports',files=files,data={'settings':json.dumps(settings)})
    assert response.status_code==200,response.text
    return response.json()


def one(order='ONE',qty=1,sku='BLUE',option='블루',channel='TEST',status='paid',price=3000,actual=''):
    headers=['order_id','line_id','sku','option','qty','unit_price','fee_rate','status','actual_settlement']
    data=export_csv(headers,[[order,'1',sku,option,qty,price,3,status,actual]])
    return [('test.csv',data,channel)]


def approve(client,b):
    ids=[r['id'] for r in b['rows'] if r['outcome']=='ready']
    return client.post('/api/ax/imports/'+b['batch']['id']+'/approve',json={'row_ids':ids})


def stock(client):return {p['sku']:p['stock'] for p in client.get('/api/products').json()}


def test_three_file_review_approve_export(ax):
    b=stage(ax)
    assert Counter(r['outcome'] for r in b['rows'])=={'ready':4,'duplicate':1,'invalid':3,'conflict':2,'shortage':1}
    assert stock(ax)=={'BLUE':5,'PINK':3}
    assert approve(ax,b).status_code==200
    assert stock(ax)=={'BLUE':1,'PINK':1}
    orders=ax.get('/api/ax/orders').json();assert len(orders)==4
    assert sum(o['expected_settlement'] for o in orders)==23205
    assert all(o['actual_settlement'] is None for o in orders)
    sale=next(o for o in orders if o['order_id']=='A001')
    assert next(s for s in ax.get('/api/sales').json() if s['id']==sale['sale_id'])['profit']==2935
    output=ax.get('/api/ax/imports/'+b['batch']['id']+'/export?format=xlsx')
    headers,data=read_table('result.xlsx',output.content)
    assert len(data)==11 and '实정산액' not in headers and '실정산액' in headers
    assert sum(r['처리결과']=='applied' for _,r in data)==4
    assert ax.get('/api/ax/imports/'+b['batch']['id']+'/export?format=csv').content.startswith(b'\xef\xbb\xbf')


def test_reupload_identical_file_and_repeat_approval(ax):
    b=stage(ax,one());assert approve(ax,b).status_code==200
    assert approve(ax,b).json()['already_approved']
    again=stage(ax,one());assert again['duplicate_files'] and not again['rows']
    assert stock(ax)['BLUE']==4


def test_renamed_file_hash_dedup(ax):
    entry=one()[0];stage(ax,[entry]);again=stage(ax,[('renamed.csv',entry[1],entry[2])]);assert len(again['duplicate_files'])==1


def test_same_order_new_file_detected(ax):
    b=stage(ax,one());approve(ax,b)
    name,data,channel=one()[0];b=stage(ax,[(name,data+b'\n',channel)])
    assert b['rows'][0]['outcome']=='duplicate'


def test_same_order_conflicting_amount(ax):
    approve(ax,stage(ax,one()));b=stage(ax,one(price=4000));assert b['rows'][0]['outcome']=='conflict'


def test_mapping_saved(ax):
    headers,_=read_table('a.csv',(FIXTURES/'channelA.csv').read_bytes());mapping=mapping_for(headers)
    assert ax.put('/api/ax/mappings',json={'channel':'custom','mapping':mapping}).status_code==200
    assert ax.get('/api/ax/mappings').json()['mappings']['custom']==mapping
    assert ax.put('/api/ax/mappings',json={'channel':'custom','mapping':{'sku':'상품코드'}}).status_code==400


def test_concurrent_same_batch_exactly_once(ax):
    b=stage(ax,one(qty=2))
    with ThreadPoolExecutor(2) as pool:result=list(pool.map(lambda _:approve(ax,b).status_code,range(2)))
    assert result==[200,200];assert stock(ax)['BLUE']==3
    assert len(ax.get('/api/ax/orders').json())==1


def test_concurrent_last_stock_two_batches(ax):
    b1=stage(ax,one(order='LAST1',qty=5));b2=stage(ax,one(order='LAST2',qty=5))
    with ThreadPoolExecutor(2) as pool:codes=list(pool.map(lambda b:approve(ax,b).status_code,[b1,b2]))
    assert sorted(codes)==[200,409];assert stock(ax)['BLUE']==0
    assert len(ax.get('/api/ax/orders').json())==1


def test_approval_rollback_after_stock_change(ax):
    b=stage(ax);ax.post('/api/stock/adjust',json={'product_id':1,'change':-5,'reason':'동시 판매'})
    assert approve(ax,b).status_code==409
    assert stock(ax)['PINK']==3 and not ax.get('/api/ax/orders').json()
    assert any(e['action']=='approval_failed' for e in ax.get('/api/ax/imports/'+b['batch']['id']).json()['events'])


def test_invalid_row_in_approval_rejected_atomically(ax):
    b=stage(ax);response=ax.post('/api/ax/imports/'+b['batch']['id']+'/approve',json={'row_ids':[r['id'] for r in b['rows']]})
    assert response.status_code==409 and stock(ax)=={'BLUE':5,'PINK':3}


def test_cancel_restore_once_and_legacy_guard(ax):
    approve(ax,stage(ax,one(qty=2)));o=ax.get('/api/ax/orders').json()[0]
    assert ax.post(f"/api/sales/{o['sale_id']}/cancel").status_code==409
    body={'status':'cancelled','version':o['version'],'reason':'고객 취소 요청'}
    assert ax.post(f"/api/ax/orders/{o['id']}/status",json=body).status_code==200
    assert ax.post(f"/api/ax/orders/{o['id']}/status",json=body).status_code==409
    assert stock(ax)['BLUE']==5
    assert ax.get('/api/ax/orders').json()[0]['expected_settlement']==0


def test_return_after_shipment(ax):
    approve(ax,stage(ax,one()));o=ax.get('/api/ax/orders').json()[0]
    url=f"/api/ax/orders/{o['id']}/status"
    assert ax.post(url,json={'status':'returned','version':1,'reason':'아직 발송 안 함'}).status_code==409
    assert ax.post(url,json={'status':'shipped','version':1,'reason':'택배 인계'}).status_code==200
    assert ax.post(url,json={'status':'returned','version':2,'reason':'반품 검수 후 정상 재입고'}).status_code==200
    assert stock(ax)['BLUE']==5
    assert ax.get('/api/dashboard').json()['sales']['profit']==0


def test_cancel_from_new_channel_file(ax):
    approve(ax,stage(ax,one()));b=stage(ax,one(status='cancelled'));assert approve(ax,b).status_code==200;assert stock(ax)['BLUE']==5


def test_settlement_does_not_change_expected_or_profit(ax):
    approve(ax,stage(ax,one()));o=ax.get('/api/ax/orders').json()[0];profit=ax.get('/api/dashboard').json()['sales']['profit']
    assert ax.put(f"/api/ax/orders/{o['id']}/settlement",json={'actual_settlement':2800,'version':1}).status_code==200
    updated=ax.get('/api/ax/orders').json()[0];assert updated['actual_settlement']==2800 and updated['expected_settlement']==2910
    assert ax.get('/api/dashboard').json()['sales']['profit']==profit


def test_cost_snapshot_survives_edit(ax):
    approve(ax,stage(ax,one()));before=ax.get('/api/sales').json()[0]
    p=ax.get('/api/products/1').json();p['purchase_cost']=9000
    assert ax.put('/api/products/1',json=p).status_code==200
    assert ax.get('/api/sales').json()[0]['profit']==before['profit']


@pytest.mark.parametrize('role,allowed,denied',[('cs','/orders','/products'),('marketing','/products','/orders'),('md','/imports',None)])
def test_department_permissions(ax,role,allowed,denied):
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver'
        assert c.post('/api/ax/login',json={'username':role,'password':'test-password'}).status_code==200
        assert c.get('/api/ax'+allowed).status_code==200
        if denied:assert c.get('/api/ax'+denied).status_code==403
        assert c.get('/api/products').status_code==401
        if role in ('cs','marketing'):assert c.post('/api/ax/imports/nope/approve',json={'row_ids':['x']}).status_code==403


def test_cs_finances_redacted(ax):
    approve(ax,stage(ax,one()))
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver';c.post('/api/ax/login',json={'username':'cs','password':'test-password'})
        row=c.get('/api/ax/orders').json()[0]
        assert 'data' not in row and 'actual_settlement' not in row and 'sale_id' not in row


def test_unauthenticated_and_csrf(ax):
    with TestClient(app) as c:
        assert c.get('/api/ax/orders').status_code==401
        assert c.post('/api/ax/login',json={'username':'owner','password':'test-password'}).status_code==403
    assert ax.post('/api/ax/imports/xxx/approve',json={'row_ids':['x']},headers={'Origin':'https://evil.invalid'}).status_code==403


def test_reconnect_persistent_data(ax):
    approve(ax,stage(ax,one()))
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver';c.post('/api/ax/login',json={'username':'owner','password':'test-password'})
        assert c.get('/api/ax/orders').json()[0]['order_id']=='ONE'


def test_csv_cp949_and_formula_neutralization():
    headers,records=read_table('k.csv','주문번호,수량\n00001,2\n'.encode('cp949'));assert records[0][1]['주문번호']=='00001'
    content=export_csv(['주문번호'],[['=1+1']]).decode('utf-8-sig');assert "'=1+1" in content
    _,rows=read_table('safe.xlsx',export_xlsx(['id'],[['=1+1']]));assert rows[0][1]['id']=='=1+1'


def test_excel_formula_rejected_as_input(ax):
    import zipfile
    content=export_xlsx(['order_id','line_id','sku','qty','unit_price','fee_rate','status'],[['F','1','BLUE',1,3000,3,'paid']]);inp=io.BytesIO(content);out=io.BytesIO()
    with zipfile.ZipFile(inp) as src,zipfile.ZipFile(out,'w') as dest:
        for name in src.namelist():
            data=src.read(name)
            if name.endswith('sheet1.xml'):data=data.replace(b'<c r="D2"><v>1</v></c>',b'<c r="D2"><f>1+1</f><v>2</v></c>')
            dest.writestr(name,data)
    b=stage(ax,[('formula.xlsx',out.getvalue(),'FORMULA')]);assert b['rows'][0]['outcome']=='invalid'


def test_unknown_columns_not_stored(ax):
    name,data,ch=one()[0];text=data.decode('utf-8-sig').splitlines();text[0]+=',customer_phone';text[1]+=',SIMULATED_PRIVATE'
    b=stage(ax,[(name,'\n'.join(text).encode(),ch)]);assert 'SIMULATED_PRIVATE' not in json.dumps(b)


def test_duplicate_headers_and_oversized_files():
    with pytest.raises(ValueError):read_table('a.csv',b'a,a\n1,2')
    with pytest.raises(ValueError):read_table('a.csv',b'x'*(5*1024*1024+1))


def test_product_exports_only_verified_facts(ax):
    response=ax.get('/api/ax/products/export?channel=당근&ids=1')
    _,rows=read_table('products.xlsx',response.content)
    assert len(rows)==1 and rows[0][1]['상품코드']=='BLUE'
    assert 'cm' not in rows[0][1]['판매문구']

def test_cancellation_uses_original_product_after_sku_edit(ax):
    approve(ax,stage(ax,one()));o=ax.get('/api/ax/orders').json()[0]
    p=ax.get('/api/products/1').json();p['sku']='RENAMED';ax.put('/api/products/1',json=p)
    assert ax.post(f"/api/ax/orders/{o['id']}/status",json={'status':'cancelled','version':1,'reason':'주문 취소'}).status_code==200
    assert ax.get('/api/products/1').json()['stock']==5


def test_login_rate_limit_and_logout(ax):
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver'
        for _ in range(5):assert c.post('/api/ax/login',json={'username':'cs','password':'wrong'}).status_code==401
        assert c.post('/api/ax/login',json={'username':'cs','password':'test-password'}).status_code==429
    with connect() as con:con.execute("UPDATE ax_guard SET failures=0,locked_until='' WHERE id='login'")
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver';c.post('/api/ax/login',json={'username':'cs','password':'test-password'})
        assert c.post('/api/ax/logout').status_code==200
        assert c.get('/api/ax/orders').status_code==401

def test_conflicting_duplicate_within_one_batch(ax):
    data=export_csv(['order_id','line_id','sku','option','qty','unit_price','fee_rate','status'],[['SAME','1','BLUE','블루',1,3000,3,'paid'],['SAME','1','BLUE','블루',2,3000,3,'paid']])
    b=stage(ax,[('conflict.csv',data,'TEST')]);assert [r['outcome'] for r in b['rows']]==['ready','conflict']

def test_partial_approval_can_resume_and_retry_safely(ax):
    data=export_csv(['order_id','line_id','sku','option','qty','unit_price','fee_rate','status'],[['PART1','1','BLUE','블루',1,3000,3,'paid'],['PART2','1','PINK','핑크',1,5000,3,'paid']])
    b=stage(ax,[('partial.csv',data,'TEST')]);url='/api/ax/imports/'+b['batch']['id']
    first=b['rows'][0]['id'];second=b['rows'][1]['id']
    assert ax.post(url+'/approve',json={'row_ids':[first]}).status_code==200
    assert ax.get(url).json()['batch']['status']=='partial'
    assert ax.post(url+'/approve',json={'row_ids':[first]}).json()['already_approved']
    assert ax.post(url+'/approve',json={'row_ids':[second]}).status_code==200
    assert ax.get(url).json()['batch']['status']=='approved'
    assert stock(ax)=={'BLUE':4,'PINK':2}


def test_ax_profit_snapshot_and_settlement_permissions(ax):
    approve(ax,stage(ax,one()))
    total=ax.get('/api/ax/summary').json()
    assert total['expected_profit']==1460 and total['actual_profit'] is None
    o=ax.get('/api/ax/orders').json()[0]
    ax.put(f"/api/ax/orders/{o['id']}/settlement",json={'actual_settlement':2800,'version':1})
    p=ax.get('/api/products/1').json();p['purchase_cost']=9000;ax.put('/api/products/1',json=p)
    total=ax.get('/api/ax/summary').json()
    assert total['expected_profit']==1460 and total['actual_profit']==1350
    assert total['settled_orders']==1 and total['unsettled_orders']==0
    ax.post(f"/api/ax/orders/{o['id']}/status",json={'status':'cancelled','version':2,'reason':'취소 확인'})
    assert ax.get('/api/ax/summary').json()['expected_profit']==0
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver';c.post('/api/ax/login',json={'username':'cs','password':'test-password'})
        assert c.get('/api/ax/summary').status_code==403


def test_md_receipt_cas_prevents_repeat_and_updates_shortage(ax):
    b=stage(ax,one(qty=6));assert b['rows'][0]['outcome']=='shortage'
    with TestClient(app) as c:
        c.headers['Origin']='http://testserver';c.post('/api/ax/login',json={'username':'md','password':'test-password'})
        body={'qty':2,'expected_stock':5,'reason':'입고 검수'}
        assert c.post('/api/ax/products/1/receive',json=body).status_code==200
        assert c.post('/api/ax/products/1/receive',json=body).status_code==409
    b=ax.get('/api/ax/imports/'+b['batch']['id']).json()
    assert b['rows'][0]['outcome']=='ready';assert approve(ax,b).status_code==200
    assert stock(ax)['BLUE']==1


def test_portable_backup_restores_ax_history_without_sessions(ax,tmp_path,monkeypatch):
    from app.operations import backup,restore,inspect_bundle
    b=stage(ax);approve(ax,b)
    with connect() as con:
        before={t:[dict(v) for v in con.execute('SELECT * FROM '+t+' ORDER BY id')] for t in ('ax_orders','ax_rows','ax_events')}
    bundle=tmp_path/'ax.zip';backup(bundle)
    manifest=inspect_bundle(bundle)
    assert manifest['format']==2 and 'ax_sessions' not in manifest['tables']
    monkeypatch.setenv('ORBIT_DATA_DIR',str(tmp_path/'restored'))
    assert restore(bundle,apply=True)['restored']
    with connect() as con:
        for table,expected in before.items():assert [dict(v) for v in con.execute('SELECT * FROM '+table+' ORDER BY id')]==expected
        assert con.execute('SELECT COUNT(*) FROM ax_sessions').fetchone()[0]==0
    assert ax.get('/api/products').status_code==401
    assert ax.post('/api/auth/login',json={'username':'owner','password':'test-password'}).status_code==200
    assert stock(ax)=={'BLUE':1,'PINK':1}
    with pytest.raises(ValueError,match='not empty'):restore(bundle,apply=True)
