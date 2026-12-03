/* ORBIT STUDIO MVP — client-side UI. No CDN, no external browser dependencies. */
'use strict';
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const h = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const won = n => `${Math.round(Number(n)||0).toLocaleString('ko-KR')}원`;
const num = n => Number(n || 0);
const pad = s => String(s||'').replace(/[^a-zA-Z0-9가-힣 ]/g,'').slice(0,60);
const palettes = {pink:['핑크','#ffe1ed','#f06d99','#f7c6d9'],cream:['크림','#f9ebd6','#da957e','#efc6ac'],lavender:['라벤더','#e9dcf9','#a185ce','#c8b1ec'],sky:['스카이블루','#ddecfd','#559ed5','#9ccbee'],mint:['민트','#daf7ee','#429e89','#92dac7']};
const names = {dashboard:'대시보드',reconcile:'마감 · 취소 검산',design:'디자인 상담실',products:'상품 · 재고',poster:'판매 이미지',draft:'판매글 작성',sales:'판매 · 수익'};
const state = {tab:'dashboard',health:null,template:null,products:[],dashboard:null,sales:[],reconcile:null,reconcileOpen:false,reconcileForm:null,reconcileExample:null,
  selectedProduct:0,photos:[],photoOrder:[],poster:null,draft:null,
  styleForm:null,chat:[],suggestion:null,comparisonId:0,uploadRole:'item',uploadMethod:'auto',
  cropPhotoId:0,cropRect:null};
async function api(path, opts={}){
  const res = await fetch(path,{...opts,headers: opts.body instanceof FormData ? {} : {'Content-Type':'application/json',...(opts.headers||{})}});
  if(!res.ok){let message=`HTTP ${res.status}`;try{let obj=await res.json();message=typeof obj.detail==='string'?obj.detail:JSON.stringify(obj.detail)}catch{}throw new Error(message)}
  return res.json();
}
const post=(path,obj)=>api(path,{method:'POST',body:JSON.stringify(obj)});
const put=(path,obj)=>api(path,{method:'PUT',body:JSON.stringify(obj)});
async function updateState(){
  const [health,template,products,stats,sales,chatHistory,reconcile]=await Promise.all([
    api('/api/health'),api('/api/template'),api('/api/products'),api('/api/dashboard'),api('/api/sales'),api('/api/design/messages'),api('/api/reconcile/latest')]);
  Object.assign(state,{health,template,products,dashboard:stats,sales,reconcile});
  state.chat=chatHistory.map(m=>({role:m.role,text:m.text}));
  if(!state.selectedProduct && products.length)state.selectedProduct=products[0].id;
  if(state.selectedProduct && !products.find(p=>p.id===state.selectedProduct))state.selectedProduct=products[0]?.id||0;
  if(!state.styleForm)state.styleForm={...template.settings};
  $('#gpt-status').textContent=health.gpt_configured?'● GPT 연결됨':'○ GPT 미연결 · 로컬 모드';
  $('#gpt-status').style.color=health.gpt_configured?'#429874':'#978b91';
}
function toast(message,isError=false){
  const root=$('#toast-root');root.innerHTML=`<div class="toast ${isError?'error':''}">${h(message)}</div>`;
  setTimeout(()=>{root.innerHTML=''},4500);
}
const act=fn=>async e=>{try{await fn(e)}catch(ex){toast(ex.message||'처리 중 오류가 발생했어요',true)}};
function setTab(tab){state.tab=tab;$$('.nav-item').forEach(n=>n.classList.toggle('active',n.dataset.tab===tab));$('#current-page').textContent=names[tab];render()}
function pageHeader(eyebrow,title,description,actions=''){
  return `<div class="page-header"><div><div class="eyebrow">${h(eyebrow)}</div><h1>${h(title)}</h1><p>${h(description)}</p></div><div class="page-actions">${actions}</div></div>`;
}
function noProducts(){return `<div class="panel empty"><div class="em-icon">🎀</div><b>아직 등록한 상품이 없어요</b>상품부터 등록하면 판매 이미지와 판매글을 만들 수 있어요.<div style="margin-top:20px"><button class="btn btn-primary" data-action="new-product">＋ 첫 상품 등록</button></div></div>`}
function productOptions(){return state.products.map(p=>`<option value="${p.id}" ${p.id===state.selectedProduct?'selected':''}>${h(p.name)} · ${won(p.sale_price)}</option>`).join('')}
function productSelect(){return `<div class="field"><label for="main-product">작업할 상품</label><select id="main-product">${productOptions()}</select></div>`}
function kpi(label,value,sub,icon,pink=''){return `<div class="kpi ${pink}"><div><p>${h(label)} <span class="symbol">${icon}</span></p></div><strong class="mono">${value}</strong><div class="foot">${h(sub)}</div></div>`}
function dashboard(){
  const a=state.dashboard||{inventory:{},sales:{},days:[],low_stock:[],recent:[]}, t=a.sales,i=a.inventory;
  const data=a.days||[];const ymax=Math.max(1,...data.map(x=>x.revenue));
  return pageHeader('OVERVIEW','오늘도 귀여운 소품, 똑똑하게 관리해요 ✦','디자인 제작부터 판매 · 재고 · 수익까지 한곳에서 관리합니다.',
    `<button class="btn" data-action="go-reconcile">₩ 마감 검산</button><button class="btn btn-primary" data-action="new-product">＋ 상품 등록</button>`)+
    `<section class="dash-banner"><div><div class="eyebrow">YOUR CREATIVE WORKSPACE</div><h2>사진은 그대로, 디자인은 한 번만. ♡</h2><p>템플릿 잠금 후에는 상품과 가격만 바꿔 같은 톤으로 반복 제작해요.</p><div style="margin-top:18px"><button class="btn btn-tint btn-sm" data-action="go-design">고정 디자인 설정 ↗</button></div></div><div class="banner-sparkles">✳︎</div></section>
    <section class="grid-4" style="margin-bottom:23px">
     ${kpi('등록 상품',`${num(i.products).toLocaleString()}종`,'판매 가능한 상품 수','▦')}
     ${kpi('현재 재고',`${num(i.stock_total).toLocaleString()}개`,'전 상품 합계','◇')}
     ${kpi('누적 매출',won(t.revenue),'완료된 판매 합산','↗')}
     ${kpi('누적 이익',won(t.profit),'원가·포장·수수료·배송 반영','✦','pink')}
    </section>
    <section class="split-main"><div class="panel"><div class="panel-top"><h2>매출 & 수익 추이</h2><span class="mini-badge off">판매가 발생한 최근 14일</span></div>
    ${data.length?`<div class="bar-chart">${data.map(x=>`<div class="bar-slot"><div class="bars"><div class="bar" title="매출 ${won(x.revenue)}" style="height:${Math.max(3,Math.round(x.revenue/ymax*100))}%"></div><div class="bar profit" title="수익 ${won(x.profit)}" style="height:${Math.max(3,Math.round(Math.max(0,x.profit)/ymax*100))}%"></div></div><small>${h(x.day.slice(5))}</small></div>`).join('')}</div><div class="legend"><span><i class="dot" style="background:#f8b2c9"></i>매출</span><span><i class="dot" style="background:#df7899"></i>수익</span></div>`:`<div class="empty"><div class="em-icon">▥</div><b>아직 판매 기록이 없어요</b>판매를 등록하면 여기에 그래프가 나타납니다.</div>`}
    </div><div class="panel"><div class="panel-top"><h2>재고 알림</h2><span class="mini-badge ${i.low_stock?'warn':''}">${num(i.low_stock)}종</span></div>
    ${a.low_stock.length?a.low_stock.map(x=>`<div class="list-line"><strong>${h(x.name)}</strong><span class="low">잔여 ${x.stock}개</span></div>`).join(''):`<div class="empty"><div class="em-icon">♡</div><b>재고 알림이 없어요</b>현재 모두 설정 수량보다 많아요.</div>`}
    </div></section>
    <section class="panel" style="margin-top:20px"><div class="panel-top"><h2>최근 판매 기록</h2><button class="btn btn-sm" data-action="go-sales">전체 보기</button></div>
    ${a.recent.length?`<div class="table-wrap"><table class="table"><thead><tr><th>날짜</th><th>상품</th><th>채널</th><th>수량</th><th>매출</th><th>이익</th><th>상태</th></tr></thead><tbody>${a.recent.map(s=>`<tr><td>${h(s.sold_at.slice(0,10))}</td><td><b>${h(s.product_name)}</b></td><td>${h(s.channel)}</td><td>${s.qty}개</td><td>${won(s.revenue)}</td><td class="${s.profit>=0?'positive':'negative'}">${won(s.profit)}</td><td>${s.status==='complete'?'완료':'취소'}</td></tr>`).join('')}</tbody></table></div>`:`<div class="empty">판매 내역을 입력하면 자동으로 집계돼요.</div>`}</section>`;
}
function previewStyle(settings){
 const a=palettes[settings.preset]||palettes.pink;
 return `<div class="template-preview" style="--c-bg:${a[1]};--c-check:#fff8fc;--c-hot:${a[2]};--c-border:${a[3]};${settings.background_path?`background-image:url(/media/${encodeURI(settings.background_path)});background-size:cover;`:``}">
 <div class="template-inner"><div class="preview-title">${h(settings.title||'귀여운 소품 모음')}</div><div class="preview-caption">${h(settings.subtitle||'번호로 골라 주세요')}</div><div class="preview-cards">${[1,2,3].map((x,i)=>`<div class="preview-card" data-no="${x}"><div class="preview-shape">${['♧','♡','✿'][i]}</div></div>`).join('')}</div><div class="preview-price">1개 3,000원</div></div></div><p class="muted small" style="margin:12px auto;text-align:center">이 화면은 배색·구성 미리보기용입니다. 실제 판매 포스터는 등록한 상품 사진을 사용합니다.</p>`;
}
function designPage(){const templ=state.template, cfg=state.styleForm||templ.settings,locked=templ.locked;
 return pageHeader('BRAND DESIGN','내 상점의 디자인을 확정해요','처음 한 번 GPT와 의논하고, 마음에 드는 배경과 레이아웃을 저장 · 잠금합니다.',
 `<span class="mini-badge ${locked?'pink':'warn'}">${locked?'🔒 템플릿 잠금':'잠금 전 · 편집 중'}</span>`)+
 `<div class="split-50"><div class="stack gap24">
 <div class="panel"><div class="panel-top"><h2>01 · 브랜드 디자인 설정</h2><span class="mini-badge off">버전 ${templ.version}</span></div>
 <div class="stack"><div class="field"><label>색상 · 분위기</label><div class="palette-row">${Object.entries(palettes).map(([id,p])=>`<button class="color-chip ${cfg.preset===id?'selected':''}" data-action="choose-palette" data-palette="${id}" ${locked?'disabled':''}><i class="swatch" style="background:${p[2]}"></i>${p[0]}</button>`).join('')}</div></div>
 <div class="field"><label>디자인 이름</label><input id="style-name" value="${h(cfg.name)}" ${locked?'disabled':''}></div>
 <div class="field"><label>상단 기본 제목</label><input id="style-title" value="${h(cfg.title)}" ${locked?'disabled':''}><span class="help">판매 포스터에서는 상품명이 자동으로 제목에 적용돼요.</span></div>
 <div class="field"><label>기본 안내 문구</label><input id="style-subtitle" value="${h(cfg.subtitle)}" ${locked?'disabled':''}></div>
 <div class="field"><label>사진 배치 (행별 개수)</label><input id="style-layout" value="${h(cfg.layout)}" ${locked?'disabled':''} placeholder="auto 또는 4,5"><span class="help">예: 9개를 두 줄에 배치하려면 4,5. 사진 개수가 다르면 자동 배치(auto) 선택.</span></div>
 <label class="toggle-line"><input id="style-decor" type="checkbox" ${cfg.decorations?'checked':''} ${locked?'disabled':''}> 하트 · 리본 포인트 넣기</label>
 <div class="field"><label>나만의 장식 배경 (선택)</label>
 ${templ.background_url?`<img src="${h(templ.background_url)}" alt="선택한 맞춤 배경" style="width:100%;max-height:135px;object-fit:cover;border:1px solid #f0e4ea;border-radius:10px">`:''}
 <input id="custom-background" type="file" accept="image/png,image/jpeg,image/webp" ${locked?'disabled':''}>
 <div class="inline-row"><button class="btn btn-sm btn-tint" data-action="upload-background" ${locked?'disabled':''}>배경 이미지 사용</button>
 ${templ.background_url?`<button class="btn btn-sm" data-action="reset-background" ${locked?'disabled':''}>기본 체크 배경으로</button>`:''}</div>
 <span class="help">GPT와 확정한 <b>상품/글씨가 없는 장식용 배경</b>을 업로드할 수 있어요. 등록된 상품은 그 위에 별도로 합성합니다.</span>
 </div>
 <div class="field"><label>GPT에게 장식 배경 한 번만 생성 요청 (선택 · API 별도 과금)</label>
 <textarea id="bg-prompt" placeholder="예: 연핑크 체크무늬에 리본과 작은 하트가 있는 사랑스러운 배경. 중앙 공간은 깨끗하게."></textarea>
 <button class="btn btn-tint" data-action="generate-background" ${locked||!state.health.gpt_configured?'disabled':''}>✦ GPT로 장식 배경 만들기</button>
 <span class="help">이 버튼은 <b>배경 그림만</b> 생성해 저장합니다. 상품 사진은 GPT에 전달하지 않습니다. 생성 결과를 확인한 뒤 디자인을 잠가 주세요.</span>
 </div>
 </div><div class="form-actions">${locked?`<button class="btn btn-tint" data-action="unlock-template">🔓 명시적으로 잠금 해제</button>`:`<button class="btn" data-action="save-template">변경 저장</button><button class="btn btn-primary" data-action="lock-template">🔒 이 디자인으로 확정</button>`}</div>
 </div>
 <div class="panel"><div class="panel-top"><h2>02 · GPT와 디자인 상담</h2><span class="mini-badge ${state.health.gpt_configured?'pink':'off'}">${state.health.gpt_configured?'API 연결됨':'API 키 필요'}</span></div>
 <div class="gpt-chat"><div class="chat-log" id="chat-log"><div class="bubble assistant">안녕하세요! 어떤 분위기의 소품샵을 만들고 싶으세요? 좋아하는 색과 디자인을 알려주세요. 💗\n\n디자인 선택은 내가 도와주지만, 상품의 실제 사진은 절대로 다시 그리지 않아요.</div>${state.chat.map(m=>`<div class="bubble ${m.role==='user'?'user':'assistant'}">${h(m.text)}</div>`).join('')}</div>
 <form class="chat-form" id="chat-form"><input id="chat-input" placeholder="예: 핑크 체크 배경에 리본을 넣고 싶어" ${state.health.gpt_configured?'':'disabled'}><button class="btn btn-primary btn-sm" ${state.health.gpt_configured?'':'disabled'}>상담하기 ↗</button></form></div>
 ${!state.health.gpt_configured?`<p class="notice blue" style="margin-top:14px">GPT 상담은 API 키 연결 후 이용 가능해요. <b>디자인 설정·저장·포스터·재고 기능은 지금도 작동합니다.</b> 키 설정 방법은 README 참고.</p>`:''}
 ${state.suggestion?`<div class="notice pink" style="margin-top:13px"><b>GPT 추천 설정</b><p>${h(JSON.stringify(state.suggestion))}</p><button class="btn btn-sm btn-tint" data-action="apply-suggestion" ${locked?'disabled':''}>이 추천을 디자인 설정에 반영</button></div>`:''}
 </div></div>
 <div class="panel"><div class="panel-top"><h2>실시간 디자인 미리보기</h2><span class="mini-badge pink">템플릿 기준</span></div>${previewStyle(cfg)}<div class="notice" style="margin-top:16px"><strong>디자인 잠금 원칙</strong><br>잠금 이후 배경·번호 위치·폰트 스타일을 임의 수정하지 않습니다. 상품 이미지는 누끼만 사용하고, 결과는 직접 검수 후 판매에 활용하세요.</div></div></div>`;
}
function productCard(p){return `<article class="product-card"><div class="flex-between"><span class="tag">${h(p.category||'소품')}</span>${p.stock<=p.low_stock_threshold?'<span class="mini-badge warn">재고 확인</span>':'<span class="mini-badge">판매 가능</span>'}</div>
 <div><div class="name">${h(p.name)}</div><div class="details" style="margin-top:5px"><span>SKU ${h(p.sku||'미입력')}</span><span>등록 사진 ${p.photos_count}장</span></div></div>
 <div class="flex-between"><div class="price mono">${won(p.sale_price)}</div><div class="muted">재고 <b style="color:#635661">${p.stock}</b>개</div></div>
 <div class="details"><span>개당 예상 이익</span><b style="color:${p.estimated_profit>=0?'#47977a':'#c65b64'}">${won(p.estimated_profit)} · ${p.estimated_margin_pct}%</b></div>
 <div class="buttons"><button class="btn" data-action="edit-product" data-id="${p.id}">상품 수정</button><button class="btn btn-tint" data-action="open-product" data-id="${p.id}">사진 · 재고 ↗</button></div>
 </article>`}
function productsPage(){
 const page=pageHeader('INVENTORY','판매 상품과 재고 관리','원가 · 포장비 · 사입 배송비를 입력하면 예상 이익을 자동으로 계산해요.',
 `<button class="btn btn-primary" data-action="new-product">＋ 새 상품 등록</button>`);
 if(!state.products.length)return page+noProducts();
 return page+`<div class="product-cards">${state.products.map(productCard).join('')}</div><div class="notice blue" style="margin-top:24px">상품 정보의 재고는 <b>재고 조정</b>에서 변경하세요. 판매 등록 또는 취소 시에도 자동 증감하며, 모든 재고 변동은 기록으로 남아요.</div>`;
}
function photoCard(p,selected=false,mode='poster'){
 return `<div class="photo-card ${selected?'selected':''}"><img src="${h(p.cutout_url||p.original_url)}" alt="${h(p.role==='comparison'?'크기 비교':'상품')} 사진" loading="lazy">
 ${mode==='poster'&&p.role==='item'?`<input type="checkbox" class="photo-check" data-photo-id="${p.id}" ${selected?'checked':''} aria-label="사진 ${p.id} 선택">`:''}
 <span class="photo-role ${p.role==='comparison'?'is-compare':''}">${p.role==='comparison'?'비교용':'상품용'}</span>
 <button class="photo-remove" data-action="delete-photo" data-id="${p.id}" title="사진 목록에서 제거">×</button>
 <div class="photo-meta"><span>${p.review_required?'검수 필요':'원본 투명 이미지'}</span><button class="btn btn-sm" data-action="crop-photo" data-id="${p.id}" title="원본에서 일부 자르기">자르기</button><button class="btn btn-sm" data-action="manual-mask" data-id="${p.id}" title="복구/제거 브러시로 누끼 수정">누끼 수정</button></div></div>`;
}
function posterPage(){
 const header=pageHeader('LISTING CONTENT','상품 이미지를 자동 제작해요','번호 · 가격 · 원본 누끼를 고정 템플릿에 합성하고 크기 비교까지 넣어요.',
 `<span class="mini-badge ${state.template.locked?'pink':'warn'}">${state.template.locked?'🔒 디자인 잠금됨':'미확정 디자인'}</span>`);
 if(!state.products.length)return header+noProducts();
 const photos=state.photos||[], items=photos.filter(p=>p.role==='item'), comps=photos.filter(p=>p.role==='comparison');
 const sel=state.photoOrder.filter(id=>items.some(p=>p.id===id));
 return header+`<div class="split-main"><section class="stack gap24">
 <div class="panel">${productSelect()}<div class="divider"></div>
 <div class="panel-top"><h2>01 · 상품 사진 업로드</h2><span class="mini-badge off">원본 별도 보존</span></div>
 <form id="upload-form" class="stack gap12"><div class="uploadbox"><div style="font-size:28px">▣</div><b>상품 사진 또는 크기 비교 사진을 선택하세요</b><br><input id="upload-files" type="file" accept="image/png,image/jpeg,image/webp" multiple required><p class="muted small" style="margin:4px">JPG · PNG · WEBP, 장당 최대 15MB</p></div>
 <div class="form-grid"><div class="field"><label>사진 역할</label><select id="upload-role"><option value="item">상품 디자인</option><option value="comparison">크기 비교</option></select></div><div class="field"><label>처리 방식</label><select id="upload-method"><option value="auto">자동 누끼 (검수 필요)</option><option value="none">원본 그대로</option><option value="grabcut">GrabCut 로컬 누끼</option><option value="rembg">rembg (설치 시)</option></select></div></div>
 <button class="btn btn-primary" type="submit" id="upload-button">＋ 사진 등록하기</button></form>
 <p class="muted small">여러 디자인이 한 사진에 있으면 업로드한 뒤 <b>자르기</b>로 각 상품을 구분할 수 있어요. GrabCut은 완벽하지 않으니 검수해 주세요.</p>
 </div><div class="panel"><div class="panel-top"><h2>02 · 상품 디자인 선택</h2><span class="mini-badge pink">${sel.length}장 선택</span></div>
 ${items.length?`<div class="select-photos">${items.map(p=>photoCard(p,sel.includes(p.id))).join('')}</div><p class="small muted" style="margin-top:14px">상품 사진을 체크하면 포스터에 순서대로 들어갑니다. 누끼 경계가 부정확하면 자르기 또는 원본 상태로 재등록하세요.</p>`:`<div class="empty">상품 사진을 먼저 올려주세요.</div>`}
 <div style="margin-top:18px"><div class="field"><label>번호 순서</label><div class="order-pills">${sel.map((id,i)=>`<div class="order-pill">${i+1}. 사진 ${id}<button data-action="move-photo" data-id="${id}" data-way="up">↑</button><button data-action="move-photo" data-id="${id}" data-way="down">↓</button></div>`).join('')||'<span class="muted">선택된 사진 없음</span>'}</div></div></div>
 </div></section><section class="stack gap24">
 <div class="panel"><div class="panel-top"><h2>03 · 포스터 생성</h2><span class="mini-badge ${state.template.locked?'pink':'warn'}">${state.template.locked?'확정 템플릿':'시안 워터마크'}</span></div>
 <div class="stack gap12"><div class="field"><label>크기 비교 사진</label><select id="compare-photo"><option value="0">없음 · 안내만 표기</option>${comps.map(p=>`<option value="${p.id}" ${p.id===state.comparisonId?'selected':''}>비교 사진 #${p.id} · ${h(p.method)}</option>`).join('')}</select><span class="help">이클립스 통 등 기준 물체가 실제 사진에 함께 나온 이미지를 올려주세요. 임의 cm 수치는 생성하지 않습니다.</span></div>
 <div class="field"><label>사진 배치 재지정 (선택)</label><input id="poster-layout" placeholder="auto 또는 4,5" value="${h(state.posterLayout||'')}"><span class="help">기본값은 저장된 템플릿 설정을 따릅니다.</span></div>
 <button class="btn btn-primary" data-action="create-poster" ${!sel.length?'disabled':''}>✦ 이미지 자동 제작</button></div>
 <div class="notice pink" style="margin-top:17px"><b>중요: 원본 보존</b><br>캐릭터를 다시 그리지 않습니다. 사진 원본과 SHA-256 지문을 남기고 알파 마스크만 합성합니다. 누끼가 상품을 잘라냈는지는 반드시 확인해 주세요.</div></div>
 ${state.poster?`<div class="panel"><div class="panel-top"><h2>생성 완료 · 직접 검수</h2><span class="mini-badge ${state.poster.review_required?'warn':'pink'}">${state.poster.review_required?'누끼 검수 필요':'사진 원본 보존'}</span></div><img class="media-preview" src="${h(state.poster.url)}?v=${state.poster.id}" alt="생성한 상품 홍보 이미지"><div class="form-actions"><a class="btn" href="${h(state.poster.url)}" target="_blank" rel="noopener">큰 이미지 보기</a><a class="btn btn-primary" href="${h(state.poster.url)}" download="orbit-poster.png">이미지 저장</a></div><p class="small muted">${h(state.poster.message)}</p></div>`:''}
 </section></div>`;
}
function draftsPage(){const head=pageHeader('AI COPYWRITER','판매글 한 번에 작성해요','판매가·재고·주의사항을 반영하여 플랫폼용 문구를 제작하고 수정해요.');
 if(!state.products.length)return head+noProducts();
 return head+`<div class="split-50"><div class="panel"><div class="stack gap24">${productSelect()}
 <div class="field"><label>판매 플랫폼</label><select id="draft-channel"><option>당근</option><option>번개장터</option><option>기타</option></select></div>
 <div class="field"><label>추가 요청</label><textarea id="draft-extra" placeholder="예: 공장 제작 특성상 스크래치가 있습니다. 예민하신 분은 피해주세요."></textarea><span class="help">상품 설정의 '주의사항'도 판매글에 자동 반영됩니다.</span></div>
 <button class="btn btn-primary" data-action="create-draft">✦ 판매글 만들기</button>
 <div class="notice blue">GPT 키가 없더라도 <b>상품 정보를 그대로 반영하는 로컬 판매글</b>을 만들 수 있어요. GPT가 작성한 문구는 반드시 사실 확인해 주세요.</div></div></div>
 <div class="panel"><div class="panel-top"><h2>작성 결과</h2><span class="mini-badge ${state.draft?'pink':'off'}">${state.draft?h(state.draft.mode):'작성 전'}</span></div>
 ${state.draft?`<div class="stack"><div class="field"><label>판매 제목</label><input id="draft-title" class="copy-title" value="${h(state.draft.title)}"></div><div class="field"><label>상품 설명</label><textarea class="copy-editor" id="draft-body">${h(state.draft.body)}</textarea></div><div class="form-actions"><button class="btn" data-action="save-draft">수정 문구 저장</button><button class="btn btn-primary" data-action="copy-draft">전체 복사</button></div></div>`:`<div class="empty"><div class="em-icon">✎</div><b>판매글 생성 전</b>왼쪽에서 상품과 채널을 선택해 주세요.</div>`}</div></div>`;
}
function salesPage(){const head=pageHeader('ORDERS & FINANCE','판매할 때마다 재고와 이익을 기록해요','배송비 · 할인 · 수수료를 반영한 실판매이익을 자동 저장합니다.',
 `<a class="btn" href="/api/export/sales.csv" target="_blank">CSV 내보내기</a><a class="btn btn-tint" href="/api/export/backup.zip" target="_blank">전체 백업 ZIP</a>`);
 if(!state.products.length)return head+noProducts();
 const p=state.products.find(x=>x.id===state.selectedProduct)||state.products[0];
 return head+`<div class="split-main"><div class="panel"><div class="panel-top"><h2>01 · 판매 등록</h2><span class="mini-badge pink">자동 재고 차감</span></div><form id="sale-form" class="stack gap12">
 ${productSelect()}<p class="small muted" style="margin:0">현재 재고: <b>${p.stock}개</b> · 기본 판매가: ${won(p.sale_price)}</p>
 <div class="form-grid"><div class="field"><label>수량</label><input type="number" min="1" step="1" id="sale-qty" value="1" required></div><div class="field"><label>채널</label><select id="sale-channel"><option>당근</option><option>번개장터</option><option>기타</option></select></div>
 <div class="field"><label>실판매 단가 (원)</label><input type="number" id="sale-unit" min="0" value="${p.sale_price}" required></div><div class="field"><label>상품 할인 총액 (원)</label><input type="number" id="sale-discount" min="0" value="0" required></div>
 <div class="field"><label>내가 실제 낸 배송비 (원)</label><input type="number" id="sale-shipactual" min="0" value="0" required></div><div class="field"><label>고객에게 받은 배송비 (원)</label><input type="number" id="sale-shipcharged" min="0" value="0" required></div></div>
 <div class="notice pink" id="sale-profit-preview">예상 이익 계산 중…</div>
 <button type="submit" class="btn btn-primary">판매 등록 · 재고 차감</button>
 </form></div><div class="panel"><div class="panel-top"><h2>원가 계산 규칙</h2><span class="mini-badge off">원 단위</span></div>
 <div class="stack gap12"><p class="muted" style="line-height:1.85">매출 = 판매 단가 × 수량 − 할인액 + 고객이 부담한 배송비</p><p class="muted" style="line-height:1.85">비용 = (매입원가 + 개당 사입 배송비 + 포장비) × 수량 + 실제 발송 배송비 + 판매 수수료</p><p class="muted" style="line-height:1.85">수수료는 <b>(판매 금액 − 할인액)</b>에 판매 수수료율을 적용하고 원 단위로 반올림해요.</p><div class="notice blue">할인은 매출에서 차감되며, 수수료/포장비는 상품별로 설정해요. 판매 완료 당시 비용은 스냅샷으로 남아 원가를 수정해도 과거 이익이 바뀌지 않습니다.</div></div>
 </div></div>
 <div class="panel" style="margin-top:22px"><div class="panel-top"><h2>02 · 판매 기록</h2><span class="mini-badge off">${state.sales.length}건 표시</span></div>
 ${state.sales.length?`<div class="table-wrap"><table class="table"><thead><tr><th>판매일</th><th>상품</th><th>채널</th><th>수량</th><th>매출</th><th>수익/마진</th><th>상태</th><th></th></tr></thead><tbody>${state.sales.map(s=>`<tr><td>${h(s.sold_at.slice(0,10))}</td><td><b>${h(s.product_name)}</b></td><td>${h(s.channel)}</td><td>${s.qty}</td><td>${won(s.revenue)}</td><td class="${s.profit>=0?'positive':'negative'}">${won(s.profit)} <span class="muted">(${s.margin_pct}%)</span></td><td>${s.status==='complete'?'<span class="mini-badge">완료</span>':'<span class="mini-badge off">취소</span>'}</td><td>${s.status==='complete'?`<button class="btn btn-danger btn-sm" data-action="cancel-sale" data-id="${s.id}">취소·복구</button>`:''}</td></tr>`).join('')}</tbody></table></div>`:`<div class="empty">아직 판매 기록이 없어요.</div>`}
 </div>`;
}
/* ── 일일 마감 · 취소 환급 검산 ─────────────────────────── */
const RC_SOURCE={sample:'샘플 시나리오',manual:'직접 입력',import:'파일 가져오기'};
const todayStr=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
const when=iso=>{if(!iso)return'';const d=new Date(iso);if(Number.isNaN(d.getTime()))return'';return d.toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})};
function rcPill(status,provided=true){
  if(!provided)return '<span class="rc-pill off">미입력</span>';
  if(status==='red')return '<span class="rc-pill red">● 빨간불</span>';
  if(status==='warn')return '<span class="rc-pill warn">● 경고</span>';
  return '<span class="rc-pill ok">● 정상</span>';
}
function rcGap(value,label='입금 차액'){
  if(!value)return `<span class="rc-gap ok">${label} 없음</span>`;
  return `<span class="rc-gap ${value<0?'neg':'pos'}">${label} ${value<0?'−':'+'}${won(Math.abs(value))}</span>`;
}
function rcKpis(s,r){
  if((s.mode||'legacy')==='breakdown'){
    return `<section class="rc-kpis four">
    <div class="rc-kpi"><p>총매출 <span>홀·포장·네이버 + 배달 4사</span></p><strong>${won(s.total_sales)}</strong><small>홀·포장·네이버 ${won(s.hall_sales)} + 배달 ${won(s.delivery_total)}</small></div>
    <div class="rc-kpi"><p>당일 발주·운영 지출 <span>공책 지출</span></p><strong class="minus">−${won(s.expense_total)}</strong><small>${(r.expenses||[]).length}개 항목</small></div>
    <div class="rc-kpi pink"><p>매출 − 지출 잔액</p><strong>${won(s.net_balance)}</strong><small>자가배달 ${s.self_delivery_count}건 · 총매출에서 지출 차감</small></div>
    <div class="rc-kpi ${s.red_count?'danger':'safe'}"><p>취소·마감 빨간불</p><strong>${s.red_count?`${s.red_count}건 · ${won(s.red_amount)}`:'없음'}</strong><small>${s.red_count?'바로 확인이 필요해요':'오늘은 깔끔해요'} · 경고 ${s.warn_count}건${s.warn_amount?` ${won(s.warn_amount)}`:''}</small></div>
  </section>`;
  }
  return `<section class="rc-kpis">
    <div class="rc-kpi"><p>오늘 총 매출 <span>4사 + 현장</span></p><strong>${won(s.total_sales)}</strong><small>배달 4사 ${won(s.delivery_total)} · 현장 ${won(s.hall_sales)} · OKPOS ${won(s.pos_total)}</small></div>
    <div class="rc-kpi"><p>예상 입금 합계</p><strong>${won(s.expected_deposit_total)}</strong><small>실제 입금 ${won(s.actual_deposit_total)}${s.deposit_gap<0?` · <b class="neg">${won(-s.deposit_gap)} 부족</b>`:''}</small></div>
    <div class="rc-kpi ${s.red_count?'danger':'safe'}"><p>빨간불 오차</p><strong>${s.red_count}건 · ${won(s.red_amount)}</strong><small>${s.red_count?'바로 확인이 필요해요':'오늘은 깔끔해요'} · 경고 ${s.warn_count}건${s.warn_amount?` ${won(s.warn_amount)}`:''}</small></div>
  </section>`;
}
function rcClosePanel(r){
  const s=r.summary, rows=(r.channels||[]).filter(c=>!c.is_pos&&c.channel!=='OKPOS');
  const detail=c=>{
    const bits=[`${c.order_count}건`];
    if(c.han_greut_amount||c.han_greut_count)bits.push(`한그릇 ${won(c.han_greut_amount)}/${c.han_greut_count}건`);
    if(c.cancel_amount||c.cancel_count)bits.push(`취소 ${won(c.cancel_amount)}/${c.cancel_count}건`);
    return `<div><dt>${h(c.channel)}</dt><dd>${won(c.gross_sales)} <small>${bits.join(' · ')}</small></dd></div>`;
  };
  const bookLine=()=>{
    if(!s.book_total)return `<li class="skip">공책 총매출 미입력 · 계산 합계 <b>${won(s.total_sales)}</b></li>`;
    if(s.book_status==='ok')return `<li class="ok">공책에 적은 <b>${won(s.book_total)}</b> = 계산 합계 <b>✓ 일치</b></li>`;
    return `<li class="red">공책 <b>${won(s.book_total)}</b> vs 계산 <b>${won(s.total_sales)}</b> · <b>${won(Math.abs(s.book_gap))} 차이</b></li>`;
  };
  const posLine=()=>{
    if(s.pos_status==='skip')return `<li class="skip">OKPOS 영수증 실매출 미입력</li>`;
    return `<li class="${s.pos_status==='ok'?'ok':s.pos_status}">OKPOS <b>${won(s.pos_total)}</b> · ${h(s.pos_message)}</li>`;
  };
  const cancelLine=()=>s.red_count
    ? `<li class="red">취소·마감 빨간불 <b>${s.red_count}건 ${won(s.red_amount)}</b> · 아래 내역을 확인하세요</li>`
    : `<li class="ok">취소 환급 검산 <b>${(r.cancels||[]).length}건 · 빨간불 없음</b></li>`;
  return `<section class="panel rc-close">
    <div class="rc-close-head"><div><div class="eyebrow">DAILY CLOSE</div><h2>${h(r.session.business_date)} 최종 마감</h2><p>${h(r.session.store_name)} · ${h(RC_SOURCE[r.session.source]||r.session.source)}</p></div><span class="rc-stamp ${s.red_count?'warn':''}">${s.red_count?'확인 필요':'마감 완료'}</span></div>
    <div class="rc-close-body">
      <div class="rc-close-col">
        <div class="rc-close-block"><h3>홀 · 포장 · 네이버</h3><dl>
          <div><dt>OKPOS 신용카드</dt><dd>${won(s.card_sales)}</dd></div>
          <div><dt>현금 · 계좌이체</dt><dd>${won(s.cash_sales)}</dd></div>
          <div><dt>네이버포장</dt><dd>${won(s.naver_amount)} <small>${s.naver_count}건</small></dd></div>
          <div class="sum"><dt>소계</dt><dd>${won(s.hall_sales)}</dd></div></dl></div>
        <div class="rc-close-block"><h3>배달앱 4사</h3><dl>${rows.map(detail).join('')}<div class="sum"><dt>소계</dt><dd>${won(s.delivery_total)}</dd></div></dl></div>
        <div class="rc-close-block"><h3>당일 발주 · 운영 지출</h3>
          ${(r.expenses||[]).length?`<dl>${r.expenses.map(e=>`<div><dt>${h(e.name)}</dt><dd class="minus">−${won(e.amount)}</dd></div>`).join('')}<div class="sum"><dt>합계</dt><dd class="minus">−${won(s.expense_total)}</dd></div></dl>`:'<p class="muted small">기록된 지출이 없어요.</p>'}
        </div>
      </div>
      <div class="rc-close-col totals">
        <div class="rc-receipt">
          <div class="rc-receipt-top">마감 합계</div>
          <div class="rc-receipt-line"><span>홀·포장·네이버</span><b>${won(s.hall_sales)}</b></div>
          <div class="rc-receipt-line"><span>배달앱 4사</span><b>${won(s.delivery_total)}</b></div>
          <div class="rc-receipt-line total"><span>총매출</span><b>${won(s.total_sales)}</b></div>
          <div class="rc-receipt-line minus"><span>당일 지출</span><b>−${won(s.expense_total)}</b></div>
          <div class="rc-receipt-line grand"><span>매출 − 지출</span><b>${won(s.net_balance)}</b></div>
          <div class="rc-receipt-line meta"><span>자가배달</span><b>${s.self_delivery_count}건</b></div>
        </div>
        <ul class="rc-checks">${bookLine()}${posLine()}${cancelLine()}</ul>
        <p class="rc-formula">총매출 = 홀·포장·네이버 소계 + 배달앱 소계 · 잔액 = 총매출 − 당일 지출</p>
      </div>
    </div>
  </section>`;
}
function rcChannelCard(c){
  const s=state.reconcile.summary, breakdown=(s.mode||'legacy')==='breakdown';
  if(c.channel==='OKPOS'){
    if(breakdown){
      const diff=s.pos_gap||0;
      return `<article class="rc-card ${s.pos_status==='skip'?'off':s.pos_status}">
        <div class="rc-card-top"><b>OKPOS 포스</b>${s.pos_status==='skip'?'<span class="rc-pill off">미입력</span>':rcPill(s.pos_status)}
        </div>
        <div class="rc-amount">${won(c.gross_sales)}</div><div class="rc-caption">영수증 실매출</div>
        <dl class="rc-lines">
          <div><dt>신용카드</dt><dd>${won(s.card_sales)}</dd></div>
          <div><dt>현금·이체 (POS 밖)</dt><dd>${won(s.cash_sales)}</dd></div>
          <div><dt>네이버포장</dt><dd>${won(s.naver_amount)} · ${s.naver_count}건</dd></div>
        </dl>
        <span class="rc-gap ${s.pos_status==='ok'?'ok':s.pos_status==='warn'?'warn':'neg'}">${s.pos_status==='skip'?'POS 미입력':`POS−카드 ${diff>0?'+':diff<0?'−':''}${won(Math.abs(diff))}`}</span>
        <p class="rc-help">${h(s.pos_message||'')}</p>
      </article>`;
    }
    return `<article class="rc-card ${c.provided?c.status:'off'}">
      <div class="rc-card-top"><b>OKPOS 포스</b>${rcPill(c.status,c.provided)}</div>
      <div class="rc-amount">${won(c.gross_sales)}</div><div class="rc-caption">포스 마감 매출</div>
      <dl class="rc-lines"><div><dt>현장 판매</dt><dd>${won(s.hall_sales)}</dd></div>
      <div><dt>POS 배달 주문</dt><dd>${won(s.pos_expected_delivery)}</dd></div>
      <div><dt>배달앱 합계</dt><dd>${won(s.delivery_total)}</dd></div></dl>
      ${s.pos_total?`<span class="rc-gap ${s.pos_status==='red'?'neg':s.pos_status==='warn'?'warn':s.pos_gap?'pos':'ok'}">POS-배달앱 차액 ${s.pos_gap>0?'+':s.pos_gap<0?'−':''}${won(Math.abs(s.pos_gap))}</span>`:'<span class="rc-gap ok">OKPOS 미입력</span>'}
    </article>`;
  }
  if(breakdown){
    const pill=!c.provided?'<span class="rc-pill off">미입력</span>'
      :(!c.gross_sales&&!c.order_count?'<span class="rc-pill off">0건</span>'
      :c.settlement_known?rcPill(c.status):'<span class="rc-pill off">집계</span>');
    return `<article class="rc-card ${!c.provided?'off':c.settlement_known?c.status:''}">
      <div class="rc-card-top"><b>${h(c.channel_label)}</b>${pill}</div>
      <div class="rc-amount">${won(c.gross_sales)}</div><div class="rc-caption">총 결제금액 · ${c.order_count}건</div>
      <dl class="rc-lines">
        <div><dt>한그릇</dt><dd>${won(c.han_greut_amount)} · ${c.han_greut_count}건</dd></div>
        <div><dt>취소</dt><dd>${won(c.cancel_amount)} · ${c.cancel_count}건</dd></div>
        ${c.settlement_known?`<div><dt>정산 예상</dt><dd>${won(c.expected_payout)}</dd></div><div><dt>취소환급</dt><dd>${won(c.cancel_refund)}</dd></div>`:''}
      </dl>
      ${c.settlement_known?rcGap(c.gap):'<span class="rc-gap ok">정산서 미입력 · 주문금액만 집계</span>'}
      <p class="rc-help">${h(c.note||c.help||'')}</p>
    </article>`;
  }
  return `<article class="rc-card ${c.provided?c.status:'off'}">
    <div class="rc-card-top"><b>${h(c.channel_label)}</b>${rcPill(c.status,c.provided)}</div>
    <div class="rc-amount">${won(c.expected_payout)}</div><div class="rc-caption">정산 예상 입금</div>
    <dl class="rc-lines">
      <div><dt>주문금액</dt><dd>${won(c.gross_sales)}</dd></div>
      <div><dt>중개수수료</dt><dd>${c.commission?`−${won(c.commission)}`:'0원'}</dd></div>
      <div><dt>배달비</dt><dd>${c.delivery_fee?`−${won(c.delivery_fee)}`:'0원'}</dd></div>
      <div><dt>취소 환급</dt><dd>${c.cancel_refund?`+${won(c.cancel_refund)}`:'0원'}</dd></div>
    </dl>
    ${rcGap(c.gap)}
    <p class="rc-help">${h(c.help||'')}</p>
  </article>`;
}
function rcCancelItem(i){
  const diff=i.difference>0?`미환급 ${won(i.difference)}`:i.difference<0?`과다 환급 ${won(-i.difference)}`:'오차 없음';
  return `<div class="rc-cancel ${i.status}">
    <div class="rc-cancel-top"><div><b>${h(i.channel_label)}</b> <span class="rc-order">${h(i.order_no||'주문번호 없음')}</span></div>${rcPill(i.status)}</div>
    <div class="rc-cancel-meta">${h(i.cancel_type_label)} · 주문 ${won(i.order_amount)}${i.delivery_tip?` (배달팁 ${won(i.delivery_tip)})`:''} · 수수료율 ${i.commission_rate}%</div>
    <div class="rc-cancel-money"><span>예상 환급 <b>${won(i.expected_refund)}</b></span><span>실제 반영 <b>${won(i.actual_refund)}</b></span><span class="${i.difference>0?'neg':i.difference<0?'pos':''}">${diff}</span></div>
    <p class="rc-reason">${h(i.reason)}</p>
  </div>`;
}
const RC_ROWS={
  '배민':{code:'baemin',hint:[634400,40,51600,4]},
  '쿠팡이츠':{code:'coupang',hint:[0,0,0,0]},
  '요기요':{code:'yogiyo',hint:[0,0,0,0]},
  '땡겨요':{code:'ddangyo',hint:[39500,2,0,0]},
};
function rcFormState(){
  if(!state.reconcileForm)state.reconcileForm={date:todayStr(),rows:{},expenses:[{name:'',amount:''}],cancels:''};
  return state.reconcileForm;
}
function rcForm(){
  const f=rcFormState();
  const expenses=f.expenses.length?f.expenses:[{name:'',amount:''}];
  return `<section class="panel rc-form">
   <div class="panel-top"><h2>공책 그대로 직접 입력</h2><span class="mini-badge off">영수증·공책 숫자 그대로</span></div>
   <p class="rc-form-help">OKPOS 영수증 · 배달앱 매출요약 · 공책 지출을 옮겨 적으면 <b>총매출 · 당일 지출 · 잔액</b>과 취소 환급 빨간불을 한 번에 계산해요. 엑셀은 CSV로 저장해 올려도 됩니다.</p>
   <div class="rc-form-section"><div class="rc-form-label">01 · 영업일과 POS 영수증</div>
    <div class="form-grid three">
     <div class="field"><label>영업일</label><input type="date" id="rc-date" value="${h(f.date||todayStr())}"></div>
     <div class="field"><label>OKPOS 영수증 실매출</label><input type="number" min="0" id="rc-pos" value="${h(f.pos_total??'')}" placeholder="154000"><span class="help">마감정산서의 실매출. 비우면 POS 대조는 건너뜁니다.</span></div>
     <div class="field"><label>공책에 적은 총매출</label><input type="number" min="0" id="rc-book" value="${h(f.book_total??'')}" placeholder="922900"><span class="help">계산 합계와 다르면 빨간불로 알려드려요.</span></div>
    </div>
   </div>
   <div class="rc-form-section"><div class="rc-form-label">02 · 홀 · 포장 · 네이버</div>
    <div class="form-grid">
     <div class="field"><label>OKPOS 신용카드 매출</label><input type="number" min="0" id="rc-card" value="${h(f.card_sales??'')}" placeholder="154000"></div>
     <div class="field"><label>현금 · 계좌이체 매출</label><input type="number" min="0" id="rc-cash" value="${h(f.cash_sales??'')}" placeholder="80000"><span class="help">포스 영수증에 현금이 안 찍혔다면 포스 밖에서 받은 금액이에요.</span></div>
     <div class="field"><label>네이버포장 금액</label><input type="number" min="0" id="rc-naver" value="${h(f.naver_amount??'')}" placeholder="15000"></div>
     <div class="field"><label>네이버포장 건수</label><input type="number" min="0" id="rc-naver-count" value="${h(f.naver_count??'')}" placeholder="1"></div>
    </div>
    <div class="rc-subtotal"><span>홀 · 포장 · 네이버 소계</span><b id="rc-hall-sum">0원</b></div>
   </div>
   <div class="rc-form-section"><div class="rc-form-label">03 · 배달앱 4사 (배민은 한그릇·취소까지)</div>
    <div class="scroll-x"><table class="rc-input-table"><thead><tr><th>채널</th><th>총 결제금액</th><th>건수</th><th>한그릇 금액</th><th>한그릇 건수</th><th>취소 금액</th><th>취소 건수</th></tr></thead><tbody>
    ${Object.entries(RC_ROWS).map(([name,cfg])=>{const r=f.rows[name]||{};const hint=cfg.hint;return `<tr><th>${name}</th>
      <td><input type="number" min="0" id="rc-${cfg.code}-gross" value="${h(r.gross??'')}" placeholder="${hint[0]}"></td>
      <td><input type="number" min="0" id="rc-${cfg.code}-orders" value="${h(r.orders??'')}" placeholder="${hint[1]}"></td>
      <td>${name==='배민'?`<input type="number" min="0" id="rc-baemin-han-amount" value="${h(r.hanAmount??'')}" placeholder="${hint[2]}">`:'<span class="rc-na">—</span>'}</td>
      <td>${name==='배민'?`<input type="number" min="0" id="rc-baemin-han-count" value="${h(r.hanCount??'')}" placeholder="${hint[3]}">`:'<span class="rc-na">—</span>'}</td>
      <td><input type="number" min="0" id="rc-${cfg.code}-cancel-amount" value="${h(r.cancelAmount??'')}" placeholder="0"></td>
      <td><input type="number" min="0" id="rc-${cfg.code}-cancel-count" value="${h(r.cancelCount??'')}" placeholder="0"></td></tr>`}).join('')}
    </tbody></table></div>
    <div class="rc-subtotal"><span>배달앱 소계</span><b id="rc-delivery-sum">0원</b></div>
   </div>
   <div class="rc-form-section"><div class="rc-form-label">04 · 자가배달과 당일 지출</div>
    <div class="form-grid">
     <div class="field"><label>자가배달 건수</label><input type="number" min="0" id="rc-self" value="${h(f.self_delivery_count??'')}" placeholder="3"><span class="help">가게가 직접 배달한 건. 매출 합계에는 넣지 않고 따로 적어요.</span></div>
    </div>
    <div class="rc-exp-head"><b>당일 발주 · 운영 지출</b><span>닭 발주·식용유·기름값처럼 여러 줄로 적어요</span></div>
    <div id="rc-exp-rows">${expenses.map((e,i)=>`<div class="rc-exp-row">
      <input class="rc-exp-name" type="text" maxlength="80" placeholder="예: 닭 발주" value="${h(e.name||'')}" aria-label="지출 항목 ${i+1}">
      <input class="rc-exp-amount" type="number" min="0" placeholder="294800" value="${h(e.amount??'')}" aria-label="지출 금액 ${i+1}">
      <button type="button" class="btn btn-sm rc-exp-del" data-action="rc-remove-expense" data-id="${i}" aria-label="지출 줄 ${i+1} 삭제">×</button>
     </div>`).join('')}</div>
    <button type="button" class="btn btn-sm btn-tint" data-action="rc-add-expense">＋ 지출 항목 추가</button>
    <div class="rc-subtotal"><span>지출 합계</span><b id="rc-exp-sum">0원</b></div>
   </div>
   <div class="rc-form-section"><div class="rc-form-label">05 · 취소 건 환급 검산 (선택)</div>
    <div class="field"><label>취소 건 (한 줄에 하나 · 없으면 비워두세요)</label>
     <textarea id="rc-cancels" rows="3" placeholder="배민,B-1042,전액,29000,4000,7.8,0,1750">${h(f.cancels||'')}</textarea>
     <span class="help">채널,주문번호,전액/부분,주문금액,배달팁,수수료율(%),부분취소금액,실제환급</span></div>
   </div>
   <div class="rc-total-preview" id="rc-total-preview">
    <div><span>총매출</span><b id="rc-total-sum">0원</b></div>
    <div><span>− 지출</span><b id="rc-total-exp">0원</b></div>
    <div class="grand"><span>매출 − 지출</span><b id="rc-total-balance">0원</b></div>
   </div>
   <div class="form-actions">
    <button type="button" class="btn" data-action="rc-fill-sample">샘플 값 채우기</button>
    <button type="button" class="btn" data-action="upload-reconcile">CSV·JSON 가져오기</button>
    <button type="button" class="btn btn-primary" data-action="submit-reconcile">검산 실행</button>
   </div>
   <input type="file" id="rc-file" accept=".csv,.json,text/csv,application/json">
  </section>`;
}
function readReconcileForm(){
  const f=rcFormState();
  const val=id=>{const el=document.getElementById(id);return el?el.value:''};
  Object.assign(f,{
    date:val('rc-date')||f.date,
    pos_total:val('rc-pos'),card_sales:val('rc-card'),cash_sales:val('rc-cash'),
    naver_amount:val('rc-naver'),naver_count:val('rc-naver-count'),
    self_delivery_count:val('rc-self'),book_total:val('rc-book'),cancels:val('rc-cancels'),
  });
  f.expenses=Array.from(document.querySelectorAll('#rc-exp-rows .rc-exp-row')).map(row=>({
    name:row.querySelector('.rc-exp-name')?.value||'',
    amount:row.querySelector('.rc-exp-amount')?.value||''}));
  const rows={};
  Object.entries(RC_ROWS).forEach(([name,cfg])=>{
    const r={gross:val(`rc-${cfg.code}-gross`),orders:val(`rc-${cfg.code}-orders`),
      hanAmount:val('rc-baemin-han-amount'),hanCount:val('rc-baemin-han-count'),
      cancelAmount:val(`rc-${cfg.code}-cancel-amount`),cancelCount:val(`rc-${cfg.code}-cancel-count`)};
    if(name!=='배민'){r.hanAmount='';r.hanCount=''}
    if(Object.values(r).some(v=>v!==''))rows[name]=r;
  });
  f.rows=rows;
  return f;
}
function rcPreviewCalc(){
  const n=id=>{const el=document.getElementById(id);return el?num(el.value):0};
  const hall=n('rc-card')+n('rc-cash')+n('rc-naver');
  let delivery=0;
  Object.values(RC_ROWS).forEach(cfg=>{delivery+=n(`rc-${cfg.code}-gross`)});
  const exp=Array.from(document.querySelectorAll('.rc-exp-amount')).reduce((a,el)=>a+num(el.value),0);
  return {hall,delivery,exp,total:hall+delivery,balance:hall+delivery-exp};
}
function updateReconcilePreview(){
  if(state.tab!=='reconcile')return;
  const v=rcPreviewCalc();
  const set=(id,text)=>{const el=document.getElementById(id);if(el)el.textContent=text};
  set('rc-hall-sum',won(v.hall));set('rc-delivery-sum',won(v.delivery));set('rc-exp-sum','−'+won(v.exp));
  set('rc-total-sum',won(v.total));set('rc-total-exp','−'+won(v.exp));set('rc-total-balance',won(v.balance));
}
async function fillSampleForm(){
  const ex=state.reconcileExample||await api('/api/reconcile/example');
  state.reconcileExample=ex;
  state.reconcileForm={
    date:ex.business_date||todayStr(),pos_total:String(ex.pos_total),card_sales:String(ex.card_sales),
    cash_sales:String(ex.cash_sales),naver_amount:String(ex.naver_amount),
    naver_count:String(ex.naver_count),self_delivery_count:String(ex.self_delivery_count),
    book_total:String(ex.book_total),
    rows:Object.fromEntries((ex.channels||[]).map(c=>[c.channel,{
      gross:String(c.gross_sales??''),orders:String(c.order_count??''),
      hanAmount:c.channel==='배민'?String(c.han_greut_amount??''):'',
      hanCount:c.channel==='배민'?String(c.han_greut_count??''):'',
      cancelAmount:String(c.cancel_amount??''),cancelCount:String(c.cancel_count??'')}])),
    expenses:(ex.expenses||[]).map(e=>({name:e.name,amount:String(e.amount)})),
    cancels:'',
  };
  state.reconcileOpen=true;render();
  toast('12/2 실제 마감 값을 채웠어요. 숫자를 바꿔 검산해 보세요.');
}
function reconcilePage(){
  const r=state.reconcile;
  const head=pageHeader('DAILY CLOSE','오늘 마감, 공책 그대로 검산 끝','홀·포장·네이버와 배달 4사 매출을 더하고, 당일 발주 지출을 빼서 공책 숫자와 맞춰요. 취소 환급 누락은 빨간불로 알려드려요.',
    `<button class="btn btn-primary" data-action="run-sample">✦ 12/2 실제 마감 불러오기</button><button class="btn" data-action="toggle-reconcile-form">${state.reconcileOpen?'입력 닫기':'공책 직접 입력'}</button>`);
  if(!r||!r.session){
    return head+`<section class="panel rc-empty"><div class="em-icon">₩</div><b>아직 마감 검산 기록이 없어요</b><p>12/2 실제 공책 구조(총매출 922,900원 · 지출 510,800원 · 잔액 412,100원)로 먼저 눌러 보세요.</p><div class="rc-empty-actions"><button class="btn btn-tint" data-action="run-sample">✦ 12/2 실제 마감 불러오기</button><button class="btn" data-action="run-sample-cancels">취소 환급 빨간불 예시</button></div>${state.reconcileOpen?rcForm():''}</section>`;
  }
  const s=r.summary, red=r.findings.filter(f=>f.severity==='red'), warn=r.findings.filter(f=>f.severity==='warn');
  return head+
   `<div class="rc-meta"><span>${h(r.session.business_date)} 마감 · ${h(r.session.store_name)} · ${h(RC_SOURCE[r.session.source]||r.session.source)} · ${h(when(r.session.created_at))} 저장</span>${r.history.length>1?`<span class="rc-hist-row">${r.history.slice(0,6).map(x=>`<button class="rc-hist ${x.red_count?'red':''}" data-action="load-reconcile" data-id="${x.id}">${h(String(x.business_date).slice(5))} ${x.red_count?`●${x.red_count}`:'✓'}</button>`).join('')}</span>`:''}</div>`+
   rcKpis(s,r)+
   (red.length?`<section class="rc-alert"><div class="rc-alert-head">🚨 빨간불 ${red.length}건 · ${won(s.red_amount)}</div>${red.map(f=>`<div class="rc-alert-line"><b>${h(f.title)}</b><span>${h(f.detail)}${f.order_no?` · ${h(f.order_no)}`:''}</span></div>`).join('')}</section>`
     :`<section class="rc-clear">✓ 빨간불 없음 · 오늘 마감은 깔끔해요</section>`)+ (warn.length?`<section class="rc-warn">확인 필요 ${warn.length}건 — ${warn.map(f=>h(f.title)).join(' · ')}</section>`:'')+
   ((s.mode||'legacy')==='breakdown'?rcClosePanel(r):'')+
   `<section class="rc-card-grid">${r.channels.map(rcChannelCard).join('')}</section>`+
   `<section class="panel rc-panel"><div class="panel-top"><h2>취소 환급 검산</h2><div class="inline-row"><button class="btn btn-sm" data-action="run-sample-cancels">빨간불 예시 보기</button><span class="mini-badge ${red.length?'warn':'pink'}">${r.cancels.length}건 · 예상 ${won(s.cancel_expected_total)} / 실제 ${won(s.cancel_actual_total)}</span></div></div>
     ${r.cancels.length?`<div class="rc-cancels">${r.cancels.map(rcCancelItem).join('')}</div>`:'<div class="empty">취소 건이 없어요. 취소가 생긴 날은 직접 입력에 한 줄 추가해 주세요.</div>'}
     <p class="rc-formula">예상 환급 = 중개수수료 환급 + 배달팁 환급 − 취소수수료 · 부분 취소는 배달팁 환급 없음</p></section>`+
   (r.session.memo?`<p class="rc-memo">${h(r.session.memo)}</p>`:'')+
   (state.reconcileOpen?rcForm():'');
}
function parseCancelLines(text){
  return String(text||'').split(/\r?\n/).map(l=>l.trim()).filter(Boolean).map((line,idx)=>{
    const p=line.split(',').map(x=>x.trim());
    if(p.length<4)throw Error(`${idx+1}번째 취소 줄: 채널,주문번호,전액/부분,주문금액 순으로 적어주세요.`);
    const type=(p[2]==='부분'||(p[2]||'').toLowerCase()==='partial')?'partial':'full';
    const rate=p[5]&&!Number.isNaN(Number(p[5]))?Number(p[5]):null;
    return {channel:p[0],order_no:p[1]||'',cancel_type:type,order_amount:num(p[3]),
      delivery_tip:num(p[4]),commission_rate:rate,partial_amount:num(p[6]),actual_refund:num(p[7])};
  });
}
async function submitReconcile(){
  const f=readReconcileForm();
  const channels=Object.entries(f.rows).map(([name,r])=>({
    channel:name,order_count:num(r.orders),gross_sales:num(r.gross),
    han_greut_amount:num(r.hanAmount),han_greut_count:num(r.hanCount),
    cancel_amount:num(r.cancelAmount),cancel_count:num(r.cancelCount),confirmed:true,
  }));
  const expenses=f.expenses.filter(e=>String(e.name).trim()||num(e.amount))
    .map(e=>({name:String(e.name).trim(),amount:num(e.amount)}));
  const form={business_date:f.date||todayStr(),pos_total:num(f.pos_total),
    card_sales:num(f.card_sales),cash_sales:num(f.cash_sales),
    naver_amount:num(f.naver_amount),naver_count:num(f.naver_count),
    self_delivery_count:num(f.self_delivery_count),book_total:num(f.book_total),
    expenses,channels,cancels:parseCancelLines(f.cancels)};
  if(!form.pos_total&&!form.card_sales&&!form.cash_sales&&!form.naver_amount&&!form.channels.length&&!form.cancels.length)throw Error('POS 영수증이나 채널 매출을 하나 이상 입력해 주세요.');
  const res=await post('/api/reconcile/check',form);
  state.reconcile=res;state.reconcileOpen=false;state.reconcileForm=null;render();
  toast(res.summary.red_count?`검산 완료 · 빨간불 ${res.summary.red_count}건 ${won(res.summary.red_amount)}`:'검산 완료 · 빨간불 없음');
}
async function uploadReconcile(){
  const f=$('#rc-file')?.files?.[0];if(!f)throw Error('CSV 또는 JSON 파일을 선택해 주세요.');
  const fd=new FormData();fd.append('file',f);
  fd.append('business_date',$('#rc-date')?.value||'');
  fd.append('pos_total',$('#rc-pos')?.value||'0');
  fd.append('hall_sales','0');
  const res=await api('/api/reconcile/import',{method:'POST',body:fd});
  state.reconcile=res;state.reconcileOpen=false;state.reconcileForm=null;render();
  toast(`파일에서 취소 ${res.cancels.length}건 · 채널 ${res.channels.length}개를 가져와 검산했어요.`);
}

function render(){const root=$('#main');const views={dashboard,reconcile:reconcilePage,design:designPage,products:productsPage,poster:posterPage,draft:draftsPage,sales:salesPage};root.innerHTML=views[state.tab]();bindPage()}
function bindPage(){
 const sel=$('#main-product');if(sel)sel.addEventListener('change',act(async()=>{
  state.selectedProduct=Number(sel.value);state.poster=null;state.draft=null;state.posterLayout='';await fetchPhotos();render();
 }));
 if(state.tab==='design'){
  ['name','title','subtitle','layout'].forEach(k=>{const n=$(`#style-${k}`);if(n)n.addEventListener('input',()=>{state.styleForm[k]=n.value})});
  const dec=$('#style-decor');if(dec)dec.addEventListener('change',()=>{state.styleForm.decorations=dec.checked});
  const chat=$('#chat-form');chat?.addEventListener('submit',act(async e=>{e.preventDefault();const input=$('#chat-input'),msg=input.value.trim();if(!msg)return;input.value='';state.chat.push({role:'user',text:msg});render();const res=await post('/api/design/chat',{message:msg,history:state.chat});state.chat.push({role:'assistant',text:res.reply});state.suggestion=res.suggestion;render();$('#chat-log')?.scrollTo(0,99999)}));
 }
 if(state.tab==='poster'){
  $('#upload-form')?.addEventListener('submit',act(uploadPhotos));
  $('#compare-photo')?.addEventListener('change',e=>{state.comparisonId=Number(e.target.value)});
  $('#poster-layout')?.addEventListener('input',e=>{state.posterLayout=e.target.value});
  $$('.photo-check').forEach(box=>box.addEventListener('change',()=>{
    const id=Number(box.dataset.photoId);state.photoOrder=box.checked?[...state.photoOrder,id]:state.photoOrder.filter(i=>i!==id);render();
  }));
 }
 if(state.tab==='reconcile'){
  $('#rc-file')?.addEventListener('change',act(uploadReconcile));
  document.querySelectorAll('.rc-form input, .rc-form textarea').forEach(el=>el.addEventListener('input',()=>{
    readReconcileForm();updateReconcilePreview();
  }));
  updateReconcilePreview();
 }
 if(state.tab==='sales'){
  $('#sale-form')?.addEventListener('submit',act(registerSale));
  ['qty','unit','discount','shipactual','shipcharged'].forEach(i=>$(`#sale-${i}`)?.addEventListener('input',calcSalePreview));
  calcSalePreview();
 }
}
async function fetchPhotos(){if(!state.selectedProduct){state.photos=[];state.photoOrder=[];return}
 state.photos=await api(`/api/products/${state.selectedProduct}/photos`);
 const items=state.photos.filter(p=>p.role==='item');
 state.photoOrder=state.photoOrder.filter(id=>items.some(p=>p.id===id));
 if(state.photoOrder.length===0)state.photoOrder=items.slice(0,9).map(p=>p.id);
 if(state.comparisonId && !state.photos.find(p=>p.id===state.comparisonId))state.comparisonId=0;
}
function closeModal(){$('#modal-root').innerHTML=''}
function modal(title,content){$('#modal-root').innerHTML=`<div class="modal-backdrop" id="overlay"><div class="modal" role="dialog" aria-modal="true"><div class="modal-head"><h2>${h(title)}</h2><button class="close-x" data-action="close-modal" aria-label="닫기">×</button></div>${content}</div></div>`}
function openProductForm(id=0){
 const p=id?state.products.find(x=>x.id===id):null;
 const fields=[['name','상품 이름','text','',true],['category','분류','text','키링 / 피규어 / 문구',false],['sku','재고 코드 (선택)','text','',false],
 ['sale_price','판매가 (원)','number','0',false],['purchase_cost','개당 매입원가 (원)','number','0',false],
 ['inbound_shipping_unit','개당 사입 배송비 (원)','number','0',false],['packaging_cost','개당 포장비 (원)','number','0',false],
 ['fee_rate','플랫폼 수수료 (%)','number','0',false],['shipping_cost_estimate','예상 실제 발송비 (원)','number','0',false],
 ['shipping_charged_estimate','예상 고객 부담 배송비 (원)','number','0',false],
 ['low_stock_threshold','재고 부족 알림 기준 (개)','number','3',false]];
 const html=`<form id="product-form"><div class="form-grid">${fields.map(([key,label,type,placeholder,required])=>`<div class="field ${key==='name'?'full':''}"><label for="prod-${key}">${label}</label><input id="prod-${key}" name="${key}" type="${type}" ${type==='number'?'step="any" min="0"':''} value="${h(p?.[key]??(key==='low_stock_threshold'?3:key==='fee_rate'?0:''))}" placeholder="${placeholder}" ${required?'required':''}></div>`).join('')}
 ${!p?`<div class="field"><label>초기 보유 재고 (개)</label><input name="stock" type="number" value="0" min="0" step="1"></div>`:''}
 <div class="field full"><label>상품 주의사항 · 고지 문구</label><textarea name="notes" placeholder="예: 공장 제작 특성상 스크래치가 있습니다. 예민한 분은 구매를 피해주세요.">${h(p?.notes||'')}</textarea></div></div>
 ${p?`<div class="notice blue" style="margin-top:14px">기존 재고는 여기서 수정되지 않아요. 입고/손실 내역은 재고 조정에서 기록합니다.</div>`:''}
 <div class="form-actions"><button class="btn" type="button" data-action="close-modal">닫기</button><button type="submit" class="btn btn-primary">${p?'상품 저장':'상품 등록'}</button></div></form>`;
 modal(p?'상품 정보 수정':'새 상품 등록',html);
 $('#product-form').addEventListener('submit',act(async e=>{
  e.preventDefault();const fd=new FormData(e.target);let obj=Object.fromEntries(fd.entries());
  for(const key of ['sale_price','purchase_cost','inbound_shipping_unit','packaging_cost','fee_rate','shipping_cost_estimate','shipping_charged_estimate','stock','low_stock_threshold'])if(obj[key]!==undefined)obj[key]=Number(obj[key]||0);
  const res=p?await put(`/api/products/${p.id}`,obj):await post('/api/products',obj);
  state.selectedProduct=res.id;closeModal();await updateState();await fetchPhotos();render();toast(p?'상품을 수정했어요.':'새 상품이 등록됐어요.');
 }));
}
function stockModal(id){const p=state.products.find(x=>x.id===id);if(!p)return;
 modal(`${p.name} · 재고 조정`,`<form id="stock-form" class="stack gap12"><div class="notice blue">현재 재고 <b>${p.stock}개</b>. 입고는 +숫자, 불량·손실은 -숫자로 입력하세요.</div>
 <div class="field"><label>변경 수량</label><input name="change" type="number" step="1" placeholder="예: 10 또는 -2" required></div><div class="field"><label>변경 사유</label><input name="reason" placeholder="예: 사입 10개 입고" required maxlength="180"></div><div class="form-actions"><button class="btn" type="button" data-action="close-modal">닫기</button><button class="btn btn-primary">재고 기록</button></div></form>`);
 $('#stock-form').addEventListener('submit',act(async e=>{e.preventDefault();const fd=new FormData(e.target);await post('/api/stock/adjust',{product_id:id,change:Number(fd.get('change')),reason:fd.get('reason')});closeModal();await updateState();render();toast('재고 변동이 기록됐어요.')}));
}
function photoPanelModal(id){const p=state.products.find(x=>x.id===id);if(!p)return;state.selectedProduct=id;
 modal(`${p.name} · 작업 메뉴`,`<div class="stack"><div class="notice pink">재고 <b>${p.stock}개</b> · 판매가 <b>${won(p.sale_price)}</b> · 개당 예상 이익 <b>${won(p.estimated_profit)}</b></div>
 <button class="btn btn-tint" data-action="modal-go-poster">▣ 상품 사진 등록 · 누끼 · 포스터</button>
 <button class="btn btn-tint" data-action="modal-go-draft">☷ 판매글 작성</button>
 <button class="btn btn-tint" data-action="modal-go-sales">↗ 판매 기록</button>
 <button class="btn" data-action="modal-stock" data-id="${id}">＋ 입고·손실 조정</button></div>`)
}
async function uploadPhotos(e){e.preventDefault();const files=$('#upload-files')?.files||[], role=$('#upload-role').value,method=$('#upload-method').value;
 if(!files.length)throw Error('사진을 선택해 주세요.');if(!state.selectedProduct)throw Error('상품을 선택해 주세요.');
 const btn=$('#upload-button');btn.disabled=true;btn.textContent=`업로드 중 (0/${files.length})…`;
 let errors=[];
 for(let i=0;i<files.length;i++){
  const fd=new FormData();fd.append('file',files[i]);fd.append('product_id',String(state.selectedProduct));fd.append('role',role);fd.append('method',method);
  try{await api('/api/photos',{method:'POST',body:fd})}catch(ex){errors.push(`${files[i].name}: ${ex.message}`)}
  btn.textContent=`업로드 중 (${i+1}/${files.length})…`;
 }
 await fetchPhotos();render();toast(errors.length?errors.join('\n'): `${files.length}장 사진을 등록했어요. 누끼를 검수해 주세요.`,!!errors.length);
}
async function createPoster(){if(!state.photoOrder.length)throw Error('상품 사진을 선택해 주세요.');
 const result=await post('/api/poster/generate',{product_id:state.selectedProduct,photo_ids:state.photoOrder,
 comparison_photo_id:state.comparisonId||null,layout_override:(state.posterLayout||'').trim()||null});
 state.poster=result;render();toast(result.draft?'미확정 템플릿 시안 생성 완료. 디자인 확정 후 재생성해 주세요.':'포스터가 생성됐어요. 누끼와 텍스트를 검수해 주세요.');
}
function cropModal(photoId){const p=state.photos.find(x=>x.id===photoId);if(!p)return;
 state.cropPhotoId=photoId;state.cropRect=null;
 modal('원본 사진에서 상품 하나 자르기',`<div class="notice pink" style="margin-bottom:15px">사진 위에서 마우스 또는 손가락으로 원하는 상품 영역을 드래그하세요. 원본은 그대로 보존되고 <b>새 사진</b>으로 저장됩니다.</div>
 <div class="crop-stage" id="crop-stage"><img id="crop-image" class="crop-image" src="${h(p.original_url)}" draggable="false"><div id="crop-selection" class="crop-selection" style="display:none"></div></div>
 <div class="form-grid" style="margin-top:14px"><div class="field"><label>누끼 처리</label><select id="crop-method"><option value="auto">자동 누끼 후 검수</option><option value="none">이미지 영역 그대로</option><option value="grabcut">GrabCut</option><option value="rembg">rembg</option></select></div><div class="field"><label>선택 영역</label><input id="crop-value" readonly placeholder="사진에서 영역 선택"></div></div>
 <div class="form-actions"><button class="btn" data-action="close-modal">닫기</button><button class="btn btn-primary" data-action="crop-submit">선택 영역 사진으로 등록</button></div>`);
 const image=$('#crop-image');const stage=$('#crop-stage');let start=null;
 function getPos(ev){const r=image.getBoundingClientRect();return{x:Math.max(0,Math.min(r.width,ev.clientX-r.left)),y:Math.max(0,Math.min(r.height,ev.clientY-r.top)),r}}
 stage.addEventListener('pointerdown',ev=>{ev.preventDefault();stage.setPointerCapture(ev.pointerId);start=getPos(ev);});
 stage.addEventListener('pointermove',ev=>{if(!start)return;const pos=getPos(ev);const sx=Math.min(start.x,pos.x),sy=Math.min(start.y,pos.y);const sw=Math.abs(pos.x-start.x),sh=Math.abs(pos.y-start.y);
  const outline=$('#crop-selection');outline.style.display='block';Object.assign(outline.style,{left:`${sx}px`,top:`${sy}px`,width:`${sw}px`,height:`${sh}px`});
 });
 stage.addEventListener('pointerup',ev=>{if(!start)return;const pos=getPos(ev),scaleX=image.naturalWidth/Math.max(1,pos.r.width),scaleY=image.naturalHeight/Math.max(1,pos.r.height);
  state.cropRect={x:Math.round(Math.min(start.x,pos.x)*scaleX),y:Math.round(Math.min(start.y,pos.y)*scaleY),
   width:Math.round(Math.abs(pos.x-start.x)*scaleX),height:Math.round(Math.abs(pos.y-start.y)*scaleY)};
  $('#crop-value').value=`${state.cropRect.width} × ${state.cropRect.height} px`;
  start=null;
 });
}
function manualMaskModal(photoId){
 const p=state.photos.find(x=>x.id===photoId);if(!p)return;
 modal('누끼 보정 · 실제 원본 픽셀 유지',`<div class="notice pink" style="margin-bottom:14px"><b>원본 사진 자체는 수정되지 않아요.</b> 브러시로 투명하게 지울 영역 또는 복구할 영역만 칠해 주세요. 실제 색상/무늬는 서버에서 원본으로 다시 합성합니다.</div>
 <div class="crop-stage" style="background:repeating-conic-gradient(#eee 0 25%,#fff 0 50%) 50%/24px 24px"><canvas id="mask-canvas" class="crop-image" style="cursor:crosshair"></canvas></div>
 <div class="form-grid" style="margin-top:15px"><div class="field"><label>브러시 모드</label><select id="mask-mode"><option value="remove">지우기 (배경 투명)</option><option value="restore">복구하기 (원본 픽셀)</option></select></div><div class="field"><label>브러시 크기</label><input id="mask-radius" type="range" min="5" max="100" value="35"></div></div>
 <div class="form-actions"><button class="btn" id="mask-undo" type="button">한 단계 되돌리기</button><button class="btn btn-primary" id="mask-save" type="button" disabled>검수 후 누끼 저장</button></div>`);
 const canvas=$('#mask-canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true}),history=[];
 let source=null,alpha=null,painting=false,last=null;
 const load=url=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve(img);img.onerror=()=>reject(Error('이미지를 불러오지 못했어요.'));img.src=url;});
 Promise.all([load(p.original_url),load(p.cutout_url||p.original_url)]).then(([orig,cut])=>{
   canvas.width=orig.naturalWidth;canvas.height=orig.naturalHeight;
   ctx.drawImage(orig,0,0);source=ctx.getImageData(0,0,canvas.width,canvas.height);
   const tmp=document.createElement('canvas');tmp.width=canvas.width;tmp.height=canvas.height;
   const t=tmp.getContext('2d',{willReadFrequently:true});t.drawImage(cut,0,0,tmp.width,tmp.height);
   const cutData=t.getImageData(0,0,tmp.width,tmp.height).data;
   alpha=new Uint8Array(canvas.width*canvas.height);
   for(let i=0;i<alpha.length;i++)alpha[i]=cutData[i*4+3];
   redraw();$('#mask-save').disabled=false;
 }).catch(e=>toast(e.message,true));
 function redraw(){if(!source||!alpha)return;const frame=new ImageData(new Uint8ClampedArray(source.data),canvas.width,canvas.height);
   for(let i=0;i<alpha.length;i++)frame.data[i*4+3]=Math.min(frame.data[i*4+3],alpha[i]);
   ctx.putImageData(frame,0,0);
 }
 function paint(ev){if(!painting||!alpha)return;
   const r=canvas.getBoundingClientRect();const x=(ev.clientX-r.left)*(canvas.width/r.width),y=(ev.clientY-r.top)*(canvas.height/r.height);
   const radius=Number($('#mask-radius').value)*(canvas.width/r.width)/3;
   const value=$('#mask-mode').value==='restore'?255:0;
   const steps=last?Math.max(1,Math.ceil(Math.hypot(x-last.x,y-last.y)/(Math.max(3,radius*.3)))):1;
   for(let k=0;k<steps;k++){
    const cx=last?last.x+(x-last.x)*(k+1)/steps:x,cy=last?last.y+(y-last.y)*(k+1)/steps:y;
    for(let row=Math.max(0,Math.floor(cy-radius));row<Math.min(canvas.height,Math.ceil(cy+radius));row++){
      for(let col=Math.max(0,Math.floor(cx-radius));col<Math.min(canvas.width,Math.ceil(cx+radius));col++){
        if((col-cx)**2+(row-cy)**2<=radius**2)alpha[row*canvas.width+col]=value;
      }
    }
   }
   last={x,y};redraw();
 }
 canvas.addEventListener('pointerdown',ev=>{if(!alpha)return;ev.preventDefault();canvas.setPointerCapture(ev.pointerId);
   history.push(new Uint8Array(alpha));if(history.length>10)history.shift();painting=true;last=null;paint(ev);
 });
 canvas.addEventListener('pointermove',paint);
 canvas.addEventListener('pointerup',()=>{painting=false;last=null});
 $('#mask-undo').onclick=()=>{if(!history.length)return;alpha=history.pop();redraw()};
 $('#mask-save').onclick=act(async()=>{
   if(!alpha)throw Error('사진을 불러오는 중입니다.');
   const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
   if(!blob)throw Error('누끼 PNG를 만들 수 없어요.');
   const fd=new FormData();fd.append('file',blob,'manual-mask.png');
   await api(`/api/photos/${photoId}/mask`,{method:'POST',body:fd});closeModal();await fetchPhotos();render();
   toast('누끼 수정 완료! 캐릭터 색상은 원본 그대로 보존했어요.');
 });
}
function calcSalePreview(){if(state.tab!=='sales')return;const p=state.products.find(x=>x.id===state.selectedProduct);if(!p)return;
 const qty=num($('#sale-qty')?.value),unit=num($('#sale-unit')?.value),discount=num($('#sale-discount')?.value),actual=num($('#sale-shipactual')?.value),charged=num($('#sale-shipcharged')?.value);
 const n=unit*qty-discount;const revenue=n+charged,fee=Math.round(n*p.fee_rate/100),cost=qty*(p.purchase_cost+p.inbound_shipping_unit+p.packaging_cost)+actual+fee,profit=revenue-cost;
 $('#sale-profit-preview').innerHTML=`매출 <b>${won(revenue)}</b> − 비용 <b>${won(cost)}</b> = 예상 이익 <b class="${profit>=0?'positive':'negative'}">${won(profit)}</b><br>마진율 <b>${revenue>0?(profit/revenue*100).toFixed(1):'0.0'}%</b> · 재고 ${p.stock} → ${p.stock-qty}개 ${qty>p.stock?'<span class="low">(재고 부족)</span>':''}`;
}
async function registerSale(e){e.preventDefault();const req={product_id:state.selectedProduct,qty:num($('#sale-qty').value),
 channel:$('#sale-channel').value,unit_price:num($('#sale-unit').value),discount:num($('#sale-discount').value),
 shipping_actual:num($('#sale-shipactual').value),shipping_charged:num($('#sale-shipcharged').value)};
 if(!confirm(`판매 ${req.qty}개를 확정하고 재고를 차감할까요?`))return;
 const result=await post('/api/sales',req);await updateState();render();toast(`판매 저장! 이익 ${won(result.profit)} · 남은 재고 ${result.remaining_stock}개`);
}
async function createDraft(){const channel=$('#draft-channel')?.value||'당근',extra_notes=$('#draft-extra')?.value||'';
 const res=await post(`/api/products/${state.selectedProduct}/draft`,{channel,extra_notes});state.draft=res;render();toast('판매글 초안이 준비됐어요. 실제 상품 정보를 검수해 주세요.');
}
async function saveDraft(){const body={channel:state.draft.channel,title:$('#draft-title').value,body:$('#draft-body').value};
 await post(`/api/products/${state.selectedProduct}/drafts`,body);state.draft={...state.draft,...body};toast('수정한 판매글을 저장했어요.');}
async function copyDraft(){const text=$('#draft-title').value+'\n\n'+$('#draft-body').value;await navigator.clipboard.writeText(text);toast('판매글을 복사했어요.');}
async function handleButton(e){const b=e.target.closest('[data-action]');if(!b)return;
 const action=b.dataset.action,id=Number(b.dataset.id||0);switch(action){
 case'go-design':setTab('design');break;case'go-sales':setTab('sales');break;
 case'go-reconcile':setTab('reconcile');break;
 case'run-sample':{const res=await post('/api/reconcile/sample',{});state.reconcile=res;state.reconcileOpen=false;state.reconcileForm=null;render();toast(`12/2 실제 마감 검산 완료 · 총매출 ${won(res.summary.total_sales)} · 잔액 ${won(res.summary.net_balance)}`);break;}
 case'run-sample-cancels':{const res=await post('/api/reconcile/sample',{demo_cancel:true});state.reconcile=res;state.reconcileOpen=false;state.reconcileForm=null;render();toast(`취소 환급 빨간불 예시 · 누락 ${won(res.summary.red_amount)}`);break;}
 case'rc-fill-sample':await fillSampleForm();break;
 case'rc-add-expense':{readReconcileForm();state.reconcileForm.expenses.push({name:'',amount:''});render();break;}
 case'rc-remove-expense':{readReconcileForm();const list=state.reconcileForm.expenses;if(list.length>1)list.splice(id,1);else state.reconcileForm.expenses=[{name:'',amount:''}];render();break;}
 case'toggle-reconcile-form':state.reconcileOpen=!state.reconcileOpen;render();break;
 case'submit-reconcile':await submitReconcile();break;
 case'upload-reconcile':{const el=$('#rc-file');if(el&&(!el.files||!el.files.length)){el.click();break;}await uploadReconcile();break;}
 case'load-reconcile':{state.reconcile=await api(`/api/reconcile/sessions/${id}`);render();toast(`${state.reconcile.session.business_date} 마감 기록을 불러왔어요.`);break;}
 case'new-product':openProductForm();break;case'edit-product':openProductForm(id);break;
 case'open-product':photoPanelModal(id);break;case'modal-stock':closeModal();stockModal(id);break;
 case'modal-go-poster':closeModal();await fetchPhotos();setTab('poster');break;
 case'modal-go-draft':closeModal();setTab('draft');break;
 case'modal-go-sales':closeModal();setTab('sales');break;
 case'close-modal':closeModal();break;
 case'choose-palette':state.styleForm.preset=b.dataset.palette;render();break;
 case'generate-background':{
  const description=$('#bg-prompt').value.trim();if(description.length<5)throw Error('배경의 분위기를 조금 더 자세히 적어주세요.');
  if(!confirm('OpenAI 이미지 API에서 별도 비용이 발생할 수 있어요. 상품 사진은 보내지 않고 장식 배경만 생성할까요?'))return;
  const result=await post('/api/template/background/generate',{description});
  state.template=result;state.styleForm={...result.settings};render();
  toast('GPT 장식 배경이 생성됐어요. 확인하고 디자인을 잠가 주세요.');break;
 }
 case'upload-background':{
  const file=$('#custom-background').files?.[0];if(!file)throw Error('장식용 배경 이미지를 선택해 주세요.');
  const fd=new FormData();fd.append('file',file);
  const updated=await api('/api/template/background',{method:'POST',body:fd});
  state.template=updated;state.styleForm={...updated.settings};render();toast('맞춤 배경이 등록됐어요. 디자인 확정 전에 미리보기를 확인하세요.');break;
 }
 case'reset-background':{
  if(!confirm('맞춤 배경 대신 기본 체크무늬로 되돌릴까요?'))return;
  state.template=await post('/api/template/background/reset',{});state.styleForm={...state.template.settings};render();break;
 }
 case'save-template':{
  state.styleForm.name=$('#style-name').value;state.styleForm.title=$('#style-title').value;state.styleForm.subtitle=$('#style-subtitle').value;state.styleForm.layout=$('#style-layout').value;
  state.styleForm.decorations=$('#style-decor').checked;
  const res=await put('/api/template',state.styleForm);state.template=res;state.styleForm={...res.settings};render();toast('템플릿 설정이 저장됐어요.');break;
 }
 case'lock-template':{
  if(!confirm('현재 디자인을 저장한 뒤 잠그고, 이후 상품에도 동일하게 적용할까요?'))return;
  state.styleForm.name=$('#style-name').value;state.styleForm.title=$('#style-title').value;
  state.styleForm.subtitle=$('#style-subtitle').value;state.styleForm.layout=$('#style-layout').value;
  state.styleForm.decorations=$('#style-decor').checked;
  await put('/api/template',state.styleForm);
  state.template=await post('/api/template/lock',{});state.styleForm={...state.template.settings};render();toast('디자인이 저장되고 잠겼어요.');break;
 }
 case'unlock-template':{
  if(!confirm('디자인 잠금을 해제할까요? 기존 포스터에는 영향이 없지만, 앞으로 생성되는 포스터 디자인이 바뀔 수 있어요.'))return;
  state.template=await post('/api/template/unlock',{});render();toast('디자인 잠금이 해제됐어요.');break;
 }
 case'apply-suggestion':{
  if(!state.suggestion||state.template.locked)return;
  const v=state.suggestion;for(const k of ['title','preset','layout'])if(v[k])state.styleForm[k]=v[k];render();toast('추천을 미리보기로 반영했어요. 저장/확정을 눌러야 적용됩니다.');break;
 }
 case'delete-photo':{
  if(!confirm('등록 사진을 상품 목록에서 제거할까요? 원본 보관 파일은 삭제하지 않습니다.'))return;
  await api(`/api/photos/${id}`,{method:'DELETE'});await fetchPhotos();render();toast('사진을 목록에서 제거했어요.');break;
 }
 case'crop-photo':cropModal(id);break;
 case'manual-mask':manualMaskModal(id);break;
 case'crop-submit':{
  const box=state.cropRect;if(!box||box.width<6||box.height<6)throw Error('사진에서 자를 상품 영역을 드래그해 주세요.');
  await post(`/api/photos/${state.cropPhotoId}/crop`,{...box,method:$('#crop-method').value});closeModal();await fetchPhotos();render();toast('원본을 유지하면서 자른 사진을 새로 등록했어요. 누끼 경계를 확인해 주세요.');break;
 }
 case'move-photo':{
  const old=state.photoOrder.indexOf(id),nxt=old+(b.dataset.way==='up'?-1:1);if(old<0||nxt<0||nxt>=state.photoOrder.length)return;
  [state.photoOrder[old],state.photoOrder[nxt]]=[state.photoOrder[nxt],state.photoOrder[old]];render();break;
 }
 case'create-poster':await createPoster();break;
 case'create-draft':await createDraft();break;
 case'copy-draft':await copyDraft();break;
 case'save-draft':await saveDraft();break;
 case'cancel-sale':{
  if(!confirm('판매를 취소하고 판매 수량을 재고로 복구할까요? 이 작업은 기록으로 남습니다.'))return;
  const r=await post(`/api/sales/${id}/cancel`,{});await updateState();render();toast(`판매 취소 완료. 재고 ${r.restored_qty}개 복구`);break;
 }
 default:break;
 }}
document.addEventListener('click',act(handleButton));
$$('.nav-item').forEach(btn=>btn.addEventListener('click',()=>setTab(btn.dataset.tab)));
(async()=>{try{await updateState();await fetchPhotos();render();}catch(e){$('#main').innerHTML=`<div class="notice"><b>서버 연결이 필요해요.</b> ${h(e.message)}</div>`}})();
