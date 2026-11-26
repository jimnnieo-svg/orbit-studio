import {purchaseAPI} from './purchase-service';
import {categoriesAPI,validateCatalogProduct} from './catalog';
import {shopAPI,expireReservations} from './shop-service';
import { z } from 'zod';
import {authorize,allow,reply as accessReply,boundedJSON} from './access';
import {axAPI} from './ax-service';
import {backupAPI} from './split-backup';
import { Fault, productInput, templateInput, saleInput, financials, listing, sha256, defaultTemplate } from './commerce';
type Env = {DB?:D1Database; BUCKET?:R2Bucket; ORBIT_ADMIN_ID?:string; ORBIT_DATA_MODE?:string};
const uid=z.string().uuid();
const now=()=>new Date().toISOString();
const reply=(value:unknown,status=200)=>Response.json(value,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
const MAX_FILE=6*1024*1024, MAX_BACKUP=12*1024*1024;
const tableNames=['products','templates','assets','sales','movements','drafts'] as const;
async function json(request:Request,max=100000) {return JSON.parse(await limitedText(request,max));}
async function limitedText(request:Request,max:number) {
 const reader=request.body?.getReader(); if(!reader) throw new Fault(400,'내용이 없습니다.');
 const chunks:Uint8Array[]=[];let count=0;
 for(;;){const {value,done}=await reader.read();if(done)break;count+=value.length;if(count>max){await reader.cancel();throw new Fault(413,'허용 용량을 초과했습니다.');}chunks.push(value);}
 const all=new Uint8Array(count);let i=0;for(const c of chunks){all.set(c,i);i+=c.length;}return new TextDecoder().decode(all);
}
async function limitedBytes(request:Request,max:number) {
 const reader=request.body?.getReader();if(!reader)throw new Fault(400,'사진을 선택해 주세요.');let size=0;const chunks:Uint8Array[]=[];
 for(;;){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>max){await reader.cancel();throw new Fault(413,'사진은 6MB 이하로 올려 주세요.');}chunks.push(value);}
 const bytes=new Uint8Array(size);let p=0;for(const c of chunks){bytes.set(c,p);p+=c.length;}return bytes;
}
function imageMime(b:Uint8Array) {
 if(b.length>24&&b[0]===137&&b[1]===80&&b[2]===78&&b[3]===71&&b[4]===13&&b[5]===10&&b[6]===26&&b[7]===10)return 'image/png';
 if(b.length>4&&b[0]===255&&b[1]===216&&b[2]===255)return 'image/jpeg';
 if(b.length>12&&new TextDecoder().decode(b.slice(0,4))==='RIFF'&&new TextDecoder().decode(b.slice(8,12))==='WEBP')return 'image/webp';
 throw new Fault(400,'PNG, JPG, WebP 사진만 지원합니다.');
}
const decode=(row:any)=>({...row,data:JSON.parse(row.data)});
async function product(db:D1Database,id:string) {const row=await db.prepare('SELECT * FROM products WHERE id=?').bind(uid.parse(id)).first<any>();if(!row)throw new Fault(404,'상품을 찾을 수 없습니다.');return decode(row);}
async function template(db:D1Database) {const r=await db.prepare("SELECT * FROM templates WHERE id='brand'").first<any>();return r?decode(r):{id:'brand',data:defaultTemplate,locked:0,version:0};}
async function sameRetry(db:D1Database,id:string,kind:'sales'|'movements',body:any) {
 const old=await db.prepare(`SELECT * FROM ${kind} WHERE id=?`).bind(id).first<any>();
 if(!old)return null;
 if(kind==='sales'&&JSON.stringify(JSON.parse(old.data).request)!==JSON.stringify(body))throw new Fault(409,'동일 요청 번호의 내용이 다릅니다.');
 if(kind==='movements'&&(old.product_id!==body.product_id||old.qty!==body.qty||old.reason!==body.reason))throw new Fault(409,'동일 요청 번호의 내용이 다릅니다.');
 return old;
}
export async function handle(request:Request,env:Env,dev=false):Promise<Response> {
 try {
 if(new URL(request.url).pathname.startsWith('/api/shop/'))return await shopAPI(request,env,dev,new URL(request.url).pathname.slice(5).split('/'));
 if(request.method==='GET'&&new URL(request.url).pathname==='/api/identity'){const id=request.headers.get('oai-authenticated-user-id');if(!id)throw new Fault(401,'로그인이 필요합니다.');return reply({id});}
 const actor=await authorize(request,env,dev);
 const url=new URL(request.url), path=url.pathname.replace(/^\/api\/?/,'').split('/'),method=request.method;
 if(!['GET','HEAD'].includes(method)){
  if(request.headers.get('Origin')!==url.origin||request.headers.get('X-Orbit-Request')!=='1')throw new Fault(403,'허용되지 않은 요청입니다.');
 }
 if(!env.DB||!env.BUCKET)throw new Fault(503,'저장소 연결이 필요합니다.');
 const db=env.DB,bucket=env.BUCKET;
 if(['backups','restores'].includes(path[0])){allow(actor,'admin');return await backupAPI(request,db,bucket,actor,path);}
 if(!['GET','HEAD'].includes(method)&&await db.prepare("SELECT 1 FROM restore_jobs WHERE status='staging'").first())throw new Fault(409,'복원이 진행 중입니다. 복원을 완료하거나 취소한 뒤 작업하세요.');
 await expireReservations(db);
 if(path[0]==='purchases')return await purchaseAPI(request,db,actor,path);
 if(path[0]==='categories'&&method==='POST')return await categoriesAPI(request,db,actor);
 if(path[0]==='ax')return await axAPI(request,db,actor,path);
 if(path[0]==='members'){
  allow(actor,'admin');
  if(method==='GET')return reply({owner:env.ORBIT_ADMIN_ID||(dev?'local_seedy':''),members:(await db.prepare('SELECT * FROM members ORDER BY name').all()).results});
  const b=z.object({id:z.string().min(1).max(200),role:z.enum(['admin','md','marketing','cs','disabled']),name:z.string().trim().min(1).max(80),revision:z.number().int().nonnegative()}).strict().parse(await boundedJSON(request));
  if(b.id===(env.ORBIT_ADMIN_ID||(dev?'local_seedy':'')))throw new Fault(400,'기본 관리자는 변경할 수 없습니다.');
  const changed=b.revision===0?await db.prepare('INSERT OR IGNORE INTO members(id,role,name) VALUES(?,?,?)').bind(b.id,b.role,b.name).run():await db.prepare('UPDATE members SET role=?,name=?,revision=revision+1 WHERE id=? AND revision=?').bind(b.role,b.name,b.id,b.revision).run();
  if(!changed.meta.changes)throw new Fault(409,'권한 설정이 변경되었습니다. 다시 조회하세요.');return reply({ok:true});
 }
 if(path[0]==='state'){}else if(path[0]==='assets'||path[0]==='drafts')allow(actor,'admin','md','marketing');else if(path[0]==='products'||path[0]==='stock'||path[0]==='sales')allow(actor,'admin','md');else allow(actor,'admin');

 if(method==='GET'&&path[0]==='state') {
  const results=await db.batch(tableNames.map(t=>db.prepare(`SELECT * FROM ${t} ORDER BY ${t==='products'?'created DESC,id DESC':'rowid DESC'}`)));
  const data:any={};tableNames.forEach((t,i)=>{data[t]=results[i].results.map((r:any)=>r.data?decode(r):r);});
  data.template=data.templates[0]||{id:'brand',data:defaultTemplate,locked:0,version:0};delete data.templates;
  data.summary=data.sales.filter((s:any)=>s.status==='complete').reduce((a:any,s:any)=>({revenue:a.revenue+s.data.revenue,profit:a.profit+s.data.profit}),{revenue:0,profit:0});
  data.user=actor;data.categories=actor.role==='cs'?[]:(await db.prepare('SELECT * FROM catalog_categories ORDER BY name').all()).results;
  const expected=actor.role==='admin'||actor.role==='md'?(await db.prepare("SELECT product_id,SUM(qty) qty FROM purchase_lines WHERE status='expected' GROUP BY product_id").all<any>()).results:[];
  const reservations=(await db.prepare('SELECT product_id,SUM(qty) qty FROM shop_reservations GROUP BY product_id').all<any>()).results;
  for(const p of data.products){p.reserved=reservations.find(r=>r.product_id===p.id)?.qty||0;p.available=p.stock-p.reserved;p.expected=expected.find(r=>r.product_id===p.id)?.qty||0;}

  if(actor.role==='cs'){data.products=[];data.assets=[];data.sales=[];data.movements=[];data.drafts=[];data.summary={revenue:0,profit:0};}
  if(actor.role==='marketing'){for(const p of data.products)for(const k of ['purchase_cost','inbound_shipping_unit','packaging_cost','fee_bps'])delete p.data[k];data.sales=[];data.movements=[];data.summary={revenue:0,profit:0};data.assets=data.assets.map((a:any)=>({...a,data:{source_id:a.data.source_id}}));}
  return reply(data);
 }
 if(path[0]==='products'&&method==='POST'){
  const {stock,...rest}=await json(request);const p=productInput.parse(rest);await validateCatalogProduct(db,p);z.number().int().min(0).max(1000000).parse(stock);
  const id=crypto.randomUUID();await db.prepare('INSERT INTO products(id,data,stock,created) VALUES(?,?,?,?)').bind(id,JSON.stringify(p),stock,now()).run();return reply(await product(db,id),201);
 }
 if(path[0]==='products'&&path[1]&&method==='PUT'){
  const {revision,...body}=await json(request);const p=productInput.parse(body);await validateCatalogProduct(db,p,path[1]);z.number().int().positive().parse(revision);
  const r=await db.prepare('UPDATE products SET data=?,revision=revision+1 WHERE id=? AND revision=?').bind(JSON.stringify(p),uid.parse(path[1]),revision).run();
  if(!r.meta.changes)throw new Fault(409,'다른 작업에서 상품이 변경되었습니다. 새로 불러와 주세요.');return reply(await product(db,path[1]));
 }
 if(path[0]==='stock'&&method==='POST'){
  const b=z.object({id:uid,product_id:uid,qty:z.number().int().min(1).max(100000),reason:z.string().trim().min(1).max(120)}).strict().parse(await json(request));
  if(await sameRetry(db,b.id,'movements',b))return reply({ok:true});
  await db.prepare('INSERT OR IGNORE INTO movements(id,product_id,qty,reason,created) VALUES(?,?,?,?,?)').bind(b.id,b.product_id,b.qty,b.reason,now()).run();
  await sameRetry(db,b.id,'movements',b);return reply({ok:true});
 }
 if(path[0]==='sales'&&!path[1]&&method==='POST'){
  const b=saleInput.parse(await json(request));const old=await sameRetry(db,b.id,'sales',b);if(old)return reply(decode(old));
  const p=await product(db,b.product_id);if(p.data.archived)throw new Fault(409,'보관한 상품은 판매할 수 없습니다.');const data={...financials(p.data,b),request:b,product:p.data};
  const result=await db.prepare("INSERT OR IGNORE INTO sales(id,product_id,qty,data,status,created) SELECT ?,id,?,?,'complete',? FROM products WHERE id=? AND stock>=? AND revision=?").bind(b.id,b.qty,JSON.stringify(data),now(),b.product_id,b.qty,p.revision).run();
  const retry=await sameRetry(db,b.id,'sales',b);if(!retry||!result.success)throw new Fault(409,'재고가 부족하거나 상품이 변경되었습니다. 확인 후 다시 판매해 주세요.');return reply(decode(retry),201);
 }
 if(path[0]==='sales'&&path[2]==='cancel'&&method==='POST'){
  const id=uid.parse(path[1]);if(await db.prepare('SELECT 1 FROM ax_orders WHERE sale_id=?').bind(id).first()||await db.prepare('SELECT 1 FROM shop_lines WHERE sale_id=?').bind(id).first())throw new Fault(409,'주문 화면에서 취소·반품 처리하세요.');const r=await db.prepare("UPDATE sales SET status='cancelled' WHERE id=? AND status='complete'").bind(id).run();
  if(!r.meta.changes&&!await db.prepare('SELECT id FROM sales WHERE id=?').bind(id).first())throw new Fault(404,'판매 기록이 없습니다.');return reply({ok:true});
 }
 if(path[0]==='template'&&method==='PUT'){
  const {version,...body}=await json(request);const data=templateInput.parse(body);z.number().int().min(0).parse(version);
  let r;if(version===0)r=await db.prepare("INSERT OR IGNORE INTO templates(id,data,locked,version) VALUES('brand',?,0,1)").bind(JSON.stringify(data)).run();
  else r=await db.prepare("UPDATE templates SET data=?,version=version+1 WHERE id='brand' AND locked=0 AND version=?").bind(JSON.stringify(data),version).run();
  if(!r.meta.changes)throw new Fault(409,'잠겼거나 변경된 디자인입니다. 다시 확인해 주세요.');return reply(await template(db));
 }
 if(path[0]==='template'&&path[1]==='lock'&&method==='POST'){
  const b=z.object({version:z.number().int().positive(),locked:z.boolean()}).strict().parse(await json(request));
  const r=await db.prepare("UPDATE templates SET locked=?,version=version+1 WHERE id='brand' AND version=?").bind(Number(b.locked),b.version).run();if(!r.meta.changes)throw new Fault(409,'디자인을 먼저 저장해 주세요.');return reply(await template(db));
 }
 if(path[0]==='drafts'&&method==='POST'){
  const b=z.object({product_id:uid,channel:z.enum(['당근','번개장터','스마트스토어']),body:z.string().max(10000).optional()}).strict().parse(await json(request));const p=await product(db,b.product_id);const body=b.body??listing(p.data,b.channel);const id=crypto.randomUUID();
  await db.prepare('INSERT INTO drafts(id,product_id,channel,body,created) VALUES(?,?,?,?,?)').bind(id,b.product_id,b.channel,body,now()).run();return reply({id,body});
 }
 if(path[0]==='assets'&&method==='GET'&&path[1]){
  const row=await db.prepare('SELECT * FROM assets WHERE id=?').bind(uid.parse(path[1])).first<any>();if(!row)throw new Fault(404,'사진이 없습니다.');
  const object=await bucket.get(row.key);if(!object)throw new Fault(503,'사진 파일을 찾을 수 없습니다. 백업을 확인해 주세요.');
  return new Response(object.body,{headers:{'Content-Type':row.mime,'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Disposition':`inline; filename="${row.id}.${row.mime==='image/png'?'png':row.mime==='image/jpeg'?'jpg':'webp'}"`,'X-Content-SHA256':row.hash}});
 }
 if(path[0]==='assets'&&path[2]==='rights'&&method==='POST'){
  allow(actor,'admin','md');const b=z.object({confirmed:z.literal(true)}).strict().parse(await json(request));
  const row=await db.prepare("SELECT * FROM assets WHERE id=? AND kind='original'").bind(uid.parse(path[1])).first<any>();if(!row)throw new Fault(404,'원본 사진이 없습니다.');
  const data=JSON.parse(row.data);if(data.source_class!=='purchase_capture')throw new Fault(400,'구매 캡처 사진이 아닙니다.');data.public_use_approved=b.confirmed;
  await db.prepare('UPDATE assets SET data=? WHERE id=?').bind(JSON.stringify(data),row.id).run();return reply({ok:true});
 }
 if(path[0]==='assets'&&method==='POST'){
  const productId=uid.parse(url.searchParams.get('product'));const p=await product(db,productId);const kind=z.enum(['original','mask','render','thumbnail']).parse(url.searchParams.get('kind'));
  const meta:any=kind==='original'&&url.searchParams.get('capture')==='1'?{source_class:'purchase_capture',public_use_approved:false}:{};
  if(kind!=='original'){
   const source=await db.prepare("SELECT * FROM assets WHERE id=? AND product_id=? AND kind='original'").bind(uid.parse(url.searchParams.get('source')),productId).first<any>();if(!source)throw new Fault(400,'원본 사진이 필요합니다.');
   if(kind!=='thumbnail'&&JSON.parse(source.data).source_class==='purchase_capture'&&!JSON.parse(source.data).public_use_approved)throw new Fault(403,'구매 캡처 사진은 내부 관리용입니다. 사용 권한을 확인한 뒤 제작을 승인하세요.');
   const object=await bucket.get(source.key);if(!object||await sha256(await object.arrayBuffer())!==source.hash)throw new Fault(409,'원본 사진 무결성 검사가 실패했습니다.');meta.source_id=source.id;meta.source_sha256=source.hash;
   if(kind==='render'){
    const t=await template(db);if(!t.locked||String(t.version)!==url.searchParams.get('version'))throw new Fault(409,'최신 디자인을 확정·잠근 후 제작해 주세요.');
    const mask=await db.prepare("SELECT * FROM assets WHERE id=? AND product_id=? AND kind='mask'").bind(uid.parse(url.searchParams.get('mask')),productId).first<any>();if(!mask||JSON.parse(mask.data).source_id!==source.id)throw new Fault(400,'검수한 마스크를 먼저 저장해 주세요.');
    if(String(p.revision)!==url.searchParams.get('revision'))throw new Fault(409,'상품 정보가 변경되었습니다. 새로 불러온 뒤 제작해 주세요.');
    const maskObject=await bucket.get(mask.key);if(!maskObject||await sha256(await maskObject.arrayBuffer())!==mask.hash)throw new Fault(409,'보정본 무결성 검사가 실패했습니다.');
    meta.product_revision=p.revision;meta.template=t;meta.product=p.data;meta.mask_id=mask.id;meta.mask_sha256=mask.hash;
   }else if(kind==='mask')meta.reviewed=true;
  }
  const bytes=await limitedBytes(request,MAX_FILE),mime=imageMime(bytes);if(kind!=='original'&&mime!=='image/png')throw new Fault(400,'보정·완성 이미지는 PNG만 지원합니다.');
  if(kind==='thumbnail'){const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);if(bytes.length>256*1024||bytes.length<24||view.getUint32(16)>320||view.getUint32(20)>320||!view.getUint32(16)||!view.getUint32(20))throw new Fault(400,'썸네일은 320px·256KB 이하 PNG만 지원합니다.');}
  const hash=await sha256(bytes),dedup=kind==='original'||kind==='thumbnail';
  const digest=await sha256(new TextEncoder().encode(productId+kind+(meta.source_id||'')+hash));
  const id=dedup?`${digest.slice(0,8)}-${digest.slice(8,12)}-4${digest.slice(13,16)}-8${digest.slice(17,20)}-${digest.slice(20,32)}`:crypto.randomUUID();
  const existing=kind==='original'?await db.prepare("SELECT * FROM assets WHERE product_id=? AND kind='original' AND hash=? ORDER BY created LIMIT 1").bind(productId,hash).first<any>():await db.prepare('SELECT * FROM assets WHERE id=?').bind(id).first<any>();if(existing){const stored=await bucket.get(existing.key);if(!stored||await sha256(await stored.arrayBuffer())!==hash)throw new Fault(409,'기존 사진의 무결성을 확인할 수 없습니다. 백업을 확인해 주세요.');return reply({id:existing.id,hash,kind,data:JSON.parse(existing.data)},200);}
  const key=`${kind}/${id}`;await bucket.put(key,bytes,{httpMetadata:{contentType:mime}});
  try {
   const values=[id,productId,kind,key,hash,mime,bytes.length,JSON.stringify(meta),now()];
   const statement=kind==='render'
    ?db.prepare("INSERT INTO assets(id,product_id,kind,key,hash,mime,size,data,created) SELECT ?,?,?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM products WHERE id=? AND revision=?) AND EXISTS(SELECT 1 FROM templates WHERE id='brand' AND locked=1 AND version=?)").bind(...values,productId,p.revision,meta.template.version)
    :db.prepare('INSERT OR IGNORE INTO assets(id,product_id,kind,key,hash,mime,size,data,created) VALUES(?,?,?,?,?,?,?,?,?)').bind(...values);
   const saved=await statement.run();if(!saved.meta.changes&&!dedup)throw new Fault(409,'상품 또는 디자인이 변경되었습니다. 새로 제작해 주세요.');
  } catch(error) { if(!dedup)await bucket.delete(key); throw error; } return reply({id,hash,kind,data:actor.role==='marketing'?{source_id:meta.source_id,mask_id:meta.mask_id}:meta},201);
 }
 if(path[0]==='backup'&&method==='GET'){
  if(await db.prepare('SELECT 1 FROM purchase_suppliers LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_events LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_orders LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_rules LIMIT 1').first()||await db.prepare('SELECT 1 FROM catalog_categories LIMIT 1').first()||await db.prepare('SELECT 1 FROM ax_batches LIMIT 1').first()||await db.prepare('SELECT 1 FROM shop_orders LIMIT 1').first()||await db.prepare('SELECT 1 FROM shop_listings LIMIT 1').first())throw new Fault(409,'주문 이력을 포함하는 분할 백업을 사용하세요.');
  const results=await db.batch(tableNames.map(t=>db.prepare(`SELECT * FROM ${t}`)));const tables:any={};tableNames.forEach((t,i)=>tables[t]=results[i].results);
  if(tables.assets.reduce((a:number,r:any)=>a+r.size,0)>MAX_BACKUP)throw new Fault(413,'이 버전의 통합 백업 한도(사진 합계 12MB)를 초과했습니다. 저장소별 내보내기가 필요합니다.');
  const files:any[]=[];for(const asset of tables.assets){const obj=await bucket.get(asset.key);if(!obj)throw new Fault(409,'누락된 사진이 있어 백업을 중단했습니다.');const bytes=new Uint8Array(await obj.arrayBuffer());if(await sha256(bytes)!==asset.hash)throw new Fault(409,'사진 해시가 달라 백업을 중단했습니다.');let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));files.push({id:asset.id,base64:btoa(binary)});}
  return reply({format:'orbit-sites',version:1,created:now(),tables,files});
 }
 if(path[0]==='restore'&&method==='POST'){
  const b=validateBackup(await json(request,20*1024*1024));
  // Validate every image before writing; restore only into an entirely empty database.
  const files=new Map<string,Uint8Array>();let bytesTotal=0;
  for(const file of b.files){const bytes=Uint8Array.from(atob(file.base64),c=>c.charCodeAt(0));const asset=b.tables.assets.find((a:any)=>a.id===file.id);bytesTotal+=bytes.length;if(!asset||bytes.length!==asset.size||await sha256(bytes)!==asset.hash||imageMime(bytes)!==asset.mime)throw new Fault(400,'백업 사진의 무결성이 올바르지 않습니다.');files.set(file.id,bytes);}
  if(files.size!==b.tables.assets.length||bytesTotal>MAX_BACKUP)throw new Fault(400,'백업 사진이 누락되었거나 용량을 초과했습니다.');
  if(await db.prepare('SELECT 1 FROM purchase_suppliers LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_events LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_orders LIMIT 1').first()||await db.prepare('SELECT 1 FROM purchase_rules LIMIT 1').first()||await db.prepare('SELECT 1 FROM catalog_categories LIMIT 1').first())throw new Fault(409,'빈 저장소에서만 복원할 수 있습니다.');
  for(const t of tableNames)if(await db.prepare(`SELECT 1 FROM ${t} LIMIT 1`).first())throw new Fault(409,'기존 자료를 보호하기 위해 빈 저장소에서만 복원할 수 있습니다.');
  const batch=[db.prepare('INSERT INTO restore_claims(id) VALUES(?)').bind(crypto.randomUUID())];
  for(const asset of b.tables.assets){asset.key=`restored/${crypto.randomUUID()}`;await bucket.put(asset.key,files.get(asset.id)!,{httpMetadata:{contentType:asset.mime}});}
  for(const name of tableNames){for(const row of b.tables[name]){const keys=Object.keys(row);batch.push(db.prepare(`INSERT INTO ${name} (${keys.join(',')}) VALUES (${keys.map(()=>'?').join(',')})`).bind(...Object.values(row)));}}
  batch.push(db.prepare('DELETE FROM restore_claims'));await db.batch(batch);return reply({ok:true});
 }
 throw new Fault(404,'요청한 기능을 찾을 수 없습니다.');
 }catch(error){
  if(error instanceof Error&&/Reserved stock protected|Reserved stock unavailable/.test(error.message))return reply({error:'다른 주문이 예약한 재고입니다. 주문 가능 수량을 확인하세요.'},409);
  if(error instanceof Fault)return reply({error:error.message},error.status);
  if(error instanceof z.ZodError||error instanceof SyntaxError)return reply({error:'입력값 또는 백업 형식을 확인해 주세요.'},400);
  console.error('ORBIT request failed',error instanceof Error?error.message:'unknown');return reply({error:'저장하지 못했습니다. 새로 불러온 뒤 다시 시도해 주세요.'},500);
 }
}
export function validateBackup(raw:unknown):any {
 const row=z.object({id:uid});const time=z.string().datetime();const jsonString=z.string().max(50000).refine(s=>{try{JSON.parse(s);return true;}catch{return false;}});
 const schema=z.object({format:z.literal('orbit-sites'),version:z.literal(1),created:time,tables:z.object({
  products:z.array(row.extend({data:jsonString,stock:z.number().int().nonnegative().max(10000000),revision:z.number().int().positive(),created:time}).strict()).max(5000),
  templates:z.array(z.object({id:z.literal('brand'),data:jsonString,locked:z.union([z.literal(0),z.literal(1)]),version:z.number().int().positive()}).strict()).max(1),
  assets:z.array(row.extend({product_id:uid,kind:z.enum(['original','mask','render','thumbnail']),key:z.string().max(200),hash:z.string().regex(/^[0-9a-f]{64}$/),mime:z.enum(['image/png','image/jpeg','image/webp']),size:z.number().int().min(1).max(MAX_FILE),data:jsonString,created:time}).strict()).max(1000),
  sales:z.array(row.extend({product_id:uid,qty:z.number().int().positive(),data:jsonString,status:z.enum(['complete','cancelled']),created:time}).strict()).max(5000),
  movements:z.array(row.extend({product_id:uid,qty:z.number().int(),reason:z.string().max(120),created:time}).strict()).max(10000),
  drafts:z.array(row.extend({product_id:uid,channel:z.enum(['당근','번개장터','스마트스토어']),body:z.string().max(10000),created:time}).strict()).max(5000)
 }).strict(),files:z.array(z.object({id:uid,base64:z.string().max(9*1024*1024)}).strict()).max(1000)}).strict();
 const b=schema.parse(raw);
 for(const p of b.tables.products){const d=productInput.parse(JSON.parse(p.data));if(d.primary_photo&&!d.photo_ids?.includes(d.primary_photo))throw new Fault(400,'대표 사진 연결 오류입니다.');for(const id of d.photo_ids||[])if(!b.tables.assets.some((a:any)=>a.id===id&&a.product_id===p.id&&a.kind==='original'))throw new Fault(400,'상품 사진 연결 오류입니다.');}
 for(const t of b.tables.templates)templateInput.parse(JSON.parse(t.data));
 for(const s of b.tables.sales){const d=JSON.parse(s.data);const request=saleInput.parse(d.request),p=productInput.parse(d.product);if(request.id!==s.id||request.product_id!==s.product_id||request.qty!==s.qty)throw new Fault(400,'판매 정보가 일치하지 않습니다.');const f=financials(p,request);for(const key of Object.keys(f) as (keyof typeof f)[])if(f[key]!==d[key])throw new Fault(400,'판매 수익 정보가 일치하지 않습니다.');}
 const ids=new Set(b.tables.assets.map(a=>a.id));if(new Set(b.files.map(f=>f.id)).size!==b.files.length)throw new Fault(400,'중복된 백업 파일입니다.');
 for(const a of b.tables.assets){const d=JSON.parse(a.data);if(a.kind!=='original'&&(!ids.has(d.source_id)||b.tables.assets.find(s=>s.id===d.source_id)?.hash!==d.source_sha256))throw new Fault(400,'원본 연결이 올바르지 않습니다.');}
 return b;
}
