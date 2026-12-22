import {manualAnalysis} from "./notes.js";
const $ = selector => document.querySelector(selector);
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));
const money = new Intl.NumberFormat("ko-KR", {maximumFractionDigits: 2});
const number = value => value === null || value === undefined ? "계산 불가" : money.format(Number(value));
const modelNames = {license:"기술이전·신약개발형", manufacturing:"의약품 제조·판매형", mixed:"혼합형", unknown:"미분류"};
const tabs = new Set(["overview", "metrics", "risk", "pbc", "source"]);
let dataset, current, tab;
let financialGroup = "income";
let financialUnit = "억 원";
let trendId = null;
const financialGroups = {
  income: "손익계산서", balance: "재무상태표",
  cash: "현금흐름표", ratios: "주요 비율"
};
const badge = (text, color = "") => `<span class="badge ${color}">${escapeHtml(text)}</span>`;
const download = suffix => `./downloads/${encodeURIComponent(current.id + suffix)}`;
function panel(title, body, action = "") {
  return `<section class="panel"><div class="panelhead"><h2>${title}</h2>${action}</div>${body}</section>`;
}
function renderSignals(signals, detailed = false) {
  if (!signals.length) return '<p class="empty">기준 충족 신호 없음 · 규칙별 평가에서 계산 불가 여부 확인</p>';
  return signals.map(row => `<article class="signal">${badge(row["규칙"], "blue")} ${badge(row["검토우선순위"], "amber")}
    <h3>${escapeHtml(row["검토 신호"])}</h3><p>${escapeHtml(row["근거"])}</p>
    <p class="standard-label">관련 회계기준 · ${escapeHtml(row["관련 기준"])}</p>
    ${detailed ? reviewDetails(row["규칙"]) : standardDetails(row["규칙"])}</article>`).join("");
}
function standardDetails(rule) {
  const keys = dataset.ruleStandards[rule] ?? [];
  if (!keys.length) return "";
  return `<details class="standard-details"><summary>회계기준 요약과 확인할 내용</summary>
    ${keys.map(key => {
      const item = dataset.standards[key];
      return `<div class="standard-item"><h4>${escapeHtml(item.title)}</h4>
        <p>${escapeHtml(item.summary)}</p><p>확인할 내용 · ${escapeHtml(item.check)}</p>
        <a href="${escapeHtml(item.url)}" target="_blank" rel="noopener">IFRS Foundation 기준 안내 ↗</a></div>`;
    }).join("")}
    <p class="small">학습용 요약 · 개별 거래에 적용하기 전 계약과 주석 확인 필요</p></details>`;
}
function formatRawAmount(value) {
  const text = String(value ?? "").trim();
  if (!text) return "미확인";
  const [integer, fraction] = text.replaceAll(",", "").split(".");
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return fraction === undefined ? grouped : `${grouped}.${fraction}`;
}
function reviewDetails(rule) {
  const review = current.auditReviews?.find(item => item.rule === rule);
  if (!review) return '<p class="small">회계 검토 근거 확인 대기</p>';
  const inputRows = review.inputs.map(input => `<tr>
    <th scope="row">${escapeHtml(input.accountName)}<small>${escapeHtml(input.statement)} · ${escapeHtml(input.account === "영업권 제외 무형자산" ? input.accountId : input.matchMethod)}</small></th>
    <td>${input.amounts.map(amount => `<div>${escapeHtml(amount.period)} · ${escapeHtml(formatRawAmount(amount.value))}</div>`).join("")}
    <small>${escapeHtml(input.currency)}</small></td></tr>`).join("");
  const sections = review.sections.map(section => `<article class="review-source">
    <a href="${escapeHtml(section.url)}" target="_blank" rel="noopener">${escapeHtml(section.title)} ↗</a>
    <span class="small"> · ${escapeHtml(section.status)}</span>
    ${section.observation ? `<p>${escapeHtml(section.observation.summary)}</p>
      <span class="small">${escapeHtml(section.observation.status)} · ${escapeHtml(section.observation.reviewedOn)}</span>`
      : '<p class="small">구역 위치 확인 완료 · 내용 해석은 추가 검토 필요</p>'}
    </article>`).join("");
  const evidence = review.evidence.map(item => `<li><strong>${escapeHtml(item["요청자료"])}</strong>
    <p>${escapeHtml(item["검증목적"])}</p>
    <p class="small">검증절차 · ${escapeHtml(item["검증절차"])}</p></li>`).join("");
  const alternatives = review.alternatives.map(item => `<article class="alternative">
    <h5>${escapeHtml(item.explanation)}</h5>
    <p>판별할 자료 · ${escapeHtml(item.evidence)}</p>
    <p>반대 증거 확인 · ${escapeHtml(item.challenge)}</p></article>`).join("");
  return `<details class="audit-review"><summary>회계 검토 근거 · 원본 수치, 주석 및 가설</summary>
    <div class="review-status">${badge(review.sourceStatus, "blue")} ${badge(review.causeStatus, "amber")}</div>
    <section class="review-block"><h4>1. 원본 출처와 공시에서 확인한 내용</h4>
    <p class="small">${review.year}년 · ${escapeHtml(review.scope)} · 접수번호 ${escapeHtml(review.receipt ?? "미확인")}</p>
    <div class="table-scroll"><table class="rows evidence-table"><thead><tr><th>산출 계정</th><th>원본 금액</th></tr></thead>
    <tbody>${inputRows}</tbody></table></div>
    <details class="source-trace"><summary>계산 과정</summary>
      ${Object.entries(current.details).filter(([key]) => ({
        REV: /매출증가율/, INV: /재고|매출증가율/, INT: /무형자산/
      })[rule.split("-")[0]].test(key)).map(([key,v])=>`<p>${escapeHtml(key)} · ${escapeHtml(v)}</p>`).join("")}
      ${rule==="INT-02" ? `<p>전기 산출 근거 · ${escapeHtml(current.intangible["전기 산출 근거"])}</p><p>영업권 제외 당기 잔액 − 전기 잔액 = ${formatRawAmount(current.intangible["증감액(원)"])}원 · 증감액 ÷ 전기 잔액 × 100</p>` : ""}
    </details>
    ${sections || '<p class="empty">관련 주석 확인 대기</p>'}
    <details class="source-trace"><summary>원본 추적 정보</summary>
      ${review.reportUrl ? `<p><a href="${escapeHtml(review.reportUrl)}" target="_blank" rel="noopener">사업보고서 원문 ↗</a></p>` : ""}
      <p><a href="${download("_raw.csv")}" download>산출에 사용한 원본 CSV ↓</a></p>
      <p>CSV SHA-256 · <code>${escapeHtml(review.rawSha256 ?? "미확인")}</code></p>
      ${review.inputs.map(input => `<p>${escapeHtml(input.accountName)} · <code>${escapeHtml(input.accountId)}</code></p>`).join("")}
      ${review.sections.map(section => `<p>${escapeHtml(section.title)} · 확인 ${escapeHtml(section.checkedAt)}
      <br>DART 원문 구간 SHA-256 · <code>${escapeHtml(section.sha256)}</code>
      ${section.observation?.kindSnapshot ? `<br>수동 검토 자료 · <a href="${escapeHtml(section.observation.kindSnapshot.url)}" target="_blank" rel="noopener">KIND 사업보고서 ↗</a>
      · ${escapeHtml(section.observation.kindSnapshot.filename)}
      <br>KIND 전체 HTML SHA-256 · <code>${escapeHtml(section.observation.kindSnapshot.sha256)}</code>` : ""}</p>`).join("")}
    </details></section>
    <section class="review-block"><h4>2. 회계기준상 쟁점</h4>
      <p>${escapeHtml(review.issue)}</p>${standardDetails(rule)}</section>
    <section class="review-block"><h4>3. 추가 확인할 증빙</h4>
      <ul class="review-evidence">${evidence || "<li>거래별 증빙 요청사항 확인 필요</li>"}</ul></section>
    <section class="review-block"><h4>4. 가능한 원인 · 검증 전 가설</h4>
      <p class="small">실제 원인은 별도 확인 필요. 증빙 대사 시 지지 증거와 반대 증거 모두 검토</p>
      ${alternatives}</section>
    </details>`;
}
const fixed = value => value == null ? "계산 불가" :
  value.toLocaleString("ko-KR", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const signed = (value, unit = "") => value == null ? "계산 불가" :
  (value > 0 ? "+" : "") + fixed(value) + unit;
const delta = (a, b) => a == null || b == null ? null : b - a;
const growth = (a, b) => a > 0 && b != null ? (b - a) * 100 / a : null;
const tone = value => value == null || value === 0 ? "" : value > 0 ? "up" : "down";

function sparkline(periods, key, unit) {
  const values = periods.map(p => p.values[key]);
  if (values.some(v => v == null) || values.length < 2) return "";
  const low = Math.min(...values), range = Math.max(...values) - low;
  const points = values.map((v, i) => [5 + 94*i/(values.length-1), range ? 37-(v-low)*29/range : 22]);
  const label = periods.map((p, i) => p.year+"년 "+fixed(values[i])+unit).join(", ");
  return `<svg class="spark" role="img" aria-label="${label}" viewBox="0 0 104 48">
    <title>${label}</title><polygon points="5,45 ${points.join(" ")} 99,45" fill="#eaf2ff"/>
    <polyline points="${points.join(" ")}" fill="none" stroke="currentColor" stroke-width="2.5"/>
    ${points.map(([x,y],i) => `<circle cx="${x}" cy="${y}" r="3.4" fill="${i===points.length-1?"currentColor":"white"}" stroke="currentColor" stroke-width="2"/>`).join("")}
    </svg>`;
}

function kpi(label, unit) {
  const key = label+"("+unit+")";
  const periods = current.financials.ratios;
  const value = current.metrics[key], prior = periods.at(-2).values[key];
  const change = unit === "%" ? delta(prior, value) : growth(prior, value);
  return `<article class="kpi"><h2>${label}</h2>
    <div class="kpi-value">${fixed(value)}<small>${value == null ? "" : unit}</small></div>
    <div class="kpi-note">전년 대비 <strong class="${tone(change)}">${signed(change,unit==="%" ? "%p" : "%")}</strong></div>
    ${sparkline(periods, key, unit)}</article>`;
}

function comparison() {
  const m = current.metrics, prev = current.financials.ratios.at(-2).values;
  const s = current.intangible;
  const won = v => v == null ? null : v / 1e8;
  const rows = [
    ["매출액",prev["매출액(억 원)"],m["매출액(억 원)"]],
    ["영업이익",prev["영업이익(억 원)"],m["영업이익(억 원)"]],
    ["재고자산",...current.inventoryWon.map(won)],
    ["재고자산회전율",m["전기재고자산회전율(회)"],m["재고자산회전율(회)"],"회"],
    ["영업권 제외 무형자산",won(s["전기 영업권 제외 무형자산(원)"]),won(s["당기 영업권 제외 무형자산(원)"])]
  ];
  if (current.notes) rows.push(["개발비",...current.notes.periods.map(p => p.development.기말 / 1e5)]);
  const max = Math.max(1,...rows.map(([,a,b]) => Math.abs(growth(a,b) ?? 0)));
  const body = rows.map(([name,a,b,unit=""]) => {
    const diff = delta(a,b), rate = growth(a,b);
    return `<tr><th scope="row">${name}${name==="개발비" ? badge("수동 주석") : ""}</th>
      <td>${a==null?"계산 불가":fixed(a)+unit}</td><td><strong>${b==null?"계산 불가":fixed(b)+unit}</strong></td>
      <td class="${tone(diff)}">${signed(diff,unit)}</td>
      <td class="${tone(rate)}"><div class="growth">${rate == null ? "" : `<span class="track"><i style="width:${Math.abs(rate)*100/max}%"></i></span>`}
      <b>${signed(rate,"%")}</b></div></td></tr>`;
  }).join("");
  return panel("주요 재무지표 변화", `<div class="table-scroll"><table class="rows comparison">
    <thead><tr><th>항목</th><th>${current.year-1}년</th><th>${current.year}년</th><th>증감</th><th>증감률</th></tr></thead>
    <tbody>${body}</tbody></table></div>
    <details class="source-trace"><summary>계산 근거와 표시 단위</summary>
    <p>증감률은 전기 양수 기준. 금액은 원 단위 계산 후 억 원으로 표시. 막대 길이는 증감률의 절댓값 기준.
    ${current.notes ? "개발비는 주석 14의 천 원 단위 자료이며 무형자산에 포함." : ""} 작은 그래프는 사업보고서의 3개 연도 추이</p>
    ${Object.entries(current.details).map(([k,v])=>`<p>${escapeHtml(k)} · ${escapeHtml(v)}</p>`).join("")}</details>`,
    '<span class="small">단위 · 억 원, 회, %</span>');
}

function overview() {
  const notes = current.notes;
  const focusRows = current.focus.map(row => `<tr><td>${escapeHtml(row["검토항목"])}</td>
    <td>${escapeHtml(row["계산상태"])}</td><td>${escapeHtml(row["검증목적"])}</td></tr>`).join("");
  const files = [["raw","공시 원본"],["metrics","재무지표"],["focus","검토항목"],["rule_evaluations","규칙 평가"],
    ["risk","검토 신호"],["pbc","확인자료"],["intangible_screen","무형자산 분석"],["intangible_pbc","무형자산 확인자료"]];
  return `<div class="kpis">${kpi("매출액","억 원")}${kpi("영업이익","억 원")}${kpi("영업이익률","%")}</div>
    ${panel("사업 개요", `<p class="business-summary">${escapeHtml(current.business.summary)}</p>`,
      `<a class="link-button" href="${escapeHtml(current.business.sourceUrl)}" target="_blank" rel="noopener">${escapeHtml(current.business.sourceLabel)} ↗</a>`)}
    ${comparison()}
    ${panel("핵심 회계 검토사항",renderSignals(current.risk.slice(0,2))+
      `<details class="source-trace"><summary>사업모델별 검토항목</summary>
      <div class="table-scroll"><table class="rows"><thead><tr><th>검토항목</th><th>계산 상태</th><th>검증 목적</th></tr></thead><tbody>${focusRows}</tbody></table></div></details>`,
      `<button class="link-button" data-go="risk">회계 검토 전체 보기 →</button>`)}
    ${notes ? manualAnalysis(current, {panel, fixed, signed, escapeHtml, download}) : ""}
    ${panel("공시 및 분석 자료",`<div class="downloads">
      ${current.sourceUrl ? `<a href="${escapeHtml(current.sourceUrl)}" target="_blank" rel="noopener">공시 원문 ↗</a>` : ""}
      <a href="${download("_report.md")}" download>보고서 MD ↓</a>
      ${files.map(([suffix,name])=>`<a href="${download("_"+suffix+".csv")}" download>${name} CSV ↓</a>`).join("")}</div>
      <details class="source-trace"><summary>데이터 검증 현황 및 출처</summary>
      <p>접수번호 ${escapeHtml(current.receipt ?? "미확인")} · 저장 자료 재계산 ${escapeHtml(dataset.builtAt)}</p>
      <p>원본 CSV SHA-256 · <code>${escapeHtml(current.rawSha256)}</code></p>
      <p>검토 규칙 ${current.evaluations.length}개 · 기준 충족 ${current.risk.length}개 · 자동 확인자료 ${current.pbc.length}건 · 최신 정정공시 여부 미확인</p></details>`)}
    <p class="notice">추가 검토 신호는 학습용 기준에 따른 선별 결과. 계약조건과 주석, 관련 증빙 확인 후 판단 필요</p>`;
}

function statementValue(value, unit, rowUnit) {
  if (value == null) return "미확인";
  if (rowUnit === "원/주") return number(value) + " 원/주";
  if (unit === "원" && /^-?\d+$/.test(value)) {
    return new Intl.NumberFormat("ko-KR").format(BigInt(value));
  }
  return number(Number(value) / (unit === "원" ? 1 : unit === "천 원" ? 1000 : 1e8));
}
function trendChart(row, years) {
  const divisor = row.unit === "원/주" || financialUnit === "원" ? 1 : financialUnit === "천 원" ? 1000 : 1e8;
  const unit = row.unit === "원/주" ? "원/주" : financialUnit;
  const values = years.map(year => row.values[year] == null
    ? null : Number(row.values[year]) / divisor);
  const available = values.filter(value => value !== null);
  if (!available.length) return '<p class="empty">그래프에 표시할 금액 없음</p>';
  const high = Math.max(0, ...available) || 1;
  const low = Math.min(0, ...available);
  const y = value => 32 + (high - value) / (high - low) * 110;
  const baseline = y(0);
  const bars = values.map((value, index) => {
    const x = 145 + index * 240;
    const year = years[index];
    if (value === null) {
      return `<text x="${x}" y="100" text-anchor="middle">미확인</text>
        <text x="${x}" y="175" text-anchor="middle">${year}</text>`;
    }
    const top = value >= 0 ? y(value) : baseline;
    const height = Math.abs(y(value) - baseline);
    return `<rect x="${x - 35}" y="${top}" width="70" height="${height}"
      rx="3" fill="${value < 0 ? "#c28565" : "#668ed0"}"></rect>
      <text x="${x}" y="${value >= 0 ? top - 8 : top + height + 15}" text-anchor="middle">${number(value)}</text>
      <text x="${x}" y="175" text-anchor="middle">${year}</text>`;
  }).join("");
  return `<div class="financial-chart"><p class="small">${escapeHtml(row.name)} · ${unit}</p>
    <svg viewBox="0 0 780 190" role="img" aria-label="${escapeHtml(row.name)} 연도별 추이">
    <line x1="45" y1="${baseline}" x2="735" y2="${baseline}" stroke="#d4dce8"></line>${bars}</svg></div>`;
}
function ratioTable() {
  const metadata = new Set(["기업", "사업연도", "재무제표기준", "매출액(억 원)", "영업이익(억 원)"]);
  const rows = Object.keys(current.metrics).filter(key => !metadata.has(key)).map(key => {
    const cells = current.financials.ratios.map(period => {
      const value = period.values[key];
      return `<td class="value">${value == null ? "계산 불가" : number(value)}</td>`;
    }).join("");
    return `<tr><th scope="row">${escapeHtml(key)}</th>${cells}</tr>`;
  }).join("");
  return panel("주요 비율", `<div class="table-scroll"><table class="rows financial-table">
    <thead><tr><th>항목</th>${current.financials.years.map(year => `<th>${year}</th>`).join("")}</tr></thead>
    <tbody>${rows}</tbody></table></div>
    <details class="source-trace"><summary>영업권 제외 무형자산 비중 산출 근거</summary>
      ${current.financials.ratios.map(period =>
        `<p>${period.year}년 · ${escapeHtml(period.details["영업권 제외 무형자산 비중(%)"])}</p>`).join("")}
    </details>
    <p class="rule-note">연도별로 저장된 비교금액을 사용해 계산하며 전기·전전기 잔액 부족 시 해당 비율은 계산 불가로 표시</p>`);
}
function metrics() {
  const controls = `<div class="financial-controls">${Object.entries(financialGroups).map(([key, label]) =>
    `<button class="chip ${financialGroup === key ? "active" : ""}"
    data-financial-group="${key}" aria-pressed="${financialGroup === key}">${label}</button>`).join("")}</div>`;
  if (financialGroup === "ratios") return controls + ratioTable();
  const statement = current.financials.groups[financialGroup];
  const headlineIds = {
    income: ["ifrs-full_Revenue", "ifrs-full_CostOfSales", "ifrs-full_GrossProfit",
      "dart_OperatingIncomeLoss", "ifrs-full_ProfitLossBeforeTax", "ifrs-full_ProfitLoss",
      "ifrs-full_OtherComprehensiveIncome", "ifrs-full_ComprehensiveIncome"],
    balance: ["ifrs-full_Assets", "ifrs-full_CurrentAssets", "ifrs-full_NoncurrentAssets",
      "ifrs-full_Liabilities", "ifrs-full_CurrentLiabilities", "ifrs-full_NoncurrentLiabilities",
      "ifrs-full_Equity"],
    cash: ["ifrs-full_CashFlowsFromUsedInOperatingActivities",
      "ifrs-full_CashFlowsFromUsedInInvestingActivities",
      "ifrs-full_CashFlowsFromUsedInFinancingActivities",
      "dart_CashAndCashEquivalentsAtBeginningOfPeriodCf",
      "dart_CashAndCashEquivalentsAtEndOfPeriodCf"]
  }[financialGroup];
  const rank = row => {
    const position = headlineIds.indexOf(row.accountId);
    return position < 0 ? headlineIds.length : position;
  };
  const rows = statement.rows.map(row => /^ifrs(?:-full)?_IntangibleAssetsAndGoodwill$/.test(row.accountId)
    ? {...row, name: row.name + " (영업권 포함 본표)"} : row).sort((first, second) => rank(first) - rank(second));
  if (!rows.length) return controls + panel(financialGroups[financialGroup], '<p class="empty">저장된 계정 없음</p>');
  const primaryIds = {income: "ifrs-full_Revenue", balance: "ifrs-full_Assets",
    cash: "ifrs-full_CashFlowsFromUsedInOperatingActivities"};
  const selected = rows.find(row => row.id === trendId) ??
    rows.find(row => row.accountId === primaryIds[financialGroup]) ?? rows[0];
  trendId = selected.id;
  const years = current.financials.years;
  const tableRows = rows.map(row => `<tr class="${selected.id === row.id ? "selected-metric" : ""}">
    <th scope="row"><button class="metric-choice" data-financial-metric="${row.id}">${escapeHtml(row.name)}</button></th>
    ${years.map(year => `<td class="value">${statementValue(row.values[year], financialUnit, row.unit)}</td>`).join("")}</tr>`).join("");
  return controls + panel(financialGroups[financialGroup],
    `${trendChart(selected, years)}<div class="table-scroll"><table class="rows financial-table">
    <caption>${escapeHtml(current.name)} · ${financialGroups[financialGroup]} · ${financialUnit} (주당이익은 원/주)</caption>
    <thead><tr><th>항목</th>${years.map(year => `<th>${year}${financialGroup === "balance" ? "년 말" : "년"}</th>`).join("")}</tr></thead>
    <tbody>${tableRows}</tbody></table></div>
    <p class="rule-note">${current.year}년 보고서의 당기·전기·전전기 비교표시 금액 · 본표 유형 ${statement.statement}
    <br>주요 합계항목 우선 표시 · 계정명 선택 시 그래프 변경 · 미확인과 0 구분 · 기간별 연결 범위와 재작성 여부는 공시 원문에서 확인</p>
    <div class="downloads">${current.sourceUrl ? `<a href="${escapeHtml(current.sourceUrl)}" target="_blank" rel="noopener">공시 원문 ↗</a>` : ""}
    <a href="${download("_raw.csv")}" download>원본 CSV ↓</a>
    <a href="${download("_metrics.csv")}" download>계산 지표 CSV ↓</a></div>`,
    `<label class="small">표 단위 <select id="financialUnit"><option value="억 원" ${financialUnit === "억 원" ? "selected" : ""}>억 원</option>
    <option value="천 원" ${financialUnit === "천 원" ? "selected" : ""}>천 원</option>
    <option value="원" ${financialUnit === "원" ? "selected" : ""}>원</option></select></label>`);
}
function evaluationTable() {
  const rows = current.evaluations.map(row => {
    const status = row["평가 상태"];
    const tone = status === "기준 충족" ? "amber" : status === "계산 불가" ? "blue" : "";
    return `<tr><th scope="row">${escapeHtml(row["규칙"])}</th>
      <td>${escapeHtml(row["평가 항목"])}</td>
      <td class="value">${escapeHtml(row["실제 계산값"])}</td>
      <td>${escapeHtml(row["탐지 임계값"])}</td>
      <td>${badge(status, tone)}</td>
      <td>${escapeHtml(row["계산 불가 사유"] || "—")}</td></tr>`;
  }).join("");
  return panel("규칙별 평가 결과", `<div class="table-scroll"><table class="rows evaluations">
    <thead><tr><th>검토 규칙</th><th>평가 항목</th><th>실제 계산값</th><th>검토 기준</th>
    <th>평가 상태</th><th>계산 불가 사유</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="rule-note">기준 충족 시 추가 검토 신호와 확인자료 추천에 반영. 기준 충족은 오류 확정, 미충족은 정상 판정을 의미하지 않음. 계산 불가 시 판단 보류</p>`,
    `<a class="link-button" href="${download("_rule_evaluations.csv")}" download>평가 결과 CSV ↓</a>`);
}
function risk() {
  const s = current.intangible;
  const amount = value => value == null ? "계산 불가" : number(value / 1e8) + "억 원";
  const percent = value => value == null ? "계산 불가" : number(value) + "%";
  const counts = ["전체 규칙","기준 충족","기준 미충족","계산 불가"].map((label,i)=>{
    const count = current.evaluations.filter(r=>!i || r["평가 상태"]===label).length;
    return `<div>${label} <strong>${count}</strong></div>`;
  }).join("");
  return `<div class="summary-counts">${counts}</div>${evaluationTable()}<div class="grid2">${panel("추가 검토 신호", renderSignals(current.risk, true),
      `<a class="link-button" href="${download("_audit_review.json")}" download>검토 근거 저장 ↓</a>`)}
    ${panel("영업권 제외 무형자산 분석 (INT-01·INT-02)", `<table class="rows"><tbody>
    <tr><td>당기 잔액</td><td class="value">${amount(s["당기 영업권 제외 무형자산(원)"])}</td></tr>
    <tr><td>전기 잔액</td><td class="value">${amount(s["전기 영업권 제외 무형자산(원)"])}</td></tr>
    <tr><td>증감액</td><td class="value">${amount(s["증감액(원)"])}</td></tr>
    <tr><td>증감률</td><td class="value">${percent(s["증감률(%)"])}</td></tr>
    <tr><td>영업권 제외 무형자산 비중</td><td class="value">${percent(s["총자산대비비중(%)"])}</td></tr>
    </tbody></table>
    <details class="source-trace"><summary>산출 근거와 검토 기준</summary><p class="rule-note">당기 산출 근거 · ${escapeHtml(s["당기 산출 근거"])}</p>
    <p class="rule-note">전기 산출 근거 · ${escapeHtml(s["전기 산출 근거"])}</p>
    <p class="rule-note">INT-01은 총자산 대비 영업권 제외 무형자산 비중 15% 이상일 때 발생.
    전기 잔액이 0원이면 증감률 계산 불가.
    INT-02는 증가액 100억 원 이상, 증가율 5% 이상을 모두 충족할 때 발생. 취득·내부개발·사업결합 등 증가 원인 별도 확인</p></details>`)}</div>`;
}
const teams = {
  REV: ["매출액", "영업·법무·회계"],
  INV: ["재고자산", "구매·생산·물류·회계"],
  INT: ["영업권 제외 무형자산", "연구개발·회계·기획"]
};
function pbc() {
  return panel("결산 확인자료", `<p class="small">기준을 충족한 규칙과 사업모델에 따른 자동 추천(PBC). 관련 부서는 일반적인 조직 예시이며 실제 업무분장과 자료 보유 여부는 별도 확인 필요</p>
    <details><summary>계정별 증빙 예시</summary><p>매출액 · 계약서, 출하내역, 수행의무 이행자료</p>
    <p>재고자산 · 재고명세서, 수불부, LOT별 유효기간, 판매실적, 재고평가충당금 산정자료</p>
    <p>개발비 · 프로젝트별 원가대장, 자산화 승인자료, 임상 진행 현황, 손상검토서, 사업계획</p>
    <p>무형자산 · 취득·처분·상각·손상 증감명세서</p></details>
    <div id="pbcList"></div>`, '<input id="pbcSearch" class="search" type="search" placeholder="계정·규칙·자료 검색" aria-label="확인자료 검색">');
}
function filterPbc(query = "") {
  const rows = current.pbc.map(row => {
    const [account,team] = teams[row["규칙"].split("-")[0]];
    const target = row["요청자료"]?.startsWith("개발비") ? "개발비" : account;
    return {...row,account:target,team};
  });
  const manual = current.notes ? [
    {account:"재고자산",team:teams.INV[1],규칙:"주석 8",검증목적:"재고 증가와 순실현가능가치 검토",
      "관련 기준":"K-IFRS 제1002호",요청자료:"재고명세서, 수불부, LOT별 유효기간, 판매실적, 재고평가충당금 산정자료",
      검증절차:"판매단가와 기말 수량 대사, 평가충당금 재계산 및 전기 매출원가 차이 확인"},
    {account:"개발비",team:"연구개발·인허가·회계",규칙:"주석 14",검증목적:"자산화 요건과 손상 인식 근거 검토",
      "관련 기준":"K-IFRS 제1038호·제1036호",요청자료:"프로젝트별 원가대장, 자산화 승인자료, 임상 진행 현황, 손상검토서, 사업계획",
      검증절차:"원가 발생일과 승인일 대조, 임상 일정 변경 전후 회수가능액 및 손상차손 검증"}
  ] : [];
  const table = (items,title) => {
    const selected = items.filter(r => Object.values(r).join(" ").toLowerCase().includes(query.trim().toLowerCase()));
    return `<h3>${title} · ${selected.length}건</h3>${selected.length ? `<div class="table-scroll"><table class="rows pbc-table">
      <thead><tr><th>검토 계정</th><th>회계 검토 목적</th><th>관련 회계기준</th><th>추가 확인자료</th><th>검증절차</th><th>관련 부서 예시</th></tr></thead>
      <tbody>${selected.map(row=>`<tr><th>${row.account}<br>${badge(row["규칙"],"blue")}</th>
        <td>${escapeHtml(row["검증목적"])}</td><td>${escapeHtml(row["관련 기준"])}</td>
        <td>${escapeHtml(row["요청자료"])}${row["추천유형"] ? `<details><summary>적용조건</summary>
        ${escapeHtml(row["추천유형"])} · ${escapeHtml(row["적용조건"])}<br>감사주장 · ${escapeHtml(row["감사주장"])}</details>` : ""}</td>
        <td>${escapeHtml(row["검증절차"])}</td><td>${row.team}</td></tr>`).join("")}</tbody></table></div>` :
      '<p class="empty">해당 확인자료 없음</p>'}`;
  };
  $("#pbcList").innerHTML = table(rows,"자동 규칙 추천") +
    `<a class="link-button" href="${download("_pbc.csv")}" download>자동 추천 확인자료 CSV ↓</a>` +
    (manual.length ? table(manual,"수동 주석 검토 추가 자료") : "");
}

function source() {
  return panel("분석 방법론", `<p>기업명·사업연도·사업모델 지정 → OpenDART 조회 → 표준계정 매핑 및 금액 검증 → 전기 대비 변동 분석 → 규칙 평가 → 확인자료 및 보고서 생성</p>
    <p>연결재무제표 우선 적용. 연결 자료 미제공 시 별도 기준 표시. 기업별 사업모델은 분석 설정값</p>
    <details><summary>계정 선택과 계산 방식</summary><p>영업권 제외 무형자산 계정 우선 적용. 합산 계정만 표시된 경우 동일 공시·기간·연결 범위의 주석에서 수동 확인한 영업권 장부금액 차감. 중복·불일치·필수 금액 누락 시 계산 불가. 공시상 0원은 그대로 유지</p>
    <p>재고자산회전율은 매출원가 ÷ 기초·기말 평균재고. 증감률은 증감액 ÷ 전기 금액 × 100. 전기 금액이 0 이하이면 증가율 계산 불가</p></details>
    <p class="small">공개 공시 기반 검토 지원. 주석 해석은 별도 수동 검토이며 실제 회계처리 판단에는 추가 증빙 필요</p>`) + panel("학습용 검토 기준", `<div class="table-scroll"><table class="rows"><thead><tr><th>규칙</th><th>학습용 탐지 조건</th></tr></thead><tbody>
    <tr><td>REV-01</td><td>매출 증가율 50% 이상</td></tr>
    <tr><td>INV-01</td><td>재고 증가율이 매출 증가율보다 15%p 이상 높음</td></tr>
    <tr><td>INV-02</td><td>재고회전율 전년 대비 5% 이상 하락</td></tr>
    <tr><td>INT-01</td><td>총자산 대비 영업권 제외 무형자산 비중 15% 이상</td></tr>
    <tr><td>INT-02</td><td>영업권 제외 무형자산 증가액 100억 원 이상이며 증가율 5% 이상</td></tr></tbody></table></div>
    <p class="rule-note">학습용 선별 기준으로, 회계·감사기준의 공식 위험 판정 임계값이 아님. 개별 거래의 계약조건과 주석 확인 필요</p>`);
}
function render() {
  const [encodedId, view] = location.hash.slice(1).split("/");
  let id;
  try {
    id = decodeURIComponent(encodedId);
  } catch {
    id = "";
  }
  current = dataset.companies.find(company => company.id === id) ??
    dataset.companies.find(company => company.name === "대웅제약") ?? dataset.companies[0];
  tab = tabs.has(view) ? view : "overview";
  document.title = `${current.name} · BioAuditAnalyzer 2.1`;
  $("#companyName").textContent = current.name;
  $("#scope").textContent = `${current.year}년 · ${current.scope === "CFS" ? "연결" : "별도"}재무제표`;
  $("#model").textContent = modelNames[current.model];
  $("#reportDownload").href = download("_report.md");
  $("#riskCount").textContent = current.risk.length;
  $("#companies").innerHTML = dataset.companies.map(company => `<button class="company ${company.id === current.id ? "active" : ""}"
    data-company="${escapeHtml(company.id)}" ${company.id === current.id ? 'aria-current="true"' : ""}>
    <svg width="19" height="19" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" aria-hidden="true"><path d="M1 18h18M3 18V3h9v15m0-11h5v11M6 6h3M6 9h3M6 12h3m-2 6v-3h2v3"/></svg><span><strong>${escapeHtml(company.name)}</strong>
    <small>${company.year} · ${company.scope === "CFS" ? "연결" : "별도"}</small></span></button>`).join("");
  document.querySelectorAll("[data-tab]").forEach(button => {
    if (button.dataset.tab === tab) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  $("#content").innerHTML = ({overview, metrics, risk, pbc, source})[tab]();
  if (tab === "metrics" && $("#financialUnit")) {
    $("#financialUnit").addEventListener("change", event => {
      financialUnit = event.target.value;
      render();
    });
  }
  if (tab === "pbc") {
    filterPbc();
    $("#pbcSearch").addEventListener("input", event => filterPbc(event.target.value));
  }
}
document.addEventListener("click", event => {
  const company = event.target.closest("[data-company]");
  const destination = event.target.closest("[data-tab], [data-go]");
  const group = event.target.closest("[data-financial-group]");
  const metric = event.target.closest("[data-financial-metric]");
  if (group) {
    financialGroup = group.dataset.financialGroup;
    trendId = null;
    render();
  } else if (metric) {
    trendId = metric.dataset.financialMetric;
    render();
  } else if (company) {
    trendId = null;
    location.hash = `${company.dataset.company}/${tab}`;
  } else if (destination) {
    location.hash = `${current.id}/${destination.dataset.tab ?? destination.dataset.go}`;
    if (destination.dataset.go) window.scrollTo(0, 0);
  }
});
try {
  const response = await fetch("./data.json");
  if (!response.ok) throw Error("load");
  dataset = await response.json();
  if (!dataset.companies?.length) throw Error("empty");
  $("#companyCount").textContent = dataset.companies.length;
  $("#loading").hidden = true;
  $("#workspace").hidden = false;
  window.addEventListener("hashchange", render);
  render();
} catch {
  $("#loading").textContent = "분석 자료 불러오기 실패 · 잠시 후 새로고침 필요";
}
