import { Fault } from './commerce';
import { normalize, fields } from './order-rules';
// Transport is injected. No live credentials or external network calls are enabled.
export interface NaverTransport {
    changes(cursor?: {
        moreFrom: string;
        moreSequence: number;
    }): Promise<{
        data: {
            lastChangeStatuses: {
                productOrderId: string;
            }[];
            more?: {
                moreFrom: string;
                moreSequence: number;
            };
        };
    }>;
    details(ids: string[]): Promise<{
        data: any[];
    }>;
}
export class ProviderError extends Error {
    constructor(public status: number) { super('Provider request failed'); }
}
export async function collectNaver(transport: NaverTransport, wait = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms))) {
    async function retry<T>(fn: () => Promise<T>): Promise<T> { for (let attempt = 0;; attempt++) {
        try {
            return await fn();
        }
        catch (e) {
            if (e instanceof ProviderError && [401, 403].includes(e.status))
                throw new Fault(401, '판매자 인증이 만료됐거나 API 권한이 없습니다. 다시 인증하세요.');
            if (!(e instanceof ProviderError) || ![429, 500, 502, 503, 504].includes(e.status) || attempt >= 2)
                throw new Fault(502, '주문 수집에 실패했습니다. 기존 자료는 그대로이며 다시 동기화할 수 있습니다.');
            await wait(200 * (attempt + 1));
        }
    } }
    const ids = new Set<string>(), seen = new Set<string>();
    let cursor: undefined | {
        moreFrom: string;
        moreSequence: number;
    };
    for (let page = 0;; page++) {
        if (page >= 30)
            throw new Fault(502, '수집 페이지 한도를 초과했습니다. 조회 기간을 나누세요.');
        const result = await retry(() => transport.changes(cursor));
        if (!Array.isArray(result.data?.lastChangeStatuses))
            throw new Fault(502, '변경 주문 응답 형식 오류입니다.');
        for (const e of result.data.lastChangeStatuses) {
            if (typeof e.productOrderId !== 'string' || !e.productOrderId)
                throw new Fault(502, '상품 주문번호가 누락되었습니다.');
            ids.add(e.productOrderId);
            if (ids.size > 2000)
                throw new Fault(502, '한 번에 2,000개 주문까지 수집합니다.');
        }
        cursor = result.data.more;
        if (!cursor)
            break;
        const key = JSON.stringify(cursor);
        if (seen.has(key))
            throw new Fault(502, '페이지 커서가 반복되어 수집을 중단했습니다.');
        seen.add(key);
    }
    const records = new Map<string, any>(), list = [...ids];
    for (let i = 0; i < list.length; i += 100) {
        const group = list.slice(i, i + 100), response = await retry(() => transport.details(group));
        if (!Array.isArray(response.data))
            throw new Fault(502, '상세 주문 응답 형식 오류입니다.');
        for (const raw of response.data) {
            const id = raw.productOrderId;
            if (!group.includes(id))
                throw new Fault(502, '요청하지 않은 상세 주문입니다.');
            if (records.has(id) && JSON.stringify(records.get(id)) !== JSON.stringify(raw))
                throw new Fault(502, '상세 주문이 충돌합니다.');
            records.set(id, raw);
        }
        if (group.some(id => !records.has(id)))
            throw new Fault(502, '일부 상세 주문이 누락됐습니다. 재시도 전까지 반영하지 않습니다.');
    }
    const mapping = Object.fromEntries(Object.keys(fields).map(k => [k, k]));
    return list.map(id => { const raw = records.get(id); return normalize(raw.normalized, mapping, '네이버 모의'); });
}
export function mockNaver(products: any[], cancel = false): NaverTransport { const rows = products.slice(0, 2).map((p, i) => { const d = JSON.parse(p.data); return { productOrderId: 'SIM-NAVER-' + p.id, normalized: { order_id: 'SIM-NAVER-' + p.id, line_id: '1', sku: d.sku, option: d.options, qty: 1, unit_price: d.sale_price, fee_rate: d.fee_bps / 100, discount: 0, shipping_charged: 0, shipping_actual: 0, status: cancel ? 'cancelled' : 'paid', actual_settlement: '' } }; }); return { async changes(cursor) { return { data: { lastChangeStatuses: (cursor ? rows.slice(1) : rows.slice(0, 1)).map(r => ({ productOrderId: r.productOrderId })), ...(!cursor && rows.length > 1 ? { more: { moreFrom: '2026-11-27T00:00:00+09:00', moreSequence: 1 } } : {}) } }; }, async details(ids) { return { data: rows.filter(r => ids.includes(r.productOrderId)) }; } }; }
