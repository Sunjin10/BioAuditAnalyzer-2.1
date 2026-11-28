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
const badge = (text, color = "") => `<span class="badge ${color}">${escapeHtml(text)}</span>`;
const download = suffix => `./downloads/${encodeURIComponent(current.id + suffix)}`;
function panel(title, body, action = "") {
  return `<section class="panel"><div class="panelhead"><h2>${title}</h2>${action}</div>${body}</section>`;
}
function renderSignals(signals) {
  if (!signals.length) return '<p class="empty">설정한 규칙에 해당하는 검토 신호가 없습니다.</p>';
  return signals.map(row => `<article class="signal">${badge(row["규칙"], "blue")} ${badge(row["검토우선순위"], "amber")}
    <h3>${escapeHtml(row["검토 신호"])}</h3><p>${escapeHtml(row["근거"])}</p>
    <p>${escapeHtml(row["관련 기준"])}</p></article>`).join("");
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
    <div class="grid2">${panel("우선 확인할 검토 신호", renderSignals(current.risk.slice(0, 2)),
      '<button class="link-button" data-go="risk">전체 보기 →</button>')}
    ${panel("매출과 재고의 변화", bars + '<p class="rule-note">전년 대비 증감률 · 막대는 변화의 절댓값 크기이며, 방향은 표시된 부호로 확인합니다.</p>')}</div>
    ${panel("사업모델별 검토항목", `<div class="table-scroll"><table class="rows"><thead><tr><th>검토항목</th><th>계산 상태</th><th>확인할 내용</th></tr></thead><tbody>${focusRows}</tbody></table></div>`,
      '<button class="link-button" data-go="metrics">재무지표 보기 →</button>')}
    <p class="notice">검토 신호는 학습용 임계값에 따른 선별 결과입니다. 계약조건과 주석, 회사의 상세자료를 확인해 판단해야 합니다.</p>`;
}
function metrics() {
  const metadata = new Set(["기업", "사업연도", "재무제표기준"]);
  const rows = Object.entries(current.metrics).filter(([key]) => !metadata.has(key)).map(([key, value]) => `
    <tr><td>${escapeHtml(key)}</td><td class="value">${number(value)}</td>
    <td><details${value == null ? " open" : ""}><summary>${value == null ? "계산 불가 이유" : "계산 근거"}</summary>
    <p>${escapeHtml(current.details[key] ?? "계산 근거 미제공")}</p></details></td></tr>`).join("");
  return panel("주요 재무지표", `<p class="small">계산 근거를 펼치면 계산에 사용한 원 단위 금액을 확인할 수 있습니다.</p>
    <div class="table-scroll"><table class="rows"><thead><tr><th>지표</th><th>값</th><th>계산 설명</th></tr></thead>
    <tbody>${rows}</tbody></table></div>`);
}
function risk() {
  const s = current.intangible;
  return `<div class="grid2">${panel("추가 검토 신호", renderSignals(current.risk))}
    ${panel("무형자산·영업권 변동", `<table class="rows"><tbody>
    <tr><td>당기 합계</td><td class="value">${number(Number(s["당기합계(원)"])/1e8)}억 원</td></tr>
    <tr><td>전기 합계</td><td class="value">${number(Number(s["전기합계(원)"])/1e8)}억 원</td></tr>
    <tr><td>증가액</td><td class="value">${number(Number(s["증감액(원)"])/1e8)}억 원</td></tr>
    <tr><td>증가율</td><td class="value">${number(s["증감률(%)"])}${s["증감률(%)"] == null ? "" : "%"}</td></tr>
    <tr><td>INT-02</td><td>${badge(s["INT-02"], s["INT-02"] === "발생" ? "amber" : "teal")}</td></tr>
    </tbody></table><p class="rule-note">INT-02는 증가액 100억 원 이상이며 증가율 5% 이상일 때 발생합니다. 취득·내부개발·사업결합 등의 증가 원인을 별도로 확인합니다.</p>`)}</div>
    <div class="notice">지표가 계산 불가이면 해당 규칙의 신호가 생략될 수 있습니다. 재무지표 탭에서 계산 상태를 함께 확인하세요.</div>`;
}
function pbc() {
  return panel("후속 확인을 위한 요청자료", `<p class="small">탐지된 규칙과 사업모델에 연결된 요청자료입니다. 실제 수령 여부는 별도 확인이 필요합니다.</p>
    <div id="pbcList"></div>`, '<input id="pbcSearch" class="search" type="search" placeholder="요청자료 또는 규칙 검색" aria-label="요청자료 검색">');
}
function filterPbc(query = "") {
  const rows = current.pbc.filter(row => Object.values(row).join(" ").toLowerCase().includes(query.toLowerCase()));
  $("#pbcList").innerHTML = rows.length ? rows.map(row => `<article class="pbc-item">
    ${badge(row["규칙"], "blue")} ${badge(row["추천유형"])}
    <h3>${escapeHtml(row["요청자료"])}</h3><p>${escapeHtml(row["검증목적"])}</p>
    <details><summary>검증절차와 적용조건</summary><p>검증절차 · ${escapeHtml(row["검증절차"])}</p>
    <p>적용조건 · ${escapeHtml(row["적용조건"])}</p><p>감사주장 · ${escapeHtml(row["감사주장"])}</p></details></article>`).join("")
    : '<p class="empty">해당하는 요청자료가 없습니다.</p>';
}
function source() {
  const base = "https://github.com/Sunjin10/BioAuditAnalyzer-2.1/blob/main/";
  return panel("사용한 자료와 검증 범위", `<dl class="source-list">
    <dt>분석 자료</dt><dd>${escapeHtml(current.name)} ${current.year}년 사업보고서 · ${current.scope === "CFS" ? "연결" : "별도"}재무제표</dd>
    <dt>입력 단위</dt><dd>원 · 재무지표는 억 원, %, 회로 구분</dd>
    <dt>접수번호</dt><dd>${escapeHtml(current.receipt ?? "미확인")}</dd>
    <dt>공시 원문</dt><dd>${current.sourceUrl ? `<a href="${escapeHtml(current.sourceUrl)}" target="_blank" rel="noopener">DART 사업보고서 열기 ↗</a>` : "원문 링크 미확인"}</dd>
    <dt>재계산 시각</dt><dd>${escapeHtml(new Date(dataset.builtAt).toLocaleString("ko-KR", {timeZone:"Asia/Seoul"}))} (한국 시간)</dd>
    <dt>확인한 범위</dt><dd>저장된 원본 CSV를 기존 Python 분석 엔진으로 재계산했습니다. 최신 정정공시 확인과 공시 원문 금액 대사는 별도입니다.</dd>
    <dt>사업모델</dt><dd>${modelNames[current.model]} · 분석 설정값</dd>
    <dt>원본 SHA-256</dt><dd><code>${escapeHtml(current.rawSha256)}</code></dd>
    </dl><div class="downloads"><a href="${download("_raw.csv")}" download>원본 CSV ↓</a>
    <a href="${download("_metrics.csv")}" download>재무지표 CSV ↓</a><a href="${download("_risk.csv")}" download>검토 신호 CSV ↓</a>
    <a href="${download("_pbc.csv")}" download>요청자료 CSV ↓</a>
    <a href="${base}docs/accounting_audit_review.md" target="_blank" rel="noopener">회계·감사 검토항목 ↗</a></div>`) +
    panel("검토 규칙", `<div class="table-scroll"><table class="rows"><thead><tr><th>규칙</th><th>학습용 탐지 조건</th></tr></thead><tbody>
    <tr><td>REV-01</td><td>매출 증가율 50% 이상</td></tr>
    <tr><td>INV-01</td><td>재고 증가율이 매출 증가율보다 15%p 이상 높음</td></tr>
    <tr><td>INV-02</td><td>재고회전율 전년 대비 5% 이상 하락</td></tr>
    <tr><td>INT-01</td><td>무형자산·영업권 비중 15% 이상</td></tr>
    <tr><td>INT-02</td><td>증가액 100억 원 이상이며 증가율 5% 이상</td></tr></tbody></table></div>
    <p class="rule-note">이 조건은 공식 회계·감사기준의 위험 판정 임계값이 아닙니다. 영업권과 개별 개발비는 주석에서 구분해 확인해야 합니다.</p>`);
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
  if (tab === "pbc") {
    filterPbc();
    $("#pbcSearch").addEventListener("input", event => filterPbc(event.target.value));
  }
}
document.addEventListener("click", event => {
  const company = event.target.closest("[data-company]");
  const destination = event.target.closest("[data-tab], [data-go]");
  if (company) location.hash = `${company.dataset.company}/${tab}`;
  else if (destination) location.hash = `${current.id}/${destination.dataset.tab ?? destination.dataset.go}`;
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
  $("#loading").textContent = "분석 자료를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.";
}
