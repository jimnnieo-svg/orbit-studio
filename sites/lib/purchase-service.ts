import {z} from 'zod';
import {allow,boundedJSON,reply,uid,now,Actor} from './access';
import {Fault,productInput,sha256} from './commerce';
import {validateCatalogProduct} from './catalog';
import {exportXLSX} from './order-files';
import {purchaseInput,purchaseCosts,norm,scale,PurchaseInput} from './purchase-rules';
const clean=z.string().trim().max(120).refine(s=>!/(?:01[016789][ -]?\d{3,4}[ -]?\d{4}|@|배송지|카드번호)/.test(s));
export const supplierInput=z.object({id:z.string().uuid().optional(),name:clean.refine(s=>s.length>0),revision:z.number().int().nonnegative(),settings:z.object({format:z.enum(['auto','image','pdf','xlsx','csv']),currency:z.enum(['','KRW','JPY','USD','CNY']),allocation:z.enum(['value','quantity','equal','manual']),packaging_cost:z.number().int().min(0).max(100000).nullable(),mappings:z.record(clean,z.record(clean,clean)),name_rules:z.array(z.object({from:clean,to:clean}).strict()).max(50)}).strict()}).strict();
export const purchaseTables=['purchase_orders','purchase_captures','purchase_lines','purchase_rules','purchase_suppliers','purchase_events'];
const hash=(s:string)=>sha256(new TextEncoder().encode(s));
const guard=(db:D1Database,sql:string,values:any[]=[])=>db.prepare('INSERT INTO ax_guards(id,valid) SELECT ?,CASE WHEN ('+sql+') THEN 1 ELSE 0 END').bind(uid(),...values);
const decode=(r:any)=>({...r,data:JSON.parse(r.data)});
async function detail(db:D1Database,id:string){const o=await db.prepare('SELECT * FROM purchase_orders WHERE id=?').bind(id).first<any>();if(!o)throw new Fault(404,'사입 기록이 없습니다.');return {...decode(o),lines:(await db.prepare('SELECT * FROM purchase_lines WHERE order_id=? ORDER BY id').bind(id).all<any>()).results.map(decode)};}
function receiveStatements(db:D1Database,lines:any[],products:Map<string,any>,timestamp:string){
 const statements:D1PreparedStatement[]=[];
 for(const [id,p] of products){const group=lines.filter(l=>l.product_id===id);if(!group.length)continue;
  const qty=group.reduce((n,l)=>n+l.qty,0),goods=group.reduce((n,l)=>n+l.data.cost.goods_krw,0),shipping=group.reduce((n,l)=>n+l.data.cost.shipping_krw,0);
  if(p.stock+qty>1000000)throw new Fault(400,'재고 한도를 초과합니다.');
  if(!p.fresh)statements.push(guard(db,'EXISTS(SELECT 1 FROM products WHERE id=? AND revision=?)',[id,p.revision]));
  const data={...p.data,purchase_cost:Math.round((p.stock*p.data.purchase_cost+goods)/(p.stock+qty)),inbound_shipping_unit:Math.round((p.stock*p.data.inbound_shipping_unit+shipping)/(p.stock+qty))};
  productInput.parse(data);
  statements.push(db.prepare('UPDATE products SET data=?,revision=revision+1 WHERE id=?').bind(JSON.stringify(data),id));
 }
 for(const l of lines){
  statements.push(guard(db,"EXISTS(SELECT 1 FROM purchase_lines WHERE id=? AND status='expected')",[l.id]));
  statements.push(db.prepare("INSERT INTO movements(id,product_id,qty,reason,created) VALUES(?,?,?,?,?)").bind(l.movement_id,l.product_id,l.qty,'구매 캡처 수령 확인',timestamp));
  statements.push(db.prepare("UPDATE purchase_lines SET status='received',received_at=? WHERE id=?").bind(timestamp,l.id));
 }
 return statements;
}
export async function purchaseAPI(request:Request,db:D1Database,actor:Actor,path:string[]){
 allow(actor,'admin','md');const method=request.method,action=path[1];
 if(action==='events'&&method==='POST'){
  const b=z.object({document_hash:z.string().regex(/^[a-f0-9]{64}$/).nullable(),kind:z.enum(['analysis_error','manual_review']),code:z.enum(['unrecognized','mapping_required','duplicate','corrected'])}).strict().parse(await boundedJSON(request));await db.prepare('INSERT INTO purchase_events(id,data,created) VALUES(?,?,?)').bind(uid(),JSON.stringify(b),now()).run();return reply({ok:true});
 }
 if(action==='suppliers'&&method==='POST'){
  const b=supplierInput.parse(await boundedJSON(request));const old=b.id?await db.prepare('SELECT * FROM purchase_suppliers WHERE id=?').bind(b.id).first<any>():null;
  const id=b.id||uid();const result=old?await db.prepare('UPDATE purchase_suppliers SET name=?,data=?,revision=revision+1 WHERE id=? AND revision=?').bind(b.name,JSON.stringify(b.settings),id,b.revision).run():await db.prepare('INSERT INTO purchase_suppliers(id,name,data) VALUES(?,?,?)').bind(id,b.name,JSON.stringify(b.settings)).run();if(!result.meta.changes)throw new Fault(409,'사입처 설정이 변경되었습니다.');return reply({id});
 }
 if(action==='export'&&method==='GET'){
  const rows=(await db.prepare('SELECT l.*,o.data order_data FROM purchase_lines l JOIN purchase_orders o ON o.id=l.order_id ORDER BY o.created DESC').all<any>()).results;
  const bytes=exportXLSX(['사입처','구매일','구매번호','상품명','상품코드','옵션','수량','통화','상품별 매입금액','공급가액','부가세','원화 매입총액','원화 배송비','상태'],rows.map(r=>{const o=JSON.parse(r.order_data),d=JSON.parse(r.data);return [o.merchant,o.purchased_on,o.order_number,d.input.name,d.input.sku,d.input.options,r.qty,o.currency,d.input.paid_minor/scale(o.currency),d.input.supply_minor===null?null:d.input.supply_minor/scale(o.currency),d.input.tax_minor===null?null:d.input.tax_minor/scale(o.currency),d.cost.goods_krw,d.cost.shipping_krw,r.status==='received'?'입고 완료':'입고 예정'];}));
  return new Response(bytes as BodyInit,{headers:{'Content-Type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','Content-Disposition':'attachment; filename="orbit-purchases.xlsx"','Cache-Control':'no-store'}});
 }
 if(method==='GET'){return reply({events:(await db.prepare('SELECT * FROM purchase_events ORDER BY created DESC LIMIT 200').all<any>()).results.map(decode),suppliers:(await db.prepare('SELECT * FROM purchase_suppliers ORDER BY name').all<any>()).results.map(decode),orders:(await db.prepare('SELECT * FROM purchase_orders ORDER BY created DESC LIMIT 1000').all<any>()).results.map(decode),lines:(await db.prepare('SELECT * FROM purchase_lines ORDER BY rowid DESC LIMIT 10000').all<any>()).results.map(decode),rules:(await db.prepare('SELECT * FROM purchase_rules ORDER BY updated DESC').all()).results,captures:(await db.prepare('SELECT id FROM purchase_captures').all()).results.map((r:any)=>r.id)});}
 if(method==='POST'&&action==='import'){
  const input=z.object({orders:z.array(purchaseInput).min(1).max(10)}).strict().parse(await boundedJSON(request,150000));
  const statements:D1PreparedStatement[]=[guard(db,"NOT EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging')")],result:string[]=[],receiving:any[]=[];
  const products=new Map<string,any>(),seenRequests=new Set(),seenKeys=new Set(),seenCaptures=new Set();
  const timestamp=now();
  for(const o of input.orders){
   if(new Set(o.captures).size!==o.captures.length)throw new Fault(400,'동일 캡처가 반복되었습니다.');
   const requestHash=await hash(JSON.stringify(o)),old=await db.prepare('SELECT * FROM purchase_orders WHERE request_id=?').bind(o.request_id).first<any>();
   if(old){if(old.request_hash!==requestHash)throw new Fault(409,'이미 저장된 요청의 내용이 다릅니다. 사입 내역을 확인하세요.');result.push(old.id);continue;}
   if(o.supplier_id&&!await db.prepare('SELECT 1 FROM purchase_suppliers WHERE id=?').bind(o.supplier_id).first())throw new Fault(400,'사입처를 확인하세요.');
   if(new Set(o.lines.map(l=>norm(l.sku||l.name)+'|'+norm(l.options))).size!==o.lines.length)throw new Fault(409,'중복 상품행이 있습니다. 수량을 합치거나 중복행을 제거하세요.');
   if(o.lines.some(l=>!l.reviewed))throw new Fault(400,'불확실한 인식 항목을 수정·검토하세요.');
   const costs=purchaseCosts(o);if(costs.rounding&&!o.rounding_confirmed)throw new Fault(400,'개당 원가의 원 단위 반올림 차액을 확인하세요.');
   const orderKey=await hash(norm(o.merchant)+'|'+norm(o.order_number));
   if(seenRequests.has(o.request_id)||seenKeys.has(orderKey))throw new Fault(409,'같은 주문·캡처가 여러 번 포함되어 있습니다. 한 주문으로 정리하세요.');
   seenRequests.add(o.request_id);seenKeys.add(orderKey);
   const exists=await db.prepare('SELECT id FROM purchase_orders WHERE order_key=?').bind(orderKey).first();
   if(exists)throw new Fault(409,'이미 등록된 구매 내역입니다. 사입 내역에서 수령 처리하세요.');
   const id=uid();result.push(id);
   // Strict allowlist only. Never store full OCR text, capture bytes, file names, addresses or payment details.
   const {lines,request_id,captures,...header}=o;
   statements.push(db.prepare('INSERT INTO purchase_orders(id,order_key,request_id,request_hash,data,created) VALUES(?,?,?,?,?,?)').bind(id,orderKey,request_id,requestHash,JSON.stringify({...header,costs,document_hashes:captures}),timestamp));
   for(const capture of captures)if(!seenCaptures.has(capture)){seenCaptures.add(capture);statements.push(db.prepare('INSERT INTO purchase_captures(id,order_id) VALUES(?,?)').bind(capture,id));}
   for(let i=0;i<lines.length;i++){
    const row=lines[i],cost=costs.lines[i];let p:any;
    if(row.product_id){
     p=products.get(row.product_id);
     if(!p){const stored=await db.prepare('SELECT * FROM products WHERE id=?').bind(row.product_id).first<any>();if(!stored)throw new Fault(400,'연결할 상품이 없습니다.');p=decode(stored);products.set(p.id,p);}
     if(p.revision!==row.product_revision||p.data.archived)throw new Fault(409,'연결 상품이 변경되었거나 보관 중입니다.');
    }else{
     const data=productInput.parse({name:row.name,sku:row.sku,options:row.options,packaging_cost:row.packaging_cost??0,costs_confirmed:false,sale_price:row.sale_price,purchase_cost:cost.unit_cost,inbound_shipping_unit:cost.unit_shipping,brand_id:row.brand_id,type_id:row.type_id});
     await validateCatalogProduct(db,data);p={id:uid(),data,stock:0,revision:1,fresh:true};products.set(p.id,p);
     statements.push(db.prepare('INSERT INTO products(id,data,stock,created) VALUES(?,?,0,?)').bind(p.id,JSON.stringify(data),timestamp));
    }
    const l={id:uid(),order_id:id,product_id:p.id,qty:row.qty,data:{input:row,cost,position:i},movement_id:uid()};
    statements.push(db.prepare("INSERT INTO purchase_lines(id,order_id,product_id,qty,data,status,movement_id) VALUES(?,?,?,?,?,'expected',?)").bind(l.id,id,p.id,row.qty,JSON.stringify(l.data),l.movement_id));
    if(o.received)receiving.push(l);
    if(row.rule_keyword&&row.brand_id&&row.type_id){
     await validateCatalogProduct(db,productInput.parse({name:row.name,sale_price:row.sale_price,brand_id:row.brand_id,type_id:row.type_id}));
     statements.push(db.prepare('INSERT INTO purchase_rules(id,keyword,supplier_id,brand_id,type_id,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET keyword=excluded.keyword,brand_id=excluded.brand_id,type_id=excluded.type_id,updated=excluded.updated').bind(await hash((o.supplier_id||'global')+'|'+norm(row.rule_keyword)),row.rule_keyword,o.supplier_id,row.brand_id,row.type_id,timestamp));
    }
   }
  }
  statements.push(...receiveStatements(db,receiving,products,timestamp),db.prepare('DELETE FROM ax_guards'));
  try{await db.batch(statements);}catch{throw new Fault(409,'이미 등록된 캡처이거나 동시에 변경된 자료입니다. 전체 사입 내역을 새로 확인하세요.');}
  return reply({orders:await Promise.all(result.map(id=>detail(db,id)))},201);
 }
 if(method==='POST'&&action==='receive'){
  const b=z.object({ids:z.array(z.string().uuid()).min(1).max(50)}).strict().parse(await boundedJSON(request));if(new Set(b.ids).size!==b.ids.length)throw new Fault(400,'중복 입고 선택입니다.');
  const rows=(await db.prepare('SELECT * FROM purchase_lines WHERE id IN ('+b.ids.map(()=>'?').join(',')+')').bind(...b.ids).all<any>()).results.map(decode);
  if(rows.length!==b.ids.length)throw new Fault(404,'사입 항목을 찾을 수 없습니다.');
  const pending=rows.filter(r=>r.status==='expected');if(!pending.length)return reply({received:0,already_received:true});
  const products=new Map();for(const l of pending){if(!products.has(l.product_id)){const r=await db.prepare('SELECT * FROM products WHERE id=?').bind(l.product_id).first<any>();if(!r)throw new Fault(400,'연결 상품이 없습니다.');products.set(r.id,decode(r));}}
  try{await db.batch([guard(db,"NOT EXISTS(SELECT 1 FROM restore_jobs WHERE status='staging')"),...receiveStatements(db,pending,products,now()),db.prepare('DELETE FROM ax_guards')]);}catch{throw new Fault(409,'입고 또는 상품 정보가 변경되었습니다. 새로 확인하세요.');}
  return reply({received:pending.length});
 }
 throw new Fault(404,'사입 기능을 찾을 수 없습니다.');
}
