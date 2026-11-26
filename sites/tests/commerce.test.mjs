import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {readFile,mkdir,rm} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {build} from 'esbuild';
import {Miniflare} from 'miniflare';
import {configureToolEnvironment} from '../scripts/tool-environment.mjs';
configureToolEnvironment(process.cwd());
const root=resolve('.sites-runtime','commerce-test-'+crypto.randomUUID());
await mkdir(root,{recursive:true});
const bundle=resolve(root,'service.mjs');
await build({entryPoints:['lib/service.ts'],outfile:bundle,bundle:true,platform:'node',format:'esm'});
const {handle}=await import(pathToFileURL(bundle).href);
const sql=((await readFile('drizzle/0000_commerce.sql','utf8'))+'\n--> statement-breakpoint\n'+(await readFile('drizzle/0001_ax_integration.sql','utf8'))+'\n--> statement-breakpoint\n'+(await readFile('drizzle/0002_customer_orders.sql','utf8'))+'\n--> statement-breakpoint\n'+(await readFile('drizzle/0003_visual_catalog.sql','utf8'))).split('--> statement-breakpoint').map(s=>s.trim()).filter(Boolean);
const runtimes=[];
after(async()=>{for(const mf of runtimes)await mf.dispose();assert(root.startsWith(resolve('.sites-runtime')+ '\\')||root.startsWith(resolve('.sites-runtime')+'/'));await rm(root,{recursive:true,force:true});});
async function setup(){const mf=new Miniflare({modules:true,script:'export default {fetch(){return new Response("ok")}}',compatibilityDate:'2026-05-15',d1Databases:['DB'],r2Buckets:['BUCKET']});runtimes.push(mf);const DB=await mf.getD1Database('DB'),BUCKET=await mf.getR2Bucket('BUCKET');await DB.batch(sql.map(s=>DB.prepare(s)));return {DB,BUCKET,ORBIT_ADMIN_ID:'owner'};}
const headers={'oai-authenticated-user-id':'owner','Origin':'https://orbit.test','X-Orbit-Request':'1','Content-Type':'application/json'};
function call(env,path,body,method='POST',extra={}){return handle(new Request('https://orbit.test/api/'+path,{method:body===undefined?'GET':method,headers:{...headers,...extra},...(body===undefined?{}:{body:JSON.stringify(body)})}),env);}
async function product(env,stock=3){const res=await call(env,'products',{name:'가상 소품',sku:'SIM',sale_price:3000,purchase_cost:1200,inbound_shipping_unit:150,packaging_cost:100,fee_bps:300,stock});assert.equal(res.status,201);return res.json();}
const sale=p=>({id:crypto.randomUUID(),product_id:p.id,qty:1,unit_price:3000,channel:'당근'});
const state=async env=>(await call(env,'state')).json();
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4XcAAAAASUVORK5CYII=','base64');
async function asset(env,p,kind='original',more=''){const response=await handle(new Request(`https://orbit.test/api/assets?product=${p.id}&kind=${kind}${more}`,{method:'POST',headers,body:png}),env);assert.equal(response.status,201,await response.clone().text());return response.json();}
test('D1/R2 commerce integration',async t=>{
 const env=await setup();
 await t.test('production authentication fails closed and write origin required',async()=>{assert.deepEqual(await(await call({...env,ORBIT_ADMIN_ID:undefined},'identity')).json(),{id:'owner'});assert.equal((await handle(new Request('https://orbit.test/api/identity'),env)).status,401);assert.equal((await call({...env,ORBIT_ADMIN_ID:''},'state')).status,503);assert.equal((await call(env,'state',undefined,'GET',{'oai-authenticated-user-id':''})).status,401);assert.equal((await call(env,'state',undefined,'GET',{'oai-authenticated-user-id':'outsider'})).status,403);assert.equal((await call(env,'products',{},'POST',{Origin:'https://other.test'})).status,403);});
 const p=await product(env);
 await t.test('product revision prevents stale overwrite',async()=>{assert.equal((await call(env,'products/'+p.id,{...p.data,revision:1,name:'수정된 이름'},'PUT')).status,200);assert.equal((await call(env,'products/'+p.id,{...p.data,revision:1},'PUT')).status,409);});
 const s=sale(p);
 await t.test('sale atomically decrements stock and freezes costs',async()=>{assert.equal((await call(env,'sales',s)).status,201);const d=await state(env);assert.equal(d.products[0].stock,2);assert.equal(d.summary.profit,1460);assert.equal(d.sales[0].data.fee,90);});
 await t.test('repeated sale does not decrement again; altered replay rejected',async()=>{assert.equal((await call(env,'sales',s)).status,200);assert.equal((await call(env,'sales',{...s,qty:2})).status,409);assert.equal((await state(env)).products[0].stock,2);});
 await t.test('cancel is idempotent and restores stock',async()=>{assert.equal((await call(env,'sales/'+s.id+'/cancel',{})).status,200);assert.equal((await call(env,'sales/'+s.id+'/cancel',{})).status,200);const d=await state(env);assert.equal(d.products[0].stock,3);assert.equal(d.summary.profit,0);});
 await t.test('receipt idempotency and content conflict',async()=>{const receipt={id:crypto.randomUUID(),product_id:p.id,qty:2,reason:'입고 확인'};assert.equal((await call(env,'stock',receipt)).status,200);assert.equal((await call(env,'stock',receipt)).status,200);assert.equal((await call(env,'stock',{...receipt,qty:3})).status,409);assert.equal((await state(env)).products[0].stock,5);});
 await t.test('concurrent sale of last item exactly once',async()=>{const last=await product(env,1);const results=await Promise.all([call(env,'sales',sale(last)),call(env,'sales',sale(last))]);assert.deepEqual(results.map(r=>r.status).sort(),[201,409]);assert.equal((await state(env)).products.find(p=>p.id===last.id).stock,0);});
 const original=await asset(env,p);let mask;
 await t.test('R2 original exact bytes/hash and separate correction',async()=>{const got=await call(env,'assets/'+original.id);assert.deepEqual(Buffer.from(await got.arrayBuffer()),png);assert.equal(got.headers.get('x-content-sha256'),original.hash);mask=await asset(env,p,'mask','&source='+original.id);assert.equal(mask.data.source_sha256,original.hash);});
 const design={title:'ORBIT MOOD',subtitle:'가상 브랜드',background:'#faf5ee',accent:'#dca8b8'};let version;
 await t.test('template lock rejects edits and stale unlock',async()=>{assert.equal((await call(env,'template',{...design,version:0},'PUT')).status,200);const lock=await (await call(env,'template/lock',{version:1,locked:true})).json();version=lock.version;assert.equal(version,2);assert.equal((await call(env,'template',{...design,version},'PUT')).status,409);assert.equal((await call(env,'template/lock',{version:1,locked:false})).status,409);});
 await t.test('render requires locked template and reviewed source linkage',async()=>{const current=(await state(env)).products.find(x=>x.id===p.id);const rendered=await asset(env,p,'render',`&source=${original.id}&mask=${mask.id}&version=${version}&revision=${current.revision}`);assert.equal(rendered.data.mask_id,mask.id);assert.equal(rendered.data.product.name,'수정된 이름');await env.DB.prepare("INSERT INTO members(id,role,name) VALUES('marketing','marketing','가상 마케팅')").run();const response=await handle(new Request(`https://orbit.test/api/assets?product=${p.id}&kind=render&source=${original.id}&mask=${mask.id}&version=${version}&revision=${current.revision}`,{method:'POST',headers:{...headers,'oai-authenticated-user-id':'marketing'},body:png}),env);assert.equal(response.status,201);assert.equal((await response.json()).data.product,undefined);});
 await t.test('stale product revision and corrupted mask block rendering',async()=>{const current=(await state(env)).products.find(x=>x.id===p.id);const url=`https://orbit.test/api/assets?product=${p.id}&kind=render&source=${original.id}&mask=${mask.id}&version=${version}`;assert.equal((await handle(new Request(url+'&revision=0',{method:'POST',headers,body:png}),env)).status,409);const row=await env.DB.prepare('SELECT key FROM assets WHERE id=?').bind(mask.id).first();await env.BUCKET.put(row.key,'corrupt');assert.equal((await handle(new Request(url+'&revision='+current.revision,{method:'POST',headers,body:png}),env)).status,409);await env.BUCKET.put(row.key,png);});
 await t.test('three channel drafts contain facts and no invented dimensions',async()=>{for(const channel of ['당근','번개장터','스마트스토어']){const d=await (await call(env,'drafts',{product_id:p.id,channel})).json();assert.match(d.body,/3,000원/);assert.doesNotMatch(d.body,/cm|정품|무료배송/);}});
 let backup;
 await t.test('portable backup includes hash verified original',async()=>{backup=await (await call(env,'backup')).json();assert.equal(backup.files.length,4);assert.equal(backup.tables.assets.find(a=>a.id===original.id).hash,original.hash);});
 await t.test('restore rejects occupied destination and corrupt bytes',async()=>{assert.equal((await call(env,'restore',backup)).status,409);const blank=await setup();const broken=structuredClone(backup);broken.files[0].base64=btoa('broken');assert.equal((await call(blank,'restore',broken)).status,400);assert.equal((await state(blank)).products.length,0);});
 await t.test('empty restore preserves inventory without applying sale triggers twice',async()=>{const blank=await setup();assert.equal((await call(blank,'restore',backup)).status,200);const a=await state(env),b=await state(blank);assert.deepEqual(b.products,a.products);assert.deepEqual(b.sales,a.sales);assert.deepEqual(b.summary,a.summary);const got=await call(blank,'assets/'+original.id);assert.deepEqual(Buffer.from(await got.arrayBuffer()),png);});
});
