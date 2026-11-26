import {parsePurchase,OCRLine} from '../lib/purchase-parser';
import {readPurchaseSheets} from '../lib/order-files';
import {autoMapping,tableOrders,positionedTable} from '../lib/purchase-tables';
import {sha256} from '../lib/commerce';
let tess:Promise<any>|null=null,pdf:Promise<any>|null=null;
function tesseract(){if(!tess)tess=new Promise((resolve,reject)=>{const script=document.createElement('script');script.src='https://cdn.jsdelivr.net/npm/tesseract.js@6.0.1/dist/tesseract.min.js';script.integrity='sha384-r1ru3tcf6FhnCFR4B7pIFG+BhFF9LlFtz/P1y4pblWn3AGs9y3lBx5SKLNf4+rED';script.crossOrigin='anonymous';script.onload=()=>resolve((window as any).Tesseract);script.onerror=()=>{tess=null;reject(Error('OCR 파일 다운로드 실패. 연결을 확인하거나 인식 텍스트를 직접 입력하세요.'));};document.head.appendChild(script);});return tess;}
async function pdfjs(){if(!pdf){const url='https://cdn.jsdelivr.net/npm/pdfjs-dist@5.4.394/build/pdf.min.mjs';pdf=import(/* @vite-ignore */url).then(m=>{m.GlobalWorkerOptions.workerSrc='https://cdn.jsdelivr.net/npm/pdfjs-dist@5.4.394/build/pdf.worker.min.mjs';return m;}).catch(e=>{pdf=null;throw e;});}return pdf;}
export function fileKind(name:string,b:Uint8Array){if(b[0]===137&&b[1]===80||b[0]===255&&b[1]===216||new TextDecoder().decode(b.slice(0,4))==='RIFF')return 'image';if(new TextDecoder().decode(b.slice(0,5))==='%PDF-')return 'pdf';if(b[0]===80&&b[1]===75)return 'xlsx';if(/\.csv$/i.test(name))return 'csv';throw Error('PNG·JPG·WebP·PDF·XLSX·CSV 파일을 선택하세요.');}
export async function readDocuments(files:File[],context:any,progress:(s:string)=>void){
 const docs:any[]=[];let worker:any=null;
 async function ocr(image:Blob|HTMLCanvasElement){if(!worker){progress('무료 OCR 준비 중 · 최초 언어 파일 다운로드');const t=await tesseract();worker=await t.createWorker(context.language||'kor+eng',1,{workerPath:'https://cdn.jsdelivr.net/npm/tesseract.js@6.0.1/dist/worker.min.js',corePath:'https://cdn.jsdelivr.net/npm/tesseract.js-core@6.0.0',langPath:'https://tessdata.projectnaptha.com/4.0.0_fast',logger:(m:any)=>{if(m.status==='recognizing text')progress('글자 인식 '+Math.round(m.progress*100)+'%');}});await worker.setParameters({tessedit_pageseg_mode:'3',user_defined_dpi:'200'});}
 async function recognize(mode:string){await worker.setParameters({tessedit_pageseg_mode:mode});const {data}=await worker.recognize(image,{}, {text:true,blocks:true});const lines:OCRLine[]=[],words:OCRLine[]=[];for(const b of data.blocks||[])for(const p of b.paragraphs||[])for(const l of p.lines||[]){lines.push({text:l.text,confidence:l.confidence,bbox:l.bbox});for(const w of l.words||[])words.push({text:w.text,confidence:w.confidence,bbox:w.bbox});}return {lines,words};}
 let result=await recognize('3');const parsed=parsePurchase(result.lines,'0'.repeat(64));if(!parsed.lines.length||parsed.lines.some((l:any)=>!l.qty||l.paid_minor===null)){progress('문서 배치를 바꾸어 한 번 더 인식 중');const alternate=await recognize('6'),other=parsePurchase(alternate.lines,'0'.repeat(64));const score=(o:any)=>o.lines.filter((l:any)=>l.qty&&l.paid_minor!==null).length;if(score(other)>score(parsed))result=alternate;}
 return result;}

 function analyze(lines:OCRLine[],words:OCRLine[],hash:string,source:any,type:string){
  let o=parsePurchase(lines,hash,context.categories,context.products,context.rules);const table=positionedTable(words);
  if(table?.rows.length){const parsed=tableOrders(table,autoMapping(table.headers),hash,{id:context.supplier?.id,name:o.merchant||context.supplier?.name,data:{...context.supplier?.data,currency:o.currency||context.supplier?.data.currency}},context.categories,context.products,context.rules);if(parsed.orders.length){const header=o;o=parsed.orders[0];for(const k of ['merchant','order_number','purchased_on','currency','shipping_minor','discount_minor','other_minor','total_minor','tax_mode','tax_minor','supply_minor'])if(header[k]!==null&&header[k]!==''&&header[k]!=='not_stated')o[k]=header[k];}}
  if(context.supplier){o.supplier_id=context.supplier.id;o.merchant||=context.supplier.name;o.currency||=context.supplier.data.currency;o.allocation=context.supplier.data.allocation;for(const l of o.lines){l.packaging_cost=context.supplier.data.packaging_cost;for(const r of context.supplier.data.name_rules)if(r.from)l.name=l.name.split(r.from).join(r.to);}}
  o.document_type=type;for(const l of o.lines)l.source=source;
  return o;
 }
 try{for(const file of files){let source:any=null;try{
  if(file.size>10*1024*1024)throw Error('파일당 10MB 이하로 선택하세요.');const bytes=new Uint8Array(await file.arrayBuffer()),hash=await sha256(bytes);
  if(context.knownCaptures.includes(hash)||docs.some(d=>d.hash===hash)){docs.push({name:file.name,hash,error:'이미 처리했거나 이번 목록에 포함된 동일 파일입니다.',duplicate:true});continue;}
  const kind=fileKind(file.name,bytes);progress(file.name+' 분석 중');
  if(kind==='xlsx'||kind==='csv'){const sheets=readPurchaseSheets(kind==='csv'?'input.csv':'input.xlsx',bytes);docs.push({name:file.name,hash,kind,sheets:sheets.map(t=>{const signature=t.headers.join('|'),mapping=context.supplier?.data.mappings[signature]||autoMapping(t.headers);return {...t,signature,mapping};})});continue;}
  if(kind==='image'){const bitmap=await createImageBitmap(file);if(bitmap.width*bitmap.height>20000000){bitmap.close();throw Error('2천만 화소 이하 이미지를 선택하세요.');}source={url:URL.createObjectURL(file),width:bitmap.width,height:bitmap.height};bitmap.close();const data=await ocr(file);const order=analyze(data.lines,data.words,hash,source,kind);docs.push({name:file.name,hash,kind,orders:[order],error:order.lines.length?'':'상품 행을 찾지 못했습니다. 텍스트 직접 입력으로 수정하세요.',source});}
  if(kind==='pdf'){const lib=await pdfjs(),task=lib.getDocument({data:bytes,isEvalSupported:false,cMapUrl:'https://cdn.jsdelivr.net/npm/pdfjs-dist@5.4.394/cmaps/',cMapPacked:true});const doc=await task.promise;
   try{if(doc.numPages>12)throw Error('PDF는 파일당 12페이지 이하로 나누어 올려 주세요.');const orders:any[]=[],seen=new Set();let textPages=0,ocrPages=0,duplicates=0;
    for(let n=1;n<=doc.numPages;n++){progress(file.name+' '+n+'/'+doc.numPages+' 페이지');const page=await doc.getPage(n),viewport=page.getViewport({scale:2.5});if(viewport.width*viewport.height>12000000)throw Error('PDF 페이지가 너무 큽니다.');const content=await page.getTextContent();let data:any;
     const canvas=document.createElement('canvas');canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);await page.render({canvas,canvasContext:canvas.getContext('2d'),viewport}).promise;
     const blob=await canvasBlob(canvas),pageHash=await sha256(await blob.arrayBuffer());if(seen.has(pageHash)){duplicates++;page.cleanup();continue;}seen.add(pageHash);source={url:URL.createObjectURL(blob),width:canvas.width,height:canvas.height};
     if(content.items.map((x:any)=>x.str||'').join('').trim().length>=25){textPages++;const words=content.items.filter((x:any)=>x.str?.trim()).map((x:any)=>{const p=lib.Util.transform(viewport.transform,x.transform);return {text:x.str.trim(),confidence:100,bbox:{x0:p[4],y0:p[5]-x.height*2.5,x1:p[4]+x.width*2.5,y1:p[5]}};});const groups:any[]=[];for(const w of words.sort((a:any,b:any)=>a.bbox.y0-b.bbox.y0||a.bbox.x0-b.bbox.x0)){let g=groups.find(g=>Math.abs(g.y-w.bbox.y0)<6);if(!g){g={y:w.bbox.y0,parts:[]};groups.push(g);}g.parts.push(w);}data={words,lines:groups.map(g=>({text:g.parts.sort((a:any,b:any)=>a.bbox.x0-b.bbox.x0).map((w:any)=>w.text).join(' '),confidence:100,bbox:g.parts[0].bbox}))};}
     else{ocrPages++;data=await ocr(canvas);}
     orders.push(analyze(data.lines,data.words,hash,source,kind));page.cleanup();
    }docs.push({name:file.name,hash,kind,orders,textPages,ocrPages,duplicatePages:duplicates,error:orders.every(o=>o.lines.length)?'':'일부 PDF 페이지에서 상품 행 인식 실패. 페이지를 확인하고 텍스트 직접 입력으로 수정하세요.'});
   }finally{await doc.destroy();}
  }
 }catch(e){if(source?.url)URL.revokeObjectURL(source.url);docs.push({name:file.name,error:(e as Error).message,orders:[]});}}
 }finally{await worker?.terminate();}
 return docs;
}
export function canvasBlob(c:HTMLCanvasElement){return new Promise<Blob>((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error('이미지 영역을 읽지 못했습니다.')),'image/png'));}
