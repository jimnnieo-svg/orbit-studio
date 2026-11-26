import { z } from 'zod';
export class Fault extends Error { constructor(public status: number, message: string) { super(message); } }
export const money = z.number().int().min(0).max(100000000);
export const productInput = z.object({
 brand_id:z.string().uuid().or(z.literal('')).default(''), type_id:z.string().uuid().or(z.literal('')).default(''), archived:z.boolean().default(false), low_stock_threshold:z.number().int().min(0).max(100000).default(3),
 photo_ids:z.array(z.string().uuid()).max(30).refine(a=>new Set(a).size===a.length).optional(), primary_photo:z.string().uuid().nullable().optional(),
 costs_confirmed:z.boolean().optional(),
 name:z.string().trim().min(1).max(120), sku:z.string().max(80).default(''), options:z.string().max(500).default(''),
 condition:z.string().max(300).default(''), measurements:z.string().max(500).default(''), delivery_terms:z.string().max(500).default(''), notes:z.string().max(2000).default(''),
 sale_price:money, purchase_cost:money.default(0), inbound_shipping_unit:money.default(0), packaging_cost:money.default(0),
 fee_bps:z.number().int().min(0).max(10000).default(0)
}).strict();
export const templateInput = z.object({title:z.string().trim().min(1).max(50), subtitle:z.string().max(80), background:z.string().regex(/^#[0-9a-fA-F]{6}$/), accent:z.string().regex(/^#[0-9a-fA-F]{6}$/)}).strict();
export const saleInput = z.object({id:z.string().uuid(), product_id:z.string().uuid(), qty:z.number().int().min(1).max(100000), unit_price:money, discount:money.default(0), shipping_actual:money.default(0), shipping_charged:money.default(0), channel:z.string().trim().min(1).max(40)}).strict();
export function financials(p: z.infer<typeof productInput>, s:z.infer<typeof saleInput>) {
 const net=s.qty*s.unit_price-s.discount;
 if(net<0) throw new Fault(400,'할인은 상품 금액을 넘을 수 없습니다.');
 const fee=Number((BigInt(net)*BigInt(p.fee_bps)+5000n)/10000n);
 const revenue=net+s.shipping_charged;
 const cost=s.qty*(p.purchase_cost+p.inbound_shipping_unit+p.packaging_cost)+s.shipping_actual+fee;
 return {...(p.costs_confirmed===false?{estimated:true}:{}),revenue,cost,profit:revenue-cost,fee,margin_pct:revenue?Math.round((revenue-cost)/revenue*10000)/100:0};
}
export function listing(p:z.infer<typeof productInput>, channel:string) {
 const intro=channel==='당근'?'관심 있으시면 채팅 주세요.':channel==='번개장터'?'구매 전 옵션을 확인해 주세요.':'상품 정보를 확인해 주세요.';
 return [p.name,`가격: ${p.sale_price.toLocaleString('ko-KR')}원`,p.sku&&`상품 번호: ${p.sku}`,p.options&&`옵션: ${p.options}`,p.condition&&`상태: ${p.condition}`,p.measurements&&`실측: ${p.measurements}`,p.delivery_terms&&`배송·거래: ${p.delivery_terms}`,p.notes,intro].filter(Boolean).join('\n');
}
export async function sha256(bytes:ArrayBuffer|Uint8Array) {return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes as BufferSource)),b=>b.toString(16).padStart(2,'0')).join('');}
export const defaultTemplate={title:'ORBIT MOOD',subtitle:'일상에 더하는 작은 취향',background:'#faf5ee',accent:'#dca8b8'};
