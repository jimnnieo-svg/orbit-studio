'use client';
import { useEffect, useState } from 'react';
import { requestHeaders, downloadFile } from './ax-workspace';
const events: Record<string, string> = { received: '주문 접수', awaiting_payment: '결제 대기', confirm_payment: '결제 확인', prepare: '배송 준비', ship: '발송 완료', complete: '거래 완료', settle: '입금 확인', cancel: '취소', return: '반품', expired: '예약 만료' };
const labels: Record<string, string> = { awaiting_payment: '결제 대기', paid: '결제 확인', preparing: '배송 준비', shipped: '발송 완료', completed: '거래 완료', cancelled: '취소', returned: '반품', expired: '예약 만료' };
async function api(path: string, body?: any, method = 'POST') { const r = await fetch('/api/shop/admin/' + path, body === undefined ? { headers: requestHeaders() } : { method, headers: { ...requestHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); const d: any = await r.json(); if (!r.ok)
    throw Error(d.error); return d; }
export function CustomerOrders({ user, assets, onRefresh }: {
    user: any;
    assets: any[];
    onRefresh: () => Promise<void>;
}) {
    const [orders, setOrders] = useState<any[]>([]), [products, setProducts] = useState<any[]>([]), [summary, setSummary] = useState<any>({}), [notice, setNotice] = useState('불러오는 중입니다.'), [busy, setBusy] = useState(false), [focused, setFocused] = useState(''), [filter, setFilter] = useState('all');
    const manage = user.role !== 'cs';
    async function refresh() { setOrders(await api('orders')); if (manage) {
        setProducts(await api('listings'));
        setSummary(await api('summary'));
    } }
    useEffect(() => { let stopped = false; const run = () => refresh().then(() => { if (!stopped)
        setNotice('접수된 주문을 자동으로 불러왔습니다.'); }).catch(e => { if (!stopped)
        setNotice(e.message); }); run(); const timer = setInterval(run, 15000); return () => { stopped = true; clearInterval(timer); }; }, [user.role]);
    async function work(fn: () => Promise<void>) { setBusy(true); try {
        await fn();
        await refresh();
        await onRefresh();
    }
    catch (e) {
        setNotice((e as Error).message);
    }
    finally {
        setBusy(false);
    } }
    const current = orders.find(o => o.id === focused);
    return <><p role="status" id="customer-order-notice">{busy ? '처리 중입니다…' : notice}</p><div className="toolbar"><a href="/shop" target="_blank" rel="noreferrer">고객용 판매 페이지</a><button onClick={() => work(refresh)}>주문 새로고침</button>{manage && <><button onClick={() => work(async () => { const b = await api('sync', { scenario: 'paid' }); setNotice('모의 주문 수집 완료 · 주문 통합에서 검토·승인하세요. ' + b.batch.id); })}>네이버 모의 주문 동기화</button><button onClick={() => work(async () => { await api('expire', {}); })}>만료 예약 정리</button><button onClick={() => work(() => downloadFile('shop/admin/shipping-export', 'orbit-shipping.xlsx'))}>배송 Excel 다운로드</button></>}</div>{manage && <><div className="metrics"><article>결제 대기<strong>{orders.filter(o => o.status === 'awaiting_payment').length}건</strong></article><article>예상 정산액<strong>{(summary.expected_settlement || 0).toLocaleString()}원</strong></article><article>판매 이익<strong>{(summary.profit || 0).toLocaleString()}원</strong></article><article>확인된 실제 이익<strong>{summary.actual_profit === null ? '미입금' : (summary.actual_profit || 0).toLocaleString() + '원'}</strong></article></div><details className="panel"><summary>판매 페이지 상품 연결</summary><p>기존 상품·옵션·가격을 재사용합니다. 고객에게 보일 완성 사진을 선택하세요.</p>{products.map(p => <form key={p.id} className="toolbar" onSubmit={e => { e.preventDefault(); const f = new FormData(e.currentTarget); work(async () => { await api('listings', { product_id: p.id, asset_id: f.get('asset') || null, enabled: f.get('enabled') === 'on' }, 'PUT'); }); }}><span>{p.name} / {p.options} · 실재고 {p.stock}, 예약 {p.reserved}, 주문 가능 {p.available}</span><select aria-label={p.name + ' 판매 사진'} name="asset" defaultValue={p.asset_id || ''}><option value="">완성 사진 선택</option>{assets.filter(a => a.product_id === p.id && a.kind === 'render').map(a => <option key={a.id} value={a.id}>{a.id.slice(0, 8)} · 완성본</option>)}</select><label><input type="checkbox" name="enabled" defaultChecked={p.enabled}/>판매 페이지 연결</label><button disabled={busy}>연결 저장</button></form>)}</details></>}
 <label>주문 상태<select value={filter} onChange={e => setFilter(e.target.value)}><option value="all">전체</option>{Object.entries(labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label><div className="table-wrap"><table><thead><tr><th>주문번호</th><th>상태</th><th>상품 · 옵션</th><th>접수</th></tr></thead><tbody>{orders.filter(o => filter === 'all' || o.status === filter).map(o => <tr key={o.id}><td><button onClick={() => setFocused(o.id)}>{o.id.slice(0, 8)}</button></td><td>{labels[o.status]}</td><td>{o.lines.map((l: any) => l.data.name + ' / ' + l.data.options + ' ' + l.qty + '개').join(', ')}</td><td>{new Date(o.created).toLocaleString('ko-KR')}</td></tr>)}</tbody></table></div>
 {current && <section className="panel"><h2>주문 처리 · {labels[current.status]}</h2><p style={{ overflowWrap: 'anywhere' }}>{current.id}</p><p>{current.delivery.name} · {current.delivery.phone}</p><p>{current.delivery.postal} {current.delivery.address} · {current.shipping_method === 'parcel' ? '택배' : '방문 수령'}</p>{current.tracking && <p>{current.carrier} {current.tracking}</p>}<p>이력: {current.events.map((e: any) => (events[e.action] || e.action)).join(' → ')}</p>{manage && <form onSubmit={e => { e.preventDefault(); const f = new FormData(e.currentTarget), action = String(f.get('action')); const b: any = { version: current.version, action }; if (action === 'confirm_payment') {
        b.confirmed = f.get('confirmed') === 'on';
        b.reference = f.get('reference');
        b.shipping_actual = Number(f.get('shipping_actual'));
    } if (action === 'ship') {
        b.carrier = f.get('carrier');
        b.tracking = f.get('tracking');
    } if (action === 'settle')
        b.actual_settlement = Number(f.get('actual_settlement')); work(async () => { await api('orders/' + current.id, b); }); }}><div className="form-grid"><label>처리<select name="action" aria-label="주문 처리 작업"><option value="confirm_payment">결제 확인</option><option value="prepare">배송 준비</option><option value="ship">발송 완료</option><option value="complete">거래 완료</option><option value="cancel">취소 · 재고 복원</option><option value="return">반품 수령 · 재고 복원</option><option value="settle">실제 입금 기록</option></select></label><label>결제 확인 근거<input name="reference" placeholder="가상 확인 기록 번호"/></label><label>발송 배송비<input name="shipping_actual" type="number" min="0" defaultValue="0"/></label><label>택배사<input name="carrier"/></label><label>운송장 번호<input name="tracking"/></label><label>실제 입금액<input name="actual_settlement" type="number" min="0" defaultValue="0"/></label></div><label><input name="confirmed" type="checkbox"/>판매자가 결제 내역을 직접 확인했습니다</label><button disabled={busy} className="primary">선택 처리 적용</button></form>}</section>}
 </>;
}
