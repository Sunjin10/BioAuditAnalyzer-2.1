"""저장된 2025년 연결 공시에서 기업별 분석 및 기존 비교표 재생성"""

from pathlib import Path

import pandas as pd

from scripts.company_analysis import MODELS, analyze_company
from src.financial_metrics import (
    average_inventory, get_amount, growth_rate, safe_ratio, to_eok,
)
from src.intangible_accounts import METRIC
from src.rule_evaluation import (
    INVENTORY, MET, PRIOR_TURNOVER, REVENUE, TURNOVER, UNKNOWN,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"


def prepare_metrics():
    """노트북에서 사용할 일괄 분석 입력값 조회"""
    return pd.read_csv(OUTPUT_DIR / "engine_inputs_2025.csv", encoding="utf-8-sig")


def comparison_rows(company, result):
    raw = result["raw"]
    metrics = result["metrics"].iloc[0]

    def previous(account):
        return get_amount(raw, account, "frmtrm_amount")

    sales = previous("매출액")
    kpi = {
        "기업": company, "매출액_2025(억)": metrics["매출액(억 원)"],
        "매출액_2024(억)": to_eok(sales), REVENUE: metrics[REVENUE],
        "영업이익_2025(억)": metrics["영업이익(억 원)"],
        "영업이익률_2025(%)": metrics["영업이익률(%)"],
        "영업이익률_2024(%)": safe_ratio(previous("영업이익"), sales, 100),
    }
    inventory = {
        "기업": company, "2024년 회전율": metrics[PRIOR_TURNOVER],
        "2025년 회전율": metrics[TURNOVER],
        "2025년 매출원가(억)": to_eok(get_amount(raw, "매출원가", "thstrm_amount")),
        "2025년 평균재고(억)": to_eok(average_inventory(
            previous("재고자산"), get_amount(raw, "재고자산", "thstrm_amount"))),
    }
    growth = []
    for account in ("자산총계", "재고자산", "영업권 제외 무형자산"):
        if account == "영업권 제외 무형자산":
            now = result["screen"].iloc[0]["당기 영업권 제외 무형자산(원)"]
            prior = result["screen"].iloc[0]["전기 영업권 제외 무형자산(원)"]
        else:
            now, prior = get_amount(raw, account, "thstrm_amount"), previous(account)
        growth.append({
            "기업": company, "계정": account, "2025년(억 원)": to_eok(now),
            "2024년(억 원)": to_eok(prior), "증가율(%)": growth_rate(now, prior),
            "재무제표 기준": "연결(CFS)", "자료": "OpenDART 2025년 사업보고서",
        })
    return kpi, inventory, growth


def write_comparisons(results, output_dir):
    def save(frame, *names):
        for name in names:
            frame.to_csv(output_dir / f"{name}.csv", index=False, encoding="utf-8-sig")

    def combined(key):
        return pd.concat([item[key] for item in results.values()], ignore_index=True)

    rows = [comparison_rows(company, item) for company, item in results.items()]
    save(pd.DataFrame([r[0] for r in rows]).round(2), "financial_kpis_2025")
    save(pd.DataFrame([r[1] for r in rows]).round(3), "inventory_analysis")
    save(pd.DataFrame([row for r in rows for row in r[2]]).round({"증가율(%)": 2}),
         "financial_growth_2025")
    metrics = combined("metrics")
    save(metrics[["기업", "재무제표기준", REVENUE, "영업이익률(%)", "부채비율(%)",
                  "유동비율(%)", INVENTORY, TURNOVER, METRIC]].round(2), "biotech_comparison_2025")
    save(metrics[["기업", REVENUE, INVENTORY, PRIOR_TURNOVER, TURNOVER, METRIC]].rename(
        columns={PRIOR_TURNOVER: "2024년 회전율", TURNOVER: "2025년 회전율"}), "engine_inputs_2025")

    screen = combined("screen")
    view = screen[["기업", "재무제표기준"]].copy()
    for field, label in [("당기 영업권 제외 무형자산(원)", "2025 영업권 제외 무형자산(억 원)"), ("전기 영업권 제외 무형자산(원)", "2024 영업권 제외 무형자산(억 원)"),
                         ("증감액(원)", "증감액(억 원)")]:
        view[label] = screen[field] / 100_000_000
    view["증감률(%)"] = screen["증감률(%)"]
    view["총자산 대비 비중(%)"] = screen["총자산대비비중(%)"]
    view["INT-01"] = screen["INT-01"]
    save(view.round(2), "intangible_risk_screen_2025")
    view["INT-02"] = screen["INT-02"]
    view["검토관점"] = [
        "·".join(label for label, state in zip(("비중", "증가"), states) if state == MET)
        or (UNKNOWN if UNKNOWN in states else "기준 미충족")
        for states in zip(view["INT-01"], view["INT-02"])
    ]
    save(view.round(2), "intangible_change_screen_2025")

    risk = combined("risk")[["기업", "규칙", "검토 신호", "근거", "관련 기준"]]
    pbc = combined("pbc")
    save(risk, "audit_risk_report_final", "audit_risk_report_modular")
    save(pbc, "pbc_request_list", "pbc_request_list_final", "pbc_request_list_modular")
    requests = pbc.groupby(["기업", "규칙"], as_index=False).agg(
        **{"추천 PBC": ("요청자료", " / ".join), "검증방법": ("검증절차", " / ".join)})
    report = risk.merge(requests, how="left", on=["기업", "규칙"], validate="one_to_one")
    save(report, "audit_risk_report", "audit_risk_signals")


def main():
    results = {}
    for company, model in MODELS.items():
        prefix = f"{company}_2025_CFS"
        results[company] = analyze_company(
            OUTPUT_DIR / f"{prefix}_raw.csv", company, 2025, "CFS", model,
            OUTPUT_DIR, PROJECT_ROOT / "reports" / f"{prefix}_report.md")
    write_comparisons(results, OUTPUT_DIR)


if __name__ == "__main__":
    main()
