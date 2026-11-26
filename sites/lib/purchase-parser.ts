import {norm,safeText,scale,recommend} from './purchase-rules';
export type OCRLine={text:string;confidence:number;bbox?:{x0:number;y0:number;x1:number;y1:number}};
export function readAmount(text:string,currency:string):number|null{
 const cleaned=text.replace(/,/g,'').replace(/[−–]/g,'-'),m=cleaned.match(/-?\d+(?:\.\d+)?/);if(!m)return null;
 const n=Number(m[0]);if(n<0||!Number.isFinite(n))return null;
 const minor=n*scale(currency);return Math.abs(minor-Math.round(minor))<1e-6?Math.round(minor):null;
}
const piiLine=/수령인|받는\s*분|연락처|휴대폰|전화번호|배송지|주소|카드번호|결제수단|승인번호|recipient|address|phone|card number/i;
export function parsePurchase(lines:OCRLine[],hash:string,categories:any[]=[],products:any[]=[],rules:any[]=[]){
 const clean=lines.map(l=>({...l,text:l.text.trim()})).filter(l=>l.text&&!piiLine.test(l.text)&&safeText(l.text));
 const all=clean.map(l=>l.text).join('\n');
 const currency=/KRW|원|₩/i.test(all)?'KRW':/JPY|円/i.test(all)?'JPY':/CNY|元|人民币/i.test(all)?'CNY':/USD|\$/i.test(all)?'USD':'';
 const field=(rx:RegExp)=>{const l=clean.find(l=>rx.test(l.text));return l?l.text.replace(rx,'').trim():'';};
 const amount=(rx:RegExp)=>{for(const l of clean)if(rx.test(l.text)){const v=readAmount(l.text.replace(rx,''),currency);if(v!==null)return v;}return null;};
 const date=field(/^(?:구매일|주문일(?:자)?|purchase date|order date|注文日|下单时间)\s*[:：]?\s*/i).match(/(\d{4})[./년-]\s*(\d{1,2})[./월-]\s*(\d{1,2})/);
 const order:any={supplier_id:null,document_type:'image',tax_mode:/부가세\s*(?:포함|포함됨)|세금포함/.test(all)?'included':/부가세\s*별도|세금별도/.test(all)?'excluded':'not_stated',tax_minor:amount(/^(?:부가세|세액|VAT)\s*[:：]?\s*/i),supply_minor:amount(/^공급가액\s*[:：]?\s*/),other_minor:amount(/^(?:기타\s*비용|추가\s*비용|other cost)\s*[:：]?\s*/i),edits:[],request_id:crypto.randomUUID(),captures:[hash],merchant:field(/^(?:사입처|구매처|판매처|스토어|store|merchant|ショップ|店铺)\s*[:：]?\s*/i),order_number:field(/^(?:구매번호|거래명세서번호|주문번호|주문\s*번호|order(?: number| no\.?)?|注文番号|订单号)\s*[:：#]?\s*/i).replace(/\s/g,''),purchased_on:date?date[1]+'-'+date[2].padStart(2,'0')+'-'+date[3].padStart(2,'0'):'',currency,shipping_minor:amount(/^(?:사입\s*)?배송비\s*[:：]?\s*|^shipping\s*[:：]?\s*/i),discount_minor:amount(/^(?:공통|주문|전체)\s*(?:할인|쿠폰)(?:액)?\s*[:：]?\s*|^order discount\s*[:：]?\s*/i),total_minor:amount(/^(?:실제\s*)?(?:주문\s*총액|총\s*결제금액|최종\s*결제금액|총\s*결제|결제합계)\s*[:：]?\s*|^total paid\s*[:：]?\s*/i),krw_paid:null,exchange_rate:null,allocation:'value',received:false,rounding_confirmed:false,lines:[]};
 // Receiving is always a seller decision, never inferred from a delivery label.
 let current:any=null;
 for(let i=0;i<clean.length;i++){
  const l=clean[i],s=l.text;
  const title=s.match(/^(?:상품명|상품\s*명|product(?: name)?|item|商品名|商品名称)\s*[:：]\s*(.+)$/i);
  // A purchase layout can place an unlabeled title immediately above option/quantity.
  const inferred=!title&&!/[:：]|배송|할인|합계|총액|주문|결제|구매|^\d/.test(s)&&/옵션|수량|option|quantity/i.test(clean[i+1]?.text||'')&&s.length>=3;
  if(title||inferred){const name=(title?.[1]||s).trim();current={name,sku:'',supplier_product_id:'',supply_minor:null,tax_minor:null,custom_discount_minor:null,custom_shipping_minor:null,custom_other_minor:null,packaging_cost:null,options:'',qty:null,paid_minor:null,displayed_unit_minor:null,item_discount_minor:null,sale_price:null,brand_id:'',type_id:'',product_id:null,product_revision:null,rule_keyword:'',reviewed:!inferred&&l.confidence>=65,confidence:l.confidence,bbox:l.bbox,photo:null};order.lines.push(current);continue;}
  if(!current)continue;
  const take=(rx:RegExp)=>rx.test(s)?s.replace(rx,'').trim():null;
  let code=take(/^(?:상품코드|SKU|product code)\s*[:：]?\s*/i);if(code!==null){current.sku=code;continue;}code=take(/^(?:사입처\s*상품\s*ID|vendor id)\s*[:：]?\s*/i);if(code!==null){current.supplier_product_id=code;continue;}
  let v=take(/^(?:옵션|option|规格|オプション)\s*[:：]?\s*/i);if(v!==null){current.options=v;continue;}
  v=take(/^(?:구매\s*)?(?:수량|quantity|qty)\s*[:：]?\s*/i);if(v!==null){const m=v.match(/^(\d+)\s*(?:개|点|件|pcs)?$/i);current.qty=m?Number(m[1]):null;current.reviewed&&=l.confidence>=65;continue;}
  v=take(/^(?:표시\s*(?:단가|가격)|개당\s*(?:가격|사입가)|unit price)\s*[:：]?\s*/i);if(v!==null){current.displayed_unit_minor=readAmount(v,currency);continue;}
  v=take(/^(?:상품별?\s*할인|개별\s*할인|item discount)\s*[:：]?\s*/i);if(v!==null){current.item_discount_minor=readAmount(v,currency);continue;}
  v=take(/^(?:상품(?:별)?\s*(?:결제금액|결제액|금액)|결제금액|item paid|line total)\s*[:：]?\s*/i);if(v!==null){current.paid_minor=readAmount(v,currency);current.reviewed&&=l.confidence>=65;}
 }
 for(const row of order.lines){
  if(row.paid_minor===null&&row.displayed_unit_minor!==null&&row.qty!==null&&row.item_discount_minor!==null)row.paid_minor=row.displayed_unit_minor*row.qty-row.item_discount_minor;
  row.recommendation=recommend(row.name,row.options,categories,products,rules);row.brand_id=row.recommendation.brand_id;row.type_id=row.recommendation.type_id;
  row.similar=products.filter(p=>row.supplier_product_id&&p.purchase_refs?.some((r:any)=>r.id===row.supplier_product_id&&norm(r.merchant)===norm(order.merchant))||row.sku&&p.data.sku===row.sku||norm(p.data.name)===norm(row.name)||norm(p.data.name).includes(norm(row.name))).map(p=>p.id);
 }
 return order;
}
