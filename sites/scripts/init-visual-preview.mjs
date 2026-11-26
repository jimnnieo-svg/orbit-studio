import {Miniflare} from 'miniflare';
import {readFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {configureToolEnvironment} from './tool-environment.mjs';
configureToolEnvironment(process.cwd());
const root=resolve('.sites-runtime/visual-preview');await mkdir(root,{recursive:true});
const mf=new Miniflare({modules:true,script:'export default {fetch(){return new Response("ok")}}',compatibilityDate:'2026-05-15',d1Databases:{DB:'00000000-0000-4000-8000-000000000000'},d1Persist:resolve(root,'v3/d1')});
try{const db=await mf.getD1Database('DB');const existing=await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='catalog_categories'").first();if(existing)console.log('Isolated preview already initialized; preserved');else {const occupied=await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='products'").first();if(occupied)throw Error('Stop: existing incomplete preview preserved');const sql=(await Promise.all(['0000_commerce','0001_ax_integration','0002_customer_orders','0003_visual_catalog'].map(n=>readFile('drizzle/'+n+'.sql','utf8')))).join('\n--> statement-breakpoint\n').split('--> statement-breakpoint').map(s=>s.trim()).filter(Boolean);await db.batch(sql.map(s=>db.prepare(s)));console.log('Isolated order preview initialized');}}finally{await mf.dispose();}
