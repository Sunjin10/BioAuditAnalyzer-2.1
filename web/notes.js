// 첨부 KIND 원문과 대사한 수동 주석 자료. 화면 금액은 천 원을 억 원으로 환산
function waterfall(values, fixed, signed) {
  const keys = ["기초", "취득", "상각", "손상", "기말"];
  let balance = 0;
  const points = keys.map((label,i) => {
    const total = i === 0 || i === keys.length-1;
    const start = total ? 0 : balance;
    balance = start + values[label];
    return {label,total,start,end:balance,amount:values[label]};
  });
  const max = Math.max(...points.map(p=>p.end));
  const y = v => 165-130*v/max;
  return `<div class="table-scroll"><svg class="waterfall" viewBox="0 0 500 201" role="img" aria-label="개발비 기초부터 기말까지의 변동, 억 원">
    <path d="M5 165H495" stroke="#c8d4e1"/>
    ${points.map(({label,total,start,end,amount}, i)=>{
      const x = 50 + i*100, top = y(Math.max(start,end));
      return `<g><rect x="${x-27}" y="${top}" width="54" height="${Math.abs(y(start)-y(end))}"
        fill="${total?"#234b80":amount>0?"#407acf":"#bc7921"}"/>
        ${i===4?"":`<path d="M${x+27} ${y(end)}h46" stroke="#74849c" stroke-dasharray="4 3"/>`}
        <text x="${x}" y="${top-9}">${total ? fixed(amount/1e5) : signed(amount/1e5)}</text>
        <text x="${x}" y="189">${label}</text></g>`;
    }).join("")}</svg>
    <table class="rows bridge"><thead><tr>${keys.map(k=>`<th>${k}</th>`).join("")}</tr></thead>
    <tbody><tr>${points.map(p=>`<td>${p.total?fixed(p.amount/1e5):signed(p.amount/1e5)}</td>`).join("")}</tr></tbody></table></div>`;
}

export function manualAnalysis(company, {panel, fixed, signed, escapeHtml, download}) {
  const {periods,changes,trial,source} = company.notes;
  const [prev, now] = periods;
  const total = now.inventory-prev.inventory;
  const main = changes.filter(c=>["상품","원재료"].includes(c.name)).reduce((a,c)=>a+c.delta,0);
  const inv = company.inventoryWon;
  const asset = company.intangible;
  const signedWon = n => n.toLocaleString("ko-KR", {signDisplay:"exceptZero"})+"원";
  const gap = (thousand, won) => signedWon(thousand*1000-won);
  const bars = [...changes].sort((a,b)=>b.delta-a.delta).map(({name,delta})=>{
    const pct = 100*delta/total;
    return `<div class="contribution"><span>${escapeHtml(name)}</span><span class="track"><i style="width:${pct}%"></i></span><b>${fixed(pct)}%</b></div>`;
  }).join("");
  const body = `<p class="small">KIND 연결 주석 8·14 수동 검토 · 자동 규칙 평가와 별도 구분</p>
  <div class="manual-grid">
    <section><h3>재고 증가 기여도</h3>
    <p>재고자산 <b>${fixed(total/1e5)}억 원 증가</b> · ${fixed(company.metrics["재고증가율(%)"])}%</p>
    ${bars}
    <p>상품·원재료 합산 기여도 <b>${fixed(main*100/total)}%</b></p>
    <p>회전율 ${fixed(company.metrics["전기재고자산회전율(회)"])}회 → ${fixed(company.metrics["재고자산회전율(회)"])}회<br>
    평가충당금 비율 ${fixed(prev.allowanceRate)}% → ${fixed(now.allowanceRate)}%</p>
    <details><summary>재고자산 검토 · K-IFRS 제1002호</summary>
    <p>증가 원인은 미확인. 조달 및 출하 일정 변화는 검증 전 가설. 장기체화와 판매 가능성, 유효기간 및 순실현가능가치, 재고평가충당금 적정성 검토</p></details></section>
    <section><h3>개발비 변동 <small>억 원</small></h3>
    <p>개발비 <b>${fixed((now.development.기말-now.development.기초)/1e5)}억 원 순증가</b></p>
    ${waterfall(now.development,fixed,signed)}
    <p class="small">주석 천 원 단위로 계산 후 항목별 반올림. 표시액 합계와 기말잔액 간 반올림 차이 가능</p>
    <details><summary>개발비 검토 · K-IFRS 제1038호·제1036호</summary>
    <p>프로젝트별 원가 집계, 자산화 요건 충족일과 임상·허가 일정 대조. 미래현금흐름과 회수가능액 산정, 손상검사 및 회계처리 검토</p></details></section>
  </div>
  <div class="finding"><h3>엔블로 중국 2제 병용 임상 3상 · ${escapeHtml(trial.id)}</h3>
    <p>총장부금액 ${fixed(trial.gross/1e5)}억 원 − 손상차손 <b>${fixed(trial.loss/1e5)}억 원</b> = 순장부금액 ${fixed(trial.net/1e5)}억 원</p>
    <p>공시상 손상 사유 · ${escapeHtml(trial.reason)}. 공시 당시 발매 목표와 실제 출시 여부 구분</p></div>
  <h3>데이터 검증 현황</h3>
  <div class="table-scroll"><table class="rows checks"><thead><tr><th>대사 항목</th><th>${prev.year}년</th><th>${now.year}년</th><th>검토 결과</th></tr></thead>
  <tbody>
    <tr><th>재고자산 · 주석 − 본표</th><td>${gap(prev.inventory,inv[0])}</td><td>${gap(now.inventory,inv[1])}</td><td>천 원 반올림 일치</td></tr>
    <tr><th>무형자산·영업권 · 주석 − 본표</th><td>${gap(prev.intangibles,asset["전기합계(원)"])}</td><td>${gap(now.intangibles,asset["당기합계(원)"])}</td><td>천 원 반올림 일치</td></tr>
    <tr><th>개발비 · 프로젝트 합계 − 변동표</th>${periods.map(p=>`<td>${p.projectGap.toLocaleString("ko-KR",{signDisplay:"exceptZero"})}천 원</td>`).join("")}<td>차이 원인 미확인</td></tr>
    <tr><th>재고자산 비용 인식액 − 매출원가</th><td>${signed(prev.costGapWon/1e8)}억 원</td><td>${signedWon(now.costGapWon)}</td><td>전기 차이 원인 미확인</td></tr>
  </tbody></table></div>
  <p class="small">최신 정정공시 여부 미확인 · 표별 차이와 분석 가설은 상세 사례 참조</p>
  <div class="downloads"><a href="${escapeHtml(source)}" target="_blank" rel="noopener">KIND 원문 ↗</a>
  ${[["inventory","재고 구성"],["intangibles","무형자산 변동"],["development","프로젝트별 개발비"]].map(([id,label])=>`<a href="${download("_"+id+"_notes.csv")}" download>${label} CSV ↓</a>`).join("")}</div>`;
  return panel("수동 주석 분석",body,`<a class="link-button" href="${escapeHtml(company.manualCase)}">상세 분석 사례 →</a>`);
}
