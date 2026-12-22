
import pandas as pd

from src.intangible_accounts import METRIC
from src.rule_evaluation import PRIOR_TURNOVER, TURNOVER, evaluate_rules, matched_values


RISK_COLUMNS = [
    "기업", "규칙", "검토 신호", "근거", "관련 기준"
]


def detect_signals(
    row,
    growth_gap_threshold=15,
    turnover_decline_threshold=5,
    revenue_growth_threshold=50,
    intangible_ratio_threshold=15
):
    evaluations = evaluate_rules(
        {**row, TURNOVER: row["2025년 회전율"], PRIOR_TURNOVER: row["2024년 회전율"]},
        gap_limit=growth_gap_threshold, decline_limit=turnover_decline_threshold,
        revenue_limit=revenue_growth_threshold, ratio_limit=intangible_ratio_threshold)
    values = matched_values(evaluations)
    descriptions = {
        "INV-01": ("재고 증가율이 매출 증가율을 크게 상회", "증가율 격차 {}", "K-IFRS 제1002호"),
        "INV-02": ("재고자산회전율 하락", "전년 대비 {} 하락", "K-IFRS 제1002호"),
        "REV-01": ("매출액의 큰 폭 증가", "매출 증가율 {}", "K-IFRS 제1115호"),
        "INT-01": ("영업권 제외 무형자산 비중이 높음", "총자산 대비 {}", "K-IFRS 제1038호 / 제1036호"),
    }
    return [
        {"기업": row["기업"], "규칙": rule, "검토 신호": label,
         "근거": template.format(values[rule]), "관련 기준": standard}
        for rule, (label, template, standard) in descriptions.items() if rule in values
    ]


def build_risk_report(metrics_df):
    # 필요한 열이 모두 있는지 확인
    required = [
        "기업", "매출증가율(%)", "재고증가율(%)",
        "2024년 회전율", "2025년 회전율",
        METRIC
    ]

    missing = set(required) - set(metrics_df.columns)

    if missing:
        raise ValueError(f"필수 열 누락: {missing}")

    if metrics_df["기업"].duplicated().any():
        raise ValueError("기업 데이터 중복")

    results = []

    for _, row in metrics_df.iterrows():
        results.extend(detect_signals(row))

    return pd.DataFrame(results, columns=RISK_COLUMNS)
