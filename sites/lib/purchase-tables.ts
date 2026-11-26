import {norm,recommend} from './purchase-rules';
import {parsePurchase,readAmount,OCRLine} from './purchase-parser';
export const purchaseFields:Record<string,string>={merchant:'사입처',order_number:'구매번호',purchased_on:'구매일',name:'상품명',sku:'상품코드',supplier_product_id:'사입처 상품 ID',options:'옵션',qty:'수량',displayed_unit_minor:'개당 표시단가',paid_minor:'상품 매입금액',item_discount_minor:'상품 할인',supply_minor:'공급가액',tax_minor:'상품 부가세',currency:'통화',shipping_minor:'주문 배송비',discount_minor:'주문 공통 할인',other_minor:'기타 비용',total_minor:'최종 결제금액',tax_mode:'세금 포함 여부'};
const aliases:Record<string,string[]>={merchant:['사입처','구매처','판매처','공급업체','supplier','store'],order_number:['구매번호','주문번호','거래명세서번호','문서번호','orderid','orderno','documentno'],purchased_on:['구매일','주문일','거래일','purchasedate','date'],name:['상품명','품명','제품명','item','productname','product'],sku:['상품코드','제품코드','품번','sku','code'],supplier_product_id:['사입처상품id','vendorid'],options:['옵션','규격','색상사이즈','option','options'],qty:['수량','구매수량','quantity','qty'],displayed_unit_minor:['매입단가','단가','개당사입가','unitprice'],paid_minor:['상품금액','매입금액','상품별결제금액','행금액','lineamount','amount'],item_discount_minor:['상품할인','개별할인','itemdiscount'],supply_minor:['공급가액','공급금액','supplyamount'],tax_minor:['부가세','세액','vat','tax'],currency:['통화','currency'],shipping_minor:['사입배송비','배송비','shipping'],discount_minor:['공통할인','주문할인','쿠폰','orderdiscount'],other_minor:['기타비용','othercost'],total_minor:['최종결제금액','총결제금액','주문총액','totalpaid','grandtotal'],tax_mode:['세금포함여부','부가세구분','taxmode']};
export function autoMapping(headers:string[]){return Object.fromEntries(Object.keys(purchaseFields).map(k=>[k,headers.find(h=>aliases[k]?.some(a=>norm(a)===norm(h)))||'']));}
export function tableOrders(table:{headers:string[];rows:{number:number;raw:Record<string,string>}[]},mapping:Record<string,string>,hash:string,profile:any,categories:any[],products:any[],rules:any[]){
 const orders:any[]=[],groups=new Map<string,any>();let skippedTotals=0;
 if(!mapping.name||!mapping.qty||!(mapping.paid_minor||mapping.supply_minor||mapping.displayed_unit_minor))return {orders:[],error:'상품명·수량·금액 열을 연결하세요.',skippedTotals};
 for(const r of table.rows){
  const v=(k:string)=>String(r.raw[mapping[k]]??'').trim();
  if(/^(합계|소계|총합계|total|subtotal|grand total)$/i.test(v('name'))){skippedTotals++;continue;}
  if(!v('name')&&!v('qty')&&!v('paid_minor'))continue;
  const merchant=v('merchant')||profile?.name||'',number=v('order_number'),currency=(v('currency')||profile?.data?.currency||'').toUpperCase();
  const key=norm(merchant)+'|'+norm(number);let o=groups.get(key);
  if(!o){o=parsePurchase([],hash,categories,products,rules);Object.assign(o,{merchant,order_number:number,purchased_on:v('purchased_on').replaceAll('/','-').replaceAll('.','-'),currency,supplier_id:profile?.id||null,document_type:'xlsx',allocation:profile?.data?.allocation||'value'});for(const k of ['shipping_minor','discount_minor','other_minor','total_minor'])o[k]=v(k)?readAmount(v(k),currency):null;o.tax_mode=/별도|excluded|exclusive/i.test(v('tax_mode'))?'excluded':/포함|included|inclusive/i.test(v('tax_mode'))?'included':'not_stated';groups.set(key,o);orders.push(o);}
  for(const k of ['shipping_minor','discount_minor','other_minor','total_minor'])if(v(k)&&o[k]!==null&&readAmount(v(k),currency)!==o[k]){o.metadata_conflicts??=[];if(!o.metadata_conflicts.includes(k))o.metadata_conflicts.push(k);}
  let name=v('name');for(const rule of profile?.data?.name_rules||[])if(rule.from)name=name.split(rule.from).join(rule.to);
  const line:any={name,sku:v('sku'),supplier_product_id:v('supplier_product_id'),options:v('options'),qty:/^\d+$/.test(v('qty'))?Number(v('qty')):null,paid_minor:v('paid_minor')?readAmount(v('paid_minor'),currency):null,displayed_unit_minor:v('displayed_unit_minor')?readAmount(v('displayed_unit_minor'),currency):null,item_discount_minor:v('item_discount_minor')?readAmount(v('item_discount_minor'),currency):null,supply_minor:v('supply_minor')?readAmount(v('supply_minor'),currency):null,tax_minor:v('tax_minor')?readAmount(v('tax_minor'),currency):null,custom_discount_minor:null,custom_shipping_minor:null,custom_other_minor:null,packaging_cost:profile?.data?.packaging_cost??null,sale_price:null,brand_id:'',type_id:'',product_id:null,product_revision:null,rule_keyword:'',reviewed:!Object.values(r.raw).some(s=>/^#FORMULA|^#EXCEL_ERROR/.test(s)),photo:null,source_row:r.number};
  if(line.paid_minor===null&&line.supply_minor!==null)line.paid_minor=o.tax_mode==='included'&&line.tax_minor!==null?line.supply_minor+line.tax_minor:line.supply_minor;
  if(line.paid_minor===null&&line.displayed_unit_minor!==null&&line.qty&&line.item_discount_minor!==null)line.paid_minor=line.qty*line.displayed_unit_minor-line.item_discount_minor;
  line.recommendation=recommend(name,line.options,categories,products,rules);line.brand_id=line.recommendation.brand_id;line.type_id=line.recommendation.type_id;
  line.similar=products.filter(p=>line.supplier_product_id&&p.purchase_refs?.some((r:any)=>r.id===line.supplier_product_id&&norm(r.merchant)===norm(merchant))||line.sku&&p.data.sku===line.sku||norm(p.data.name)===norm(name)&&norm(p.data.options)===norm(line.options)).map(p=>p.id);
  o.lines.push(line);
 }
 for(const o of orders){if(o.lines.every((l:any)=>l.tax_minor!==null))o.tax_minor=o.lines.reduce((n:number,l:any)=>n+l.tax_minor,0);if(o.lines.every((l:any)=>l.supply_minor!==null))o.supply_minor=o.lines.reduce((n:number,l:any)=>n+l.supply_minor,0);}
 return {orders,error:'',skippedTotals};
}
export function positionedTable(words:OCRLine[]){
 const rows:{y:number;words:OCRLine[]}[]=[];
 for(const w of [...words].filter(w=>w.bbox&&w.text.trim()).sort((a,b)=>a.bbox!.y0-b.bbox!.y0||a.bbox!.x0-b.bbox!.x0)){const y=w.bbox!.y0;let row=rows.find(r=>Math.abs(r.y-y)<7);if(!row){row={y,words:[]};rows.push(row);}row.words.push(w);}
 const hi=rows.findIndex(r=>{const m=autoMapping(r.words.map(w=>w.text));return m.name&&m.qty&&(m.paid_minor||m.displayed_unit_minor||m.supply_minor);});if(hi<0)return null;
 const head=rows[hi].words.sort((a,b)=>a.bbox!.x0-b.bbox!.x0);const headers=head.map(w=>w.text),mapping=autoMapping(headers);
 const tableRows=[];for(const r of rows.slice(hi+1)){if(r.words.some(w=>/^(구매처|주문번호|총결제|Store|Order|Total paid)/i.test(w.text)))continue;
 const values=headers.map(()=>[] as string[]);for(const w of r.words){let index=0;for(let i=1;i<head.length;i++)if(w.bbox!.x0>=(head[i-1].bbox!.x1+head[i].bbox!.x0)/2)index=i;values[index].push(w.text);}
 const raw=Object.fromEntries(headers.map((h,i)=>[h,values[i].join(' ')]));if(raw[mapping.qty]&&/\d/.test(raw[mapping.qty]))tableRows.push({number:r.y,raw});}
 return {headers,rows:tableRows};
}
