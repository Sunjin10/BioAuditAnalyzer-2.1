from decimal import Decimal

from src.financial_metrics import get_amount
from src.intangible_accounts import resolve_balance
from src.rule_evaluation import INT01_LIMIT, INT02_AMOUNT, INT02_RATE


def analyze_intangible_change(raw, *, scope=None, year=None):
    """당기 비중과 전기 대비 증감의 계산 가능 여부를 독립적으로 판정"""
    now = resolve_balance(raw, "thstrm_amount", scope=scope, year=year)
    prior = resolve_balance(raw, "frmtrm_amount", scope=scope, year=year)
    current = now.amount
    previous = prior.amount
    assets = get_amount(raw, "자산총계", "thstrm_amount")

    ratio = None
    if current is not None and assets is not None and assets > 0:
        ratio = Decimal(current) / assets * 100

    change = change_rate = None
    if current is not None and previous is not None:
        change = current - previous
        if previous > 0:
            change_rate = Decimal(change) / previous * 100

    return {
        "current": current,
        "previous": previous,
        "current_detail": now.detail,
        "previous_detail": prior.detail,
        "assets": assets,
        "ratio": ratio,
        "change": change,
        "change_rate": change_rate,
        "int01": None if ratio is None else ratio >= INT01_LIMIT,
        "int02": None if change_rate is None else (
            change >= INT02_AMOUNT and change_rate >= INT02_RATE
        ),
    }
