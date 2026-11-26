import {z} from 'zod';
import {Fault} from './commerce';
export type Currency='KRW'|'JPY'|'USD'|'CNY';
export const scale=(c:string)=>['USD','CNY'].includes(c)?100:1;
export const norm=(s:string)=>s.normalize('NFKC').toLowerCase().replace(/[\s\p{P}]/gu,'');
const privateText=/(?:01[016789][ -]?\d{3,4}[ -]?\d{4}|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:\d[ -]?){13,19}|주민등록|카드번호|수령인|받는\s*분|배송지|도로명\s*주소)/i;
export const safeText=(s:string)=>!privateText.test(s);
const text=(max:number)=>z.string().trim().max(max).refine(safeText,'개인정보가 포함된 필드는 저장할 수 없습니다.');
const amount=z.number().int().min(0).max(100000000);
export const purchaseLineInput=z.object({name:text(120).refine(s=>s.length>0),sku:text(80).default(''),supplier_product_id:text(80).default(''),supply_minor:amount.nullable().default(null),tax_minor:amount.nullable().default(null),custom_discount_minor:amount.nullable().default(null),custom_shipping_minor:amount.nullable().default(null),custom_other_minor:amount.nullable().default(null),packaging_cost:amount.nullable().default(null),options:text(500),qty:z.number().int().min(1).max(10000),paid_minor:amount,displayed_unit_minor:amount.nullable(),item_discount_minor:amount.nullable(),sale_price:amount.positive(),brand_id:z.string().uuid().or(z.literal('')),type_id:z.string().uuid().or(z.literal('')),product_id:z.string().uuid().nullable(),product_revision:z.number().int().positive().nullable(),rule_keyword:text(60),reviewed:z.boolean()}).strict();
export const purchaseInput=z.object({request_id:z.string().uuid(),supplier_id:z.string().uuid().nullable().default(null),document_type:z.enum(['image','pdf','xlsx','csv','mixed']).default('image'),tax_mode:z.enum(['included','excluded','not_stated']).default('not_stated'),tax_minor:amount.nullable().default(null),supply_minor:amount.nullable().default(null),other_minor:amount,edits:z.array(z.object({field:text(80),before:text(200),after:text(200)}).strict()).max(200).default([]),captures:z.array(z.string().regex(/^[a-f0-9]{64}$/)).min(1).max(10),merchant:text(80).refine(s=>s.length>0),order_number:z.string().trim().min(1).max(80).regex(/^[A-Za-z0-9_-]+$/),purchased_on:z.string().regex(/^\d{4}-\d{2}-\d{2}$/).refine(s=>{const d=new Date(s+'T00:00:00Z');return !isNaN(d.getTime())&&d.toISOString().startsWith(s);}),currency:z.enum(['KRW','JPY','USD','CNY']),shipping_minor:amount,discount_minor:amount,total_minor:amount,krw_paid:amount.nullable(),exchange_rate:z.number().positive().max(100000).nullable(),allocation:z.enum(['value','quantity','equal','manual']),received:z.boolean(),rounding_confirmed:z.boolean(),lines:z.array(purchaseLineInput).min(1).max(50)}).strict();
export type PurchaseInput=z.infer<typeof purchaseInput>;
export function allocate(total:number,weights:number[]){
 if(!Number.isSafeInteger(total)||total<0||weights.some(x=>!Number.isSafeInteger(x)||x<0)||!weights.length)throw new Fault(400,'금액 또는 배분 기준을 확인하세요.');
 if(!total)return weights.map(()=>0);
 const sum=weights.reduce((a,b)=>a+b,0);if(!sum)throw new Fault(400,'0원 상품은 수량 또는 균등 배분을 선택하세요.');
 const denominator=BigInt(sum),rows=weights.map((v,i)=>{const n=BigInt(total)*BigInt(v);return {i,value:Number(n/denominator),remainder:n%denominator};});
 let rest=total-rows.reduce((n,r)=>n+r.value,0);
 for(const row of [...rows].sort((a,b)=>a.remainder===b.remainder?a.i-b.i:a.remainder>b.remainder?-1:1)){if(rest--<=0)break;row.value++;}
 return rows.map(r=>r.value);
}
export function purchaseCosts(o:Pick<PurchaseInput,'currency'|'shipping_minor'|'discount_minor'|'total_minor'|'krw_paid'|'exchange_rate'|'allocation'|'lines'|'tax_mode'|'tax_minor'|'supply_minor'|'other_minor'>){
 if(o.tax_mode==='excluded'&&o.tax_minor===null||o.tax_mode==='not_stated'&&o.tax_minor!==null)throw new Fault(400,'부가세 포함 여부를 확인하세요.');
 for(const l of o.lines)if(l.displayed_unit_minor!==null&&l.item_discount_minor!==null&&l.displayed_unit_minor*l.qty-l.item_discount_minor!==l.paid_minor)throw new Fault(400,'수량 × 표시단가 − 개별할인과 상품 금액이 다릅니다.');
 for(const l of o.lines){if(l.supply_minor!==null&&l.tax_minor!==null&&o.tax_mode==='included'&&l.supply_minor+l.tax_minor!==l.paid_minor)throw new Fault(400,'공급가액 + 부가세와 상품 금액이 다릅니다.');if(l.supply_minor!==null&&o.tax_mode==='excluded'&&l.supply_minor!==l.paid_minor)throw new Fault(400,'별도 세금 상품의 공급가액을 확인하세요.');}
 if(o.tax_minor!==null&&o.lines.every(l=>l.tax_minor!==null)&&o.lines.reduce((n,l)=>n+l.tax_minor!,0)!==o.tax_minor)throw new Fault(400,'상품별 부가세와 전체 부가세 합계가 다릅니다.');
 const vat=o.tax_mode==='excluded'?o.tax_minor!:0;
 const gross=o.lines.reduce((n,l)=>n+l.paid_minor,0);
 if(o.supply_minor!==null&&o.supply_minor!==undefined&&((o.tax_mode==='included'&&o.tax_minor!==null&&o.supply_minor+o.tax_minor!==gross)||(o.tax_mode==='excluded'&&o.supply_minor!==gross)))throw new Fault(400,'표시 공급가액·부가세와 상품 금액 합계를 확인하세요.');
 if(!Number.isSafeInteger(gross)||gross-o.discount_minor<0||gross-o.discount_minor+o.shipping_minor+o.other_minor+vat!==o.total_minor)throw new Fault(400,'상품 금액 − 공통 할인 + 별도 부가세·배송비·기타 비용이 실제 결제액과 다릅니다.');
 const weights=o.lines.map(l=>o.allocation==='quantity'?l.qty:o.allocation==='equal'?1:l.paid_minor);
 const manual=(key:'custom_discount_minor'|'custom_shipping_minor'|'custom_other_minor',total:number)=>{const values=o.lines.map(l=>l[key]);if(values.some(v=>v===null)||values.reduce((n,v)=>n!+v!,0)!==total)throw new Fault(400,'상품별 직접 배분 합계가 공통 비용과 다릅니다.');return values as number[];};
 const discounts=o.allocation==='manual'?manual('custom_discount_minor',o.discount_minor):allocate(o.discount_minor,weights),shipping=o.allocation==='manual'?manual('custom_shipping_minor',o.shipping_minor):allocate(o.shipping_minor,weights),extras=o.allocation==='manual'?manual('custom_other_minor',o.other_minor+vat):allocate(o.other_minor+vat,weights);
 const net=o.lines.map((l,i)=>l.paid_minor-discounts[i]+extras[i]);if(net.some(n=>n<0))throw new Fault(400,'배분 할인액이 상품 금액을 초과합니다. 금액 기준을 선택하세요.');
 let totalKRW=o.total_minor;
 if(o.currency!=='KRW'){if(o.krw_paid===null&&o.exchange_rate===null)throw new Fault(400,'실제 원화 결제금액 또는 확인한 환율이 필요합니다.');totalKRW=o.krw_paid??Math.round(o.total_minor/scale(o.currency)*o.exchange_rate!);}
 if(totalKRW>100000000||!Number.isSafeInteger(totalKRW))throw new Fault(400,'원화 총액을 확인하세요.');
 const flat=o.currency==='KRW'?net.flatMap((v,i)=>[v,shipping[i]]):allocate(totalKRW,net.flatMap((v,i)=>[v,shipping[i]]));
 const lines=o.lines.map((l,i)=>{const goods_krw=flat[2*i],shipping_krw=flat[2*i+1],unit_cost=Math.round(goods_krw/l.qty),unit_shipping=Math.round(shipping_krw/l.qty);return {discount_minor:discounts[i],shipping_minor:shipping[i],extra_minor:extras[i],net_minor:net[i],goods_krw,shipping_krw,unit_cost,unit_shipping,rounding_delta:l.qty*(unit_cost+unit_shipping)-goods_krw-shipping_krw};});
 return {total_krw:totalKRW,lines,rounding:lines.some(l=>l.rounding_delta!==0)};
}
export function recommend(name:string,options:string,categories:any[],products:any[],rules:any[]){
 const key=norm(name+' '+options);
 const rule=[...rules].filter(r=>key.includes(norm(r.keyword))).sort((a,b)=>b.keyword.length-a.keyword.length)[0];
 if(rule&&categories.some(c=>c.id===rule.brand_id)&&categories.some(c=>c.id===rule.type_id&&c.parent_id===rule.brand_id))return {brand_id:rule.brand_id,type_id:rule.type_id,brand:'',type:'',reason:'이전 분류 규칙'};
 const old=products.find(p=>norm(p.data.name)===norm(name)&&norm(p.data.options)===norm(options));
 if(old)return {brand_id:old.data.brand_id||'',type_id:old.data.type_id||'',brand:'',type:'',reason:'기존 동일 상품',product_id:old.id};
 let brand=key.includes('치이카와')?'치이카와':/쿠로미|산리오|마이멜로디|시나모롤/.test(key)?'산리오':'';
 let type=/키링|열쇠고리/.test(key)?'키링':/피규어/.test(key)?'피규어':/샤프|볼펜|연필|노트/.test(key)?'문구':'';
 const b=categories.find(c=>!c.parent_id&&key.includes(norm(c.name)))||categories.find(c=>!c.parent_id&&norm(c.name)===norm(brand));
 const t=b&&categories.find(c=>c.parent_id===b.id&&(key.includes(norm(c.name))||norm(c.name)===norm(type)));
 return {brand_id:b?.id||'',type_id:t?.id||'',brand:b?'':brand,type:t?'':type,reason:'상품명 키워드'};
}
