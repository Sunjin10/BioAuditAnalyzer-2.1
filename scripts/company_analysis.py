"""기업별 CSV·보고서·대시보드에 동일한 규칙 평가와 최종 신호 적용"""

import pandas as pd

from scripts.run_int02 import export_intangible, append_intangible_section
from src.audit_review import build_audit_reviews
from src.biotech_pbc import build_biotech_pbc_report
from src.biotech_profile import build_focus_report
from src.biotech_risk import build_biotech_risk_report
from src.financial_metrics import calculate_metrics
from src.int02_integration import merge_int02
from src.intangible_change import analyze_intangible_change
from src.report_writer import save_company_report
from src.rule_evaluation import evaluate_rules, matched_values


MODELS = {"알테오젠": "license", "대웅제약": "manufacturing",
          "유한양행": "mixed", "셀트리온": "mixed"}


def analyze_company(raw_path, company, year, scope, model, output_dir, report_path):
    raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    prefix = raw_path.stem.removesuffix("_raw")
    receipt = next((value for value in raw.get("rcept_no", []) if value), None)
    metrics, details = calculate_metrics(raw, company, year, scope, with_details=True)
    intangible = analyze_intangible_change(raw, scope=scope, year=year)
    evaluations = evaluate_rules(metrics.iloc[0], details, intangible)
    focus = build_focus_report(metrics, model)
    risk = build_biotech_risk_report(metrics, model, evaluations=evaluations)
    pbc = build_biotech_pbc_report(risk, model)

    output_dir.mkdir(parents=True, exist_ok=True)
    for suffix, frame in (("metrics", metrics), ("focus", focus), ("risk", risk),
                          ("pbc", pbc), ("rule_evaluations", evaluations)):
        frame.to_csv(output_dir / f"{prefix}_{suffix}.csv", index=False, encoding="utf-8-sig")

    screen_path = export_intangible(company, year, scope, output_dir, prefix, intangible)
    risk, pbc = merge_int02(company, year, model, screen_path=screen_path)
    if risk["규칙"].duplicated().any() or set(risk["규칙"]) != set(matched_values(evaluations)):
        raise ValueError(f"{company}: 평가 결과와 검토 신호 불일치")
    if not set(pbc["규칙"]).issubset(risk["규칙"]):
        raise ValueError(f"{company}: 검토 신호와 연결되지 않은 PBC")

    reviews = build_audit_reviews(raw, risk, pbc, company=company, year=year,
                                  scope=scope, raw_path=raw_path)
    save_company_report(metrics, focus, risk, pbc, model, report_path,
                        receipt_no=receipt, metric_details=details,
                        audit_reviews=reviews, evaluations=evaluations)
    append_intangible_section(report_path, intangible)
    return {
        "raw": raw, "metrics": metrics, "details": details, "focus": focus,
        "risk": risk, "pbc": pbc, "evaluations": evaluations, "reviews": reviews,
        "screen": pd.read_csv(screen_path, encoding="utf-8-sig"), "receipt": receipt,
    }
