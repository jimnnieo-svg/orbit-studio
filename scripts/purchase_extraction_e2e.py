import json,base64,time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];F=ROOT/'tests/fixtures/purchases';OUT=ROOT/'docs/evidence';BASE='http://127.0.0.1:5188'
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='chrome',headless=True);c=b.new_context(viewport={'width':1440,'height':1000});p=c.new_page();errors=[];p.on('pageerror',lambda e:errors.append(str(e)));p.goto(BASE+'/signin-with-chatgpt?return_to=/',timeout=90000);p.wait_for_timeout(2000)
 result=p.evaluate('''async()=>{const m=await import('/app/purchase-reader.ts');return Object.keys(m)}''');print(result,flush=True)
 expected=json.loads((F/'expected.json').read_text(encoding='utf-8'));results=[]
 for name,truth in expected.items():
  start=time.perf_counter();r=p.evaluate('''async({name,b64})=>{const {readDocuments}=await import('/app/purchase-reader.ts'),{tableOrders}=await import('/lib/purchase-tables.ts');const f=new File([Uint8Array.from(atob(b64),c=>c.charCodeAt(0))],name);const ds=await readDocuments([f],{language:'kor+eng',categories:[],products:[],rules:[],knownCaptures:[]},()=>{});for(const d of ds)if(d.sheets)d.orders=d.sheets.flatMap(t=>tableOrders(t,t.mapping,d.hash,null,[],[],[]).orders);return ds.map(d=>({error:d.error,kind:d.kind,textPages:d.textPages,ocrPages:d.ocrPages,duplicatePages:d.duplicatePages,orders:d.orders?.map(o=>({...o,lines:o.lines.map(({source,photo,...l})=>l)}))}))}''',{'name':name,'b64':base64.b64encode((F/name).read_bytes()).decode()});elapsed=time.perf_counter()-start
  actual=[[l['name'],l['qty'],l['paid_minor']] for d in r for o in d.get('orders',[]) for l in o['lines']];result={'file':name,'seconds':round(elapsed,3),'expected':truth,'actual':actual,'exact':actual==truth,'documents':r};results.append(result);print(name,result['exact'],actual,[(d.get('error'),d.get('textPages'),d.get('ocrPages')) for d in r],flush=True)
 (OUT/'purchase-extraction.json').write_text(json.dumps({'results':results,'page_errors':errors},ensure_ascii=False,indent=2),encoding='utf-8');b.close()
