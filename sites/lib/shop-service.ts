import { collectNaver, mockNaver } from './naver-adapter';
import { axAPI } from './ax-service';
import { fields } from './order-rules';
import { z } from 'zod';
import { Fault, financials, sha256 } from './commerce';
import { authorize, allow, boundedJSON, reply, uid, now, Actor } from './access';
import { exportCSV, exportXLSX } from './order-files';
const uuid = z.string().uuid(), amount = z.number().int().min(0).max(100000000);
const customerInput = z.object({ request_key: uuid, items: z.array(z.object({ product_id: uuid, unit_price: amount, qty: z.number().int().min(1).max(20) }).strict()).min(1).max(20), shipping_method: z.enum(['parcel', 'pickup']), delivery: z.object({ name: z.string().trim().min(2).max(60), phone: z.string().regex(/^[0-9+() -]{8,25}$/), postal: z.string().regex(/^\d{5}$/), address: z.string().trim().min(5).max(200) }).strict() }).strict();
export const shopTables = ['shop_listings', 'shop_orders', 'shop_lines', 'shop_reservations', 'shop_events'];
export async function expireReservations(db: D1Database) { return db.prepare("UPDATE shop_orders SET status='expired',version=version+1 WHERE status='awaiting_payment' AND expires_at<=strftime('%Y-%m-%dT%H:%M:%fZ','now')").run(); }
const event = (db: D1Database, id: string, action: string, actor: string) => db.prepare('INSERT INTO shop_events(id,order_id,action,actor,created) VALUES(?,?,?,?,?)').bind(uid(), id, action, actor, now());
const guard = (db: D1Database, query: string, values: any[]) => db.prepare(`INSERT INTO ax_guards(id,valid) SELECT ?,CASE WHEN (${query}) THEN 1 ELSE 0 END`).bind(uid(), ...values);
async function batch(db: D1Database, statements: D1PreparedStatement[]) { try {
    await db.batch([...statements, db.prepare('DELETE FROM ax_guards')]);
}
catch {
    throw new Fault(409, '재고 또는 주문이 변경되었습니다. 다시 확인해 주세요.');
} }
async function rate(db: D1Database, id: string) { const window = Math.floor(Date.now() / 60000); const result = await db.prepare('INSERT INTO shop_rate(id,window,count) VALUES(?,?,1) ON CONFLICT(id) DO UPDATE SET count=CASE WHEN window=excluded.window THEN count+1 ELSE 1 END,window=excluded.window RETURNING count').bind(await sha256(new TextEncoder().encode(id)), window).first<any>(); if (result.count > 30)
    throw new Fault(429, '요청이 많습니다. 1분 뒤 다시 시도해 주세요.'); }
export async function orderDetail(db: D1Database, id: string, customer?: string, cs = false) {
    const o = await db.prepare('SELECT * FROM shop_orders WHERE id=?' + (customer ? ' AND customer_id=?' : '')).bind(...(customer ? [id, customer] : [id])).first<any>();
    if (!o)
        throw new Fault(404, '주문을 찾을 수 없습니다.');
    const lines = (await db.prepare('SELECT * FROM shop_lines WHERE order_id=? ORDER BY id').bind(id).all<any>()).results.map(l => ({ ...l, data: JSON.parse(l.data) }));
    const events = (await db.prepare('SELECT action,created FROM shop_events WHERE order_id=? ORDER BY created,id').bind(id).all()).results;
    const result: any = { ...o, delivery: JSON.parse(o.delivery), lines, events };
    if (customer || cs) {
        delete result.customer_id;
        delete result.request_key;
        delete result.request_hash;
        delete result.payment_reference;
        delete result.actual_settlement;
        delete result.shipping_actual;
        result.lines = lines.map(l => ({ id: l.id, product_id: l.product_id, qty: l.qty, data: { name: l.data.name, sku: l.data.sku, options: l.data.options, sale_price: l.data.sale_price } }));
    }
    return result;
}
async function listings(db: D1Database, admin = false) { const rows = (await db.prepare(`SELECT p.*,l.asset_id,l.enabled,COALESCE((SELECT SUM(qty) FROM shop_reservations WHERE product_id=p.id),0) reserved FROM products p ${admin ? 'LEFT' : 'INNER'} JOIN shop_listings l ON l.id=p.id ${admin ? '' : "WHERE l.enabled=1 AND COALESCE(json_extract(p.data,'$.archived'),0)=0"} ORDER BY p.created DESC LIMIT 1000`).all<any>()).results; return rows.map(p => { const d = JSON.parse(p.data); return { id: p.id, name: d.name, sku: d.sku, options: d.options, condition: d.condition, measurements: d.measurements, delivery_terms: d.delivery_terms, sale_price: d.sale_price, available: p.stock - p.reserved, reserved: admin ? p.reserved : undefined, stock: admin ? p.stock : undefined, asset_id: p.asset_id, enabled: !!p.enabled }; }); }
export async function shopAPI(request: Request, env: any, dev: boolean, path: string[]) {
    const db: D1Database = env.DB;
    if (!db || !env.BUCKET)
        throw new Fault(503, '저장소 연결이 필요합니다.');
    const method = request.method, url = new URL(request.url), admin = path[1] === 'admin', action = path[admin ? 2 : 1], id = path[admin ? 3 : 2];
    if (!['GET', 'HEAD'].includes(method) && (request.headers.get('Origin') !== url.origin || request.headers.get('X-Orbit-Request') !== '1'))
        throw new Fault(403, '허용되지 않은 요청입니다.');
    let actor: Actor | undefined;
    if (admin) {
        actor = await authorize(request, env, dev);
        allow(actor, 'admin', 'md', 'cs');
        if (method !== 'GET')
            allow(actor, 'admin', 'md');
    }
    if (await db.prepare("SELECT 1 FROM restore_jobs WHERE status='staging'").first())
        throw new Fault(409, '복원 중에는 주문을 처리할 수 없습니다.');
    await expireReservations(db);
    if (!admin && action === 'products' && method === 'GET') {
        const all = await listings(db);
        if (id) {
            const p = all.find(p => p.id === id);
            if (!p)
                throw new Fault(404, '판매 중인 상품이 없습니다.');
            return reply(p);
        }
        return reply(all);
    }
    if (!admin && action === 'images' && method === 'GET') {
        const a = await db.prepare("SELECT a.* FROM assets a JOIN shop_listings l ON l.asset_id=a.id WHERE a.id=? AND a.kind='render' AND l.enabled=1").bind(id).first<any>();
        if (!a)
            throw new Fault(404, '사진이 없습니다.');
        const object = await env.BUCKET.get(a.key);
        if (!object)
            throw new Fault(404, '사진이 없습니다.');
        return new Response(object.body, { headers: { 'Content-Type': a.mime, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' } });
    }
    if (admin) {
        if (action === 'sync' && method === 'POST') {
            if (env.ORBIT_DATA_MODE !== 'demo' && !dev)
                throw new Fault(403, '모의 동기화는 가상 저장소 전용입니다.');
            const b = z.object({ scenario: z.enum(['paid', 'cancelled']) }).strict().parse(await boundedJSON(request));
            const products = (await db.prepare("SELECT * FROM products WHERE json_extract(data,'$.sku')<>'' ORDER BY created,id LIMIT 2").all<any>()).results;
            if (!products.length)
                throw new Fault(400, '상품코드가 있는 가상 상품을 먼저 등록하세요.');
            const rows = await collectNaver(mockNaver(products, b.scenario === 'cancelled')), keys = Object.keys(fields), form = new FormData();
            form.append('files', new File([exportCSV(keys, rows.map(row => keys.map(k => row[k] ?? ''))) as BlobPart], 'naver-simulation.csv', { type: 'text/csv' }));
            form.append('settings', JSON.stringify([{ channel: '네이버 모의', mapping: Object.fromEntries(keys.map(k => [k, k])) }]));
            return await axAPI(new Request(url.origin + '/api/ax/imports', { method: 'POST', body: form }), db, actor!, ['ax', 'imports']);
        }
        if (action === 'listings' && method === 'GET') {
            allow(actor!, 'admin', 'md');
            return reply(await listings(db, true));
        }
        if (action === 'listings' && method === 'PUT') {
            const b = z.object({ product_id: uuid, asset_id: uuid.nullable(), enabled: z.boolean() }).strict().parse(await boundedJSON(request));
            if (b.enabled && !b.asset_id)
                throw new Fault(400, '고객에게 보여줄 완성 사진을 선택하세요.');
            const checks = [guard(db, 'EXISTS(SELECT 1 FROM products WHERE id=?)', [b.product_id])];
            if (b.asset_id)
                checks.push(guard(db, "EXISTS(SELECT 1 FROM assets WHERE id=? AND product_id=? AND kind='render')", [b.asset_id, b.product_id]));
            await batch(db, [...checks, db.prepare('INSERT INTO shop_listings(id,asset_id,enabled) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET asset_id=excluded.asset_id,enabled=excluded.enabled').bind(b.product_id, b.asset_id, Number(b.enabled))]);
            return reply({ ok: true });
        }
        if (action === 'expire' && method === 'POST')
            return reply({ ok: true });
        if (action === 'orders' && method === 'GET') {
            if (id)
                return reply(await orderDetail(db, id, undefined, actor!.role === 'cs'));
            const rows = (await db.prepare('SELECT id FROM shop_orders ORDER BY created DESC LIMIT 200').all<any>()).results;
            return reply(await Promise.all(rows.map(o => orderDetail(db, o.id, undefined, actor!.role === 'cs'))));
        }
        if (action === 'shipping-export' && method === 'GET') {
            allow(actor!, 'admin', 'md');
            const orders = (await db.prepare("SELECT id FROM shop_orders WHERE status='preparing' ORDER BY created").all<any>()).results;
            const rows = [];
            for (const o of orders) {
                const d = await orderDetail(db, o.id);
                for (const l of d.lines)
                    rows.push([d.id, d.delivery.name, d.delivery.phone, d.delivery.postal, d.delivery.address, d.shipping_method, l.data.sku, l.data.options, l.qty]);
            }
            return new Response(exportXLSX(['주문번호', '수령인', '연락처', '우편번호', '주소', '배송방법', '상품코드', '옵션', '수량'], rows) as BodyInit, { headers: { 'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'Content-Disposition': 'attachment; filename="orbit-shipping.xlsx"', 'Cache-Control': 'no-store' } });
        }
        if (action === 'orders' && id && method === 'POST') {
            const b = z.object({ version: z.number().int().positive(), action: z.enum(['confirm_payment', 'prepare', 'ship', 'complete', 'cancel', 'return', 'settle']), confirmed: z.boolean().optional(), reference: z.string().trim().min(2).max(120).optional(), carrier: z.string().trim().min(2).max(50).optional(), tracking: z.string().regex(/^[A-Za-z0-9-]{4,50}$/).optional(), shipping_actual: amount.optional(), actual_settlement: amount.optional() }).strict().parse(await boundedJSON(request));
            const old = await orderDetail(db, id);
            if (old.version !== b.version)
                throw new Fault(409, '주문이 변경되었습니다. 다시 조회하세요.');
            const transitions: Record<string, string[]> = { confirm_payment: ['awaiting_payment'], prepare: ['paid'], ship: ['preparing'], complete: ['shipped'], cancel: ['awaiting_payment', 'paid', 'preparing'], return: ['shipped', 'completed'], settle: ['paid', 'preparing', 'shipped', 'completed'] };
            if (!transitions[b.action].includes(old.status))
                throw new Fault(409, '현재 주문 상태에서 처리할 수 없습니다.');
            const statuses: Record<string, string> = { confirm_payment: 'paid', prepare: 'preparing', ship: 'shipped', complete: 'completed', cancel: 'cancelled', return: 'returned', settle: old.status };
            if (b.action === 'confirm_payment' && (!b.confirmed || !b.reference))
                throw new Fault(400, '판매자가 결제를 직접 확인하고 확인 근거를 입력하세요.');
            if (b.action === 'ship' && (!b.carrier || !b.tracking))
                throw new Fault(400, '택배사와 운송장 번호를 입력하세요.');
            if (b.action === 'settle' && b.actual_settlement === undefined)
                throw new Fault(400, '실제 입금액을 입력하세요.');
            const statements = [guard(db, "EXISTS(SELECT 1 FROM shop_orders WHERE id=? AND version=? AND status=? AND (status<>? OR expires_at>strftime('%Y-%m-%dT%H:%M:%fZ','now')))", [id, b.version, old.status, 'awaiting_payment']), db.prepare('UPDATE shop_orders SET status=?,version=version+1,payment_reference=COALESCE(?,payment_reference),carrier=COALESCE(?,carrier),tracking=COALESCE(?,tracking),shipping_actual=COALESCE(?,shipping_actual),actual_settlement=COALESCE(?,actual_settlement) WHERE id=?').bind(statuses[b.action], b.action === 'confirm_payment' ? b.reference : null, b.action === 'ship' ? b.carrier : null, b.action === 'ship' ? b.tracking : null, b.action === 'confirm_payment' ? (b.shipping_actual ?? 0) : null, b.action === 'settle' ? b.actual_settlement : null, id)];
            if (b.action === 'confirm_payment')
                for (let i = 0; i < old.lines.length; i++) {
                    const l = old.lines[i], sale = { id: l.sale_id, product_id: l.product_id, qty: l.qty, unit_price: l.data.sale_price, discount: 0, shipping_actual: i === 0 ? (b.shipping_actual ?? 0) : 0, shipping_charged: i === 0 ? old.shipping_charged : 0, channel: 'ORBIT MOOD' };
                    statements.push(db.prepare("INSERT INTO sales(id,product_id,qty,data,status,created) VALUES(?,?,?,?,'complete',?)").bind(l.sale_id, l.product_id, l.qty, JSON.stringify({ ...financials(l.data, sale), request: sale, product: l.data }), now()));
                }
            if (['cancel', 'return'].includes(b.action))
                statements.push(db.prepare("UPDATE sales SET status='cancelled' WHERE id IN (SELECT sale_id FROM shop_lines WHERE order_id=?) AND status='complete'").bind(id));
            statements.push(event(db, id, b.action, actor!.id));
            await batch(db, statements);
            return reply(await orderDetail(db, id));
        }
        if (action === 'summary' && method === 'GET') {
            allow(actor!, 'admin', 'md');
            const rows = (await db.prepare("SELECT s.data,o.actual_settlement,o.id FROM sales s JOIN shop_lines l ON l.sale_id=s.id JOIN shop_orders o ON o.id=l.order_id WHERE s.status='complete'").all<any>()).results;
            let revenue = 0, profit = 0, expected = 0, cost = 0;
            const actual = new Map();
            for (const row of rows) {
                const f = JSON.parse(row.data);
                revenue += f.revenue;
                profit += f.profit;
                expected += f.revenue - f.fee;
                if (row.actual_settlement !== null) {
                    actual.set(row.id, row.actual_settlement);
                    cost += f.cost - f.fee;
                }
            }
            const counts = (await db.prepare('SELECT status,COUNT(*) count FROM shop_orders GROUP BY status').all()).results;
            return reply({ revenue, profit, expected_settlement: expected, actual_profit: actual.size ? [...actual.values()].reduce((a, b) => a + b, 0) - cost : null, counts });
        }
        throw new Fault(404, '업무를 찾을 수 없습니다.');
    }
    const customer = request.headers.get('oai-authenticated-user-id');
    if (!customer)
        throw new Fault(401, '주문 접수·조회는 ChatGPT 로그인이 필요합니다.');
    await rate(db, customer);
    if (action === 'orders' && method === 'GET') {
        if (id)
            return reply(await orderDetail(db, id, customer));
        const rows = (await db.prepare('SELECT id FROM shop_orders WHERE customer_id=? ORDER BY created DESC LIMIT 100').bind(customer).all<any>()).results;
        return reply(await Promise.all(rows.map(o => orderDetail(db, o.id, customer))));
    }
    if (action === 'orders' && method === 'POST' && !id) {
        if (env.ORBIT_DATA_MODE !== 'demo' && !dev)
            throw new Fault(503, '현재 주문 접수는 가상 시연 저장소에서만 가능합니다.');
        const b = customerInput.parse(await boundedJSON(request, 16000));
        if (new Set(b.items.map(i => i.product_id)).size !== b.items.length)
            throw new Fault(400, '같은 옵션은 수량으로 합쳐 주세요.');
        b.items.sort((a, b) => a.product_id.localeCompare(b.product_id));
        const hash = await sha256(new TextEncoder().encode(JSON.stringify(b))), existing = await db.prepare('SELECT id,request_hash FROM shop_orders WHERE customer_id=? AND request_key=?').bind(customer, b.request_key).first<any>();
        if (existing) {
            if (existing.request_hash !== hash)
                throw new Fault(409, '같은 접수 번호의 주문 내용이 다릅니다.');
            return reply(await orderDetail(db, existing.id, customer));
        }
        const order = uid(), expires = new Date(Date.now() + 30 * 60000).toISOString();
        const statements = [db.prepare("INSERT INTO shop_orders(id,customer_id,request_key,request_hash,status,delivery,shipping_method,shipping_charged,expires_at,created) VALUES(?,?,?,?,'awaiting_payment',?,?,?,?,?)").bind(order, customer, b.request_key, hash, JSON.stringify(b.delivery), b.shipping_method, b.shipping_method === 'parcel' ? 3000 : 0, expires, now())];
        for (const item of b.items) {
            const p = await db.prepare("SELECT p.* FROM products p JOIN shop_listings l ON l.id=p.id WHERE p.id=? AND l.enabled=1 AND COALESCE(json_extract(p.data,'$.archived'),0)=0").bind(item.product_id).first<any>();
            if (!p)
                throw new Fault(409, '판매가 중단된 상품입니다.');
            if (JSON.parse(p.data).sale_price !== item.unit_price)
                throw new Fault(409, '가격이 변경되었습니다. 새로고침 후 다시 확인하세요.');
            const line = uid();
            statements.push(guard(db, 'EXISTS(SELECT 1 FROM products p JOIN shop_listings l ON l.id=p.id WHERE p.id=? AND p.revision=? AND l.enabled=1)', [p.id, p.revision]), db.prepare('INSERT INTO shop_lines(id,order_id,product_id,qty,data,sale_id) VALUES(?,?,?,?,?,?)').bind(line, order, p.id, item.qty, p.data, uid()), db.prepare('INSERT INTO shop_reservations(id,product_id,order_id,qty) VALUES(?,?,?,?)').bind(line, p.id, order, item.qty));
        }
        statements.push(event(db, order, 'received', customer), event(db, order, 'awaiting_payment', customer));
        try {
            await batch(db, statements);
        }
        catch (e) {
            const retry = await db.prepare('SELECT id,request_hash FROM shop_orders WHERE customer_id=? AND request_key=?').bind(customer, b.request_key).first<any>();
            if (retry?.request_hash === hash)
                return reply(await orderDetail(db, retry.id, customer));
            throw e;
        }
        return reply(await orderDetail(db, order, customer), 201);
    }
    if (action === 'orders' && method === 'POST' && path[3] === 'cancel') {
        const old = await orderDetail(db, id, customer);
        if (old.status !== 'awaiting_payment')
            throw new Fault(409, '결제 확인 이후 취소·반품은 판매자에게 요청해 주세요.');
        await batch(db, [guard(db, "EXISTS(SELECT 1 FROM shop_orders WHERE id=? AND customer_id=? AND status='awaiting_payment' AND version=?)", [id, customer, old.version]), db.prepare("UPDATE shop_orders SET status='cancelled',version=version+1 WHERE id=?").bind(id), event(db, id, 'cancel', customer)]);
        return reply(await orderDetail(db, id, customer));
    }
    throw new Fault(404, '요청을 찾을 수 없습니다.');
}
