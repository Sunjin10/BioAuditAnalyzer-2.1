
import pandas as pd

from src.rule_evaluation import evaluate_rules, matched_values


# 사업모델별 우선 검토 규칙
MODEL_PRIORITY = {
    "unknown": set(),
    "license": {"REV-01", "INT-01"},
    "manufacturing": {"INV-01", "INV-02"},
    "mixed": {"INV-01", "INV-02", "REV-01", "INT-01"}
}


def build_biotech_risk_report(
    metrics_df,
    business_model="unknown", *, evaluations=None
):
    """제약·바이오 재무지표의 추가 검토 신호 생성"""

    if business_model not in MODEL_PRIORITY:
        raise ValueError("지원하지 않는 사업모델")

    if len(metrics_df) != 1:
        raise ValueError("한 기업의 재무지표만 입력 가능")

    row = metrics_df.iloc[0]
    company = row["기업"]
    signals = []

    def add_signal(rule, description, evidence, standard):
        priority = (
            "우선 검토"
            if rule in MODEL_PRIORITY[business_model]
            else "보조 검토"
        )

        signals.append({
            "기업": company,
            "사업모델": business_model,
            "규칙": rule,
            "검토우선순위": priority,
            "검토 신호": description,
            "근거": evidence,
            "관련 기준": standard
        })

    if evaluations is None:
        evaluations = evaluate_rules(row)
    values = matched_values(evaluations)
    if "REV-01" in values:
        add_signal("REV-01", "매출액의 큰 폭 증가",
                   f"매출 증가율 {values['REV-01']}", "K-IFRS 제1115호")
    if "INT-01" in values:
        add_signal("INT-01", "총자산 대비 영업권 제외 무형자산 비중이 높음",
                   f"영업권 제외 무형자산 비중 {values['INT-01']}", "K-IFRS 제1038호 / 제1036호")
    if "INV-01" in values:
        add_signal("INV-01", "재고 증가율이 매출 증가율을 크게 상회",
                   f"증가율 격차 {values['INV-01']}", "K-IFRS 제1002호")
    if "INV-02" in values:
        add_signal("INV-02", "재고자산회전율 하락",
                   f"전년 대비 {values['INV-02']} 하락", "K-IFRS 제1002호")

    columns = [
        "기업", "사업모델", "규칙",
        "검토우선순위", "검토 신호", "근거", "관련 기준"
    ]

    report = pd.DataFrame(signals, columns=columns)

    if not report.empty:
        report["_order"] = report["검토우선순위"].map({
            "우선 검토": 0,
            "보조 검토": 1
        })
        report = (
            report.sort_values("_order")
            .drop(columns="_order")
            .reset_index(drop=True)
        )

    return report
