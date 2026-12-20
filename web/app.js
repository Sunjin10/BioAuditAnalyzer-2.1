const $ = selector => document.querySelector(selector);
const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[char]));
const money = new Intl.NumberFormat("ko-KR", {maximumFractionDigits: 2});
const number = value => value === null || value === undefined ? "계산 불가" : money.format(Number(value));
const modelNames = {license:"기술이전·신약개발형", manufacturing:"의약품 제조·판매형", mixed:"혼합형", unknown:"미분류"};
const modelNotes = {license:"라이선스 수익과 연구개발 관련 검토항목", manufacturing:"재고자산과 제조·판매 관련 검토항목", mixed:"수익인식·재고·무형자산 관련 검토항목"};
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
  if (!review) return '<p class="small">감사 검토 근거 확인 대기</p>';
  const inputRows = review.inputs.map(input => `<tr>
    <th scope="row">${escapeHtml(input.accountName)}<small>${escapeHtml(input.statement)} · ${escapeHtml(input.matchMethod)}</small></th>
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
  return `<details class="audit-review"><summary>공시·주석과 연결한 감사 검토 근거</summary>
    <div class="review-status">${badge(review.sourceStatus, "blue")} ${badge(review.causeStatus, "amber")}</div>
    <section class="review-block"><h4>1. 원본 출처와 공시에서 확인한 내용</h4>
    <p class="small">${review.year}년 · ${escapeHtml(review.scope)} · 접수번호 ${escapeHtml(review.receipt ?? "미확인")}</p>
    <div class="table-scroll"><table class="rows evidence-table"><thead><tr><th>산출 계정</th><th>원본 금액</th></tr></thead>
    <tbody>${inputRows}</tbody></table></div>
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
    <section class="review-block"><h4>4. 가능한 대안적 설명 · 가설</h4>
      <p class="small">아래 설명은 원인에 대한 가설로, 자료 대사를 통해 지지 증거와 반대 증거를 함께 확인</p>
      ${alternatives}</section>
    </details>`;
}
function kpi(label, key, unit, note) {
  return `<article class="kpi"><div class="kpi-label">${label}</div>
    <div class="kpi-value">${number(current.metrics[key])}<small>${current.metrics[key] == null ? "" : unit}</small></div>
    <p class="kpi-note">${note}</p></article>`;
}
function overview() {
  const m = current.metrics;
  const growth = ["매출증가율(%)", "재고증가율(%)"];
  const valid = growth.map(key => Math.abs(m[key] ?? 0));
  const max = Math.max(1, ...valid);
  const bars = growth.map(key => `<div class="bar-row"><div class="bar-label">
    <span>${escapeHtml(key.replace("(%)", ""))}</span><strong>${number(m[key])}${m[key] == null ? "" : "%"}</strong></div>
    <div class="bar-track"><div class="bar-fill" style="width:${Math.abs(m[key] ?? 0)/max*100}%"></div></div></div>`).join("");
  const focusRows = current.focus.slice(0, 4).map(row => `<tr><td>${escapeHtml(row["검토항목"])}</td>
    <td>${escapeHtml(row["계산상태"])}</td><td>${escapeHtml(row["검증목적"])}</td></tr>`).join("");
  return `<div class="kpis">
    ${kpi("매출액", "매출액(억 원)", "억 원", `전년 대비 ${number(m["매출증가율(%)"])}${m["매출증가율(%)"] == null ? "" : "%"}`)}
    ${kpi("영업이익", "영업이익(억 원)", "억 원", `영업이익률 ${number(m["영업이익률(%)"])}${m["영업이익률(%)"] == null ? "" : "%"}`)}
    <article class="kpi"><div class="kpi-label">추가 검토 신호</div><div class="kpi-value">${current.risk.length}<small>건</small></div>
    <p class="kpi-note">관련 요청자료 ${current.pbc.length}건</p></article></div>
    ${panel("사업의 개요", `<p class="business-summary">${escapeHtml(current.business.summary)}</p>
      <p class="business-source"><a href="${escapeHtml(current.business.sourceUrl)}" target="_blank" rel="noopener">${escapeHtml(current.business.sourceLabel)} ↗</a></p>`)}
    ${current.manualCase ? panel("재고자산과 무형자산·영업권",
      '<p>연결 주석 8·14의 재고 증가 기여도, 개발비 변동과 엔블로 중국 임상 손상차손 대사</p>',
      `<a class="link-button" href="${escapeHtml(current.manualCase)}">수동 상세 분석 보기 →</a>`) : ""}
    <div class="grid2">${panel("우선 확인할 검토 신호", renderSignals(current.risk.slice(0, 2)),
      '<button class="link-button" data-go="risk">전체 보기 →</button>')}
    ${panel("매출과 재고의 변화", bars + '<p class="rule-note">전년 대비 증감률 · 막대 길이는 증감률의 절댓값, 부호는 증감 방향 표시</p>')}</div>
    ${panel("사업모델별 검토항목", `<div class="table-scroll"><table class="rows"><thead><tr><th>검토항목</th><th>계산 상태</th><th>확인할 내용</th></tr></thead><tbody>${focusRows}</tbody></table></div>`,
      '<button class="link-button" data-go="metrics">재무제표 보기 →</button>')}
    <p class="notice">검토 신호는 학습용 임계값에 따른 선별 결과로, 계약조건과 주석, 회사 상세자료 확인 후 판단 필요</p>`;
}
function statementValue(value, unit, rowUnit) {
  if (value == null) return "미확인";
  if (rowUnit === "원/주") return number(value) + " 원/주";
  if (unit === "원" && /^-?\d+$/.test(value)) {
    return new Intl.NumberFormat("ko-KR").format(BigInt(value));
  }
  return number(Number(value) / (unit === "원" ? 1 : 1e8));
}
function trendChart(row, years) {
  const divisor = row.unit === "원/주" || financialUnit === "원" ? 1 : 1e8;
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
    <details class="source-trace"><summary>무형자산·영업권 비중 산출 근거</summary>
      ${current.financials.ratios.map(period =>
        `<p>${period.year}년 · ${escapeHtml(period.details["무형자산·영업권비중(%)"])}</p>`).join("")}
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
  const rows = [...statement.rows].sort((first, second) => rank(first) - rank(second));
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
    <p class="rule-note">${current.year}년 보고서의 당기·전기·전전기 비교표시 금액 · 본표 유형: ${statement.statement}
    <br>주요 합계항목 우선 표시 · 계정명 선택 시 그래프 변경 · 미확인과 0 구분 · 기간별 연결 범위와 재작성 여부는 공시 원문에서 확인</p>
    <div class="downloads">${current.sourceUrl ? `<a href="${escapeHtml(current.sourceUrl)}" target="_blank" rel="noopener">공시 원문 ↗</a>` : ""}
    <a href="${download("_raw.csv")}" download>원본 CSV ↓</a>
    <a href="${download("_metrics.csv")}" download>계산 지표 CSV ↓</a></div>`,
    `<label class="small">표 단위 <select id="financialUnit"><option value="억 원" ${financialUnit === "억 원" ? "selected" : ""}>억 원</option>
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
    <thead><tr><th>규칙</th><th>평가 항목</th><th>실제 계산값</th><th>탐지 임계값</th>
    <th>평가 상태</th><th>계산 불가 사유</th></tr></thead><tbody>${rows}</tbody></table></div>
    <p class="rule-note">기준 충족 규칙만 추가 검토 신호와 PBC에 반영. 계산 불가는 회계오류나 정상 여부에 대한 판단을 의미하지 않음</p>`,
    `<a class="link-button" href="${download("_rule_evaluations.csv")}" download>평가 결과 CSV ↓</a>`);
}
function risk() {
  const s = current.intangible;
  const amount = value => value == null ? "계산 불가" : number(value / 1e8) + "억 원";
  const percent = value => value == null ? "계산 불가" : number(value) + "%";
  return `${evaluationTable()}<div class="grid2">${panel("추가 검토 신호", renderSignals(current.risk, true),
      `<a class="link-button" href="${download("_audit_review.json")}" download>검토 근거 저장 ↓</a>`)}
    ${panel("무형자산·영업권 분석 (INT-01·INT-02)", `<table class="rows"><tbody>
    <tr><td>당기 합계</td><td class="value">${amount(s["당기합계(원)"])}</td></tr>
    <tr><td>전기 합계</td><td class="value">${amount(s["전기합계(원)"])}</td></tr>
    <tr><td>증감액</td><td class="value">${amount(s["증감액(원)"])}</td></tr>
    <tr><td>증감률</td><td class="value">${percent(s["증감률(%)"])}</td></tr>
    <tr><td>무형자산·영업권 비중</td><td class="value">${percent(s["총자산대비비중(%)"])}</td></tr>
    </tbody></table>
    <p class="rule-note">당기 산출 근거 · ${escapeHtml(s["당기 산출 근거"])}</p>
    <p class="rule-note">전기 산출 근거 · ${escapeHtml(s["전기 산출 근거"])}</p>
    <p class="rule-note">INT-01은 총자산 대비 무형자산·영업권 비중 15% 이상일 때 발생.
    전기 합계가 0원이면 증감률 계산 불가.
    INT-02는 증가액 100억 원 이상, 증가율 5% 이상을 모두 충족할 때 발생. 취득·내부개발·사업결합 등 증가 원인 별도 확인</p>`)}</div>`;
}
function pbc() {
  return panel("후속 확인을 위한 요청자료", `<p class="small">탐지된 규칙과 사업모델에 연결된 요청자료로, 실제 수령 여부는 별도 확인 필요</p>
    <div id="pbcList"></div>`, '<input id="pbcSearch" class="search" type="search" placeholder="요청자료 또는 규칙 검색" aria-label="요청자료 검색">');
}
function filterPbc(query = "") {
  const rows = current.pbc.filter(row => Object.values(row).join(" ").toLowerCase().includes(query.toLowerCase()));
  $("#pbcList").innerHTML = rows.length ? rows.map(row => `<article class="pbc-item">
    ${badge(row["규칙"], "blue")} ${badge(row["추천유형"])}
    <h3>${escapeHtml(row["요청자료"])}</h3><p>${escapeHtml(row["검증목적"])}</p>
    <details><summary>검증절차와 적용조건</summary><p>검증절차 · ${escapeHtml(row["검증절차"])}</p>
    <p>적용조건 · ${escapeHtml(row["적용조건"])}</p><p>감사주장 · ${escapeHtml(row["감사주장"])}</p></details></article>`).join("")
    : '<p class="empty">해당 요청자료 없음</p>';
}
function source() {
  return panel("검토 기준", `<div class="table-scroll"><table class="rows"><thead><tr><th>규칙</th><th>학습용 탐지 조건</th></tr></thead><tbody>
    <tr><td>REV-01</td><td>매출 증가율 50% 이상</td></tr>
    <tr><td>INV-01</td><td>재고 증가율이 매출 증가율보다 15%p 이상 높음</td></tr>
    <tr><td>INV-02</td><td>재고회전율 전년 대비 5% 이상 하락</td></tr>
    <tr><td>INT-01</td><td>총자산 대비 무형자산·영업권 비중 15% 이상</td></tr>
    <tr><td>INT-02</td><td>증가액 100억 원 이상이며 증가율 5% 이상</td></tr></tbody></table></div>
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
  document.title = `${current.name} · BioAuditAnalyzer`;
  $("#companyName").textContent = current.name;
  $("#companyMeta").textContent = `${current.year}년 사업보고서 · ${modelNotes[current.model] ?? "공통 검토항목"}`;
  $("#scope").textContent = `${current.year} · ${current.scope === "CFS" ? "연결" : "별도"}재무제표`;
  $("#model").textContent = modelNames[current.model];
  $("#reportDownload").href = download("_report.md");
  $("#riskCount").textContent = current.risk.length;
  $("#companies").innerHTML = dataset.companies.map(company => `<button class="company ${company.id === current.id ? "active" : ""}"
    data-company="${escapeHtml(company.id)}" ${company.id === current.id ? 'aria-current="true"' : ""}>
    <span class="dot"></span><span><strong>${escapeHtml(company.name)}</strong>
    <small>${company.year} · ${company.scope === "CFS" ? "연결" : "별도"} · ${modelNames[company.model]}</small></span></button>`).join("");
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
  } else if (destination) location.hash = `${current.id}/${destination.dataset.tab ?? destination.dataset.go}`;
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
