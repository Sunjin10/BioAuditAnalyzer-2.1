"""규칙별 계산 근거와 평가 상태 산출"""

from decimal import Decimal, InvalidOperation

import pandas as pd

from src.intangible_accounts import METRIC


MET = "기준 충족"
BELOW = "기준 미충족"
UNKNOWN = "계산 불가"
REVENUE = "매출증가율(%)"
INVENTORY = "재고증가율(%)"
TURNOVER = "재고자산회전율(회)"
PRIOR_TURNOVER = "전기재고자산회전율(회)"
INT01_LIMIT = 15
INT02_AMOUNT = 10_000_000_000
INT02_RATE = 5
EOK = Decimal("100000000")


def status(met):
    if met is None:
        return UNKNOWN
    return MET if met else BELOW


def _number(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _display(value, limit, unit):
    # 반올림으로 기준 미충족 값이 임계값과 같아 보이는 경우 추가 자릿수 표시
    if value is None:
        return "—"
    if value < limit and round(value, 2) >= limit:
        return f"{value:,f}{unit}"
    return f"{value:,.2f}{unit}"


def evaluate_rules(row, details=None, intangible=None, *, revenue_limit=50,
                   gap_limit=15, decline_limit=5, ratio_limit=INT01_LIMIT):
    """표시용 반올림 전 판정 후 보고서·CSV·대시보드 공통 표 생성"""
    details = details or {}
    rows = []

    def reason(*keys):
        return " / ".join(
            details.get(key) or f"{key} 유효한 계산값 없음"
            for key in keys if _number(row.get(key)) is None
        )

    def add(rule, label, value, limit, why, unit="%"):
        rows.append({
            "규칙": rule, "평가 항목": label,
            "실제 계산값": _display(value, limit, unit),
            "탐지 임계값": f"{limit}{unit} 이상",
            "평가 상태": status(None if value is None else value >= limit),
            "계산 불가 사유": (why or f"{label} 산출 근거 미확인") if value is None else "",
        })

    revenue = _number(row.get(REVENUE))
    inventory = _number(row.get(INVENTORY))
    add("REV-01", "매출 증가율", revenue, revenue_limit, reason(REVENUE))
    gap = None if None in (inventory, revenue) else inventory - revenue
    add("INV-01", "재고 증가율 − 매출 증가율", gap, gap_limit,
        reason(INVENTORY, REVENUE), "%p")

    current = _number(row.get(TURNOVER))
    previous = _number(row.get(PRIOR_TURNOVER))
    decline = None
    why = ""
    if previous is not None and previous <= 0:
        why = "전기 재고자산회전율 0 이하"
    elif current is None or previous is None:
        why = reason(TURNOVER, PRIOR_TURNOVER)
    else:
        decline = (previous - current) * 100 / previous
    add("INV-02", "재고자산회전율 하락률", decline, decline_limit, why)

    ratio = _number(intangible["ratio"] if intangible is not None else row.get(METRIC))
    add("INT-01", "총자산 대비 영업권 제외 무형자산 비중", ratio, ratio_limit, reason(METRIC))

    change = rate = None
    why = []
    if intangible is None:
        why.append("영업권 제외 무형자산 증감 자료 없음")
    else:
        change = intangible["change"]
        rate = intangible["change_rate"]
        for key, name in (("current", "당기"), ("previous", "전기")):
            if intangible[key] is None:
                why.append(f"{name} {intangible[key + '_detail']}")
        if intangible["previous"] == 0:
            why.append("전기 영업권 제외 무형자산 0원으로 증감률 계산 불가")

    amount = None if change is None else Decimal(change) / EOK
    rows.append({
        "규칙": "INT-02", "평가 항목": "영업권 제외 무형자산 증감액 및 증감률",
        "실제 계산값": (f"{_display(amount, INT02_AMOUNT / EOK, '억 원')} / "
                     f"{_display(rate, INT02_RATE, '%')}"),
        "탐지 임계값": f"{INT02_AMOUNT / EOK}억 원 이상 및 {INT02_RATE}% 이상",
        "평가 상태": status(intangible["int02"] if intangible else None),
        "계산 불가 사유": " / ".join(why),
    })
    return pd.DataFrame(rows)


def matched_values(evaluations):
    return dict(evaluations.loc[evaluations["평가 상태"] == MET,
                                ["규칙", "실제 계산값"]].itertuples(index=False, name=None))
