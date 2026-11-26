"""Start a local, synthetic-only AX preview without reading the user's .env or DB."""
import argparse
import json
import os
import secrets
import sys
import threading
import webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8770);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args()
    from argon2 import PasswordHasher
    folder=ROOT/'browser_test_data'/'ax-demo'
    if folder.exists() and not (folder/'SIMULATION_ONLY').exists():raise SystemExit('Refusing to reuse a folder without the simulation marker.')
    folder.mkdir(parents=True,exist_ok=True);(folder/'SIMULATION_ONLY').write_text('Synthetic AX demo only',encoding='utf-8')
    password=secrets.token_urlsafe(14);hashed=PasswordHasher().hash(password)
    for key in ('DATABASE_URL','S3_ENDPOINT_URL','S3_BUCKET','S3_ACCESS_KEY_ID','S3_SECRET_ACCESS_KEY'):os.environ.pop(key,None)
    base=f'http://127.0.0.1:{args.port}'
    os.environ.update(ORBIT_IGNORE_DOTENV='1',ORBIT_DATA_DIR=str(folder/'data'),ORBIT_MODE='local',ORBIT_STORAGE='local',OPENAI_API_KEY='',ORBIT_ADMIN_USER='owner',ORBIT_ADMIN_PASSWORD_HASH=hashed,ORBIT_PUBLIC_URL=base,ORBIT_AX_USERS_JSON=json.dumps({r:{'password_hash':hashed,'role':r} for r in ('md','marketing','cs')}))
    from app.db import init_db,connect,now
    from app.ax_db import init_ax_db
    init_db();init_ax_db()
    with connect() as con:
        for sku,option,stock,price in [('BLUE','블루',5,3000),('PINK','핑크',3,5000)]:
            if not con.execute('SELECT id FROM products WHERE sku=?',(sku,)).fetchone():
                con.execute('INSERT INTO products(name,sku,options,stock,sale_price,purchase_cost,inbound_shipping_unit,packaging_cost,fee_rate,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',('ORBIT '+option+' 가상 소품',sku,option,stock,price,1200,150,100,3,now(),now()))
    print('\nORBIT STUDIO / AX SIMULATION\n'+base+'/ax\n')
    print('Accounts: owner (admin), md, marketing, cs\nSession password: '+password)
    print('Sample files: '+str(ROOT/'tests'/'fixtures'/'ax'))
    print('Existing demo records are preserved. No paid API or cloud connection.\n')
    if not args.no_browser:threading.Timer(2,lambda:webbrowser.open(base+'/ax')).start()
    import uvicorn
    uvicorn.run('app.main:app',host='127.0.0.1',port=args.port)

if __name__=='__main__':main()
