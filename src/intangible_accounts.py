"""재무상태표의 기간별 무형자산·영업권 합계와 원본 계정 추적"""

import re
from dataclasses import dataclass

import pandas as pd


TOTAL = "IntangibleAssetsAndGoodwill"
OTHER = "IntangibleAssetsOtherThanGoodwill"
GOODWILL = "Goodwill"
LABELS = {TOTAL: "무형자산·영업권 합계", OTHER: "영업권 제외 무형자산", GOODWILL: "영업권"}
METRIC = "무형자산·영업권비중(%)"


@dataclass(frozen=True)
class Balance:
    amount: int | None
    detail: str
    sources: tuple[pd.Series, ...] = ()


def resolve_balance(raw, period):
    """합산 표준계정 우선 사용, 구성 계정은 대사 또는 별도 표시 시 합산"""
    bs = raw.loc[raw["sj_div"].eq("BS")]
    rows = {}
    amounts = {}
    for key, label in LABELS.items():
        matches = bs[bs["account_id"].isin([f"ifrs-full_{key}", f"ifrs_{key}"])]
        if len(matches) > 1:
            return Balance(None, f"{label}: 계정 중복으로 원문 확인 필요")
        if matches.empty:
            continue
        row = matches.iloc[0]
        value = row.get(period)
        if pd.isna(value) or str(value).strip() in ("", "-"):
            continue
        text = str(value).strip()
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.0+)?", text):
            return Balance(None, f"{label} 금액 확인 필요")
        rows[key] = row
        amounts[key] = int(text.replace(",", "").split(".")[0])

    # 서로 다른 공시·기간·재무제표의 금액 혼합 방지
    period_name = period.removesuffix("_amount") + "_nm"
    for field in ("corp_code", "rcept_no", "bsns_year", "reprt_code", "fs_div", period_name):
        if field not in bs:
            continue
        values = set(bs[field].dropna().astype(str).str.strip()) - {""}
        if len(values) > 1:
            return Balance(None, f"재무상태표 비교 기준 불일치({field})")
    if "currency" in bs:
        units = set(bs["currency"].dropna().astype(str).str.strip())
        if units - {"", "KRW", "원"}:
            return Balance(None, "표시통화·단위 확인 필요")

    def describe(key):
        row = rows[key]
        name = row.get("account_nm")
        if pd.isna(name) or not name:
            name = LABELS[key]
        return f"{name}({row['account_id']}) {amounts[key]:,}원"

    if TOTAL in amounts:
        total = amounts[TOTAL]
        detail = "합산 계정 사용 · " + describe(TOTAL)
        if OTHER in amounts and GOODWILL in amounts:
            parts = amounts[OTHER] + amounts[GOODWILL]
            if total != parts:
                return Balance(None, f"합산 계정 {total:,}원과 구성 계정 합계 {parts:,}원 불일치")
            detail += " · 구성 계정 합계 일치"
        elif any(amount > total for amount in amounts.values()):
            return Balance(None, "구성 계정 금액이 합산 계정 금액 초과")
        return Balance(total, detail, (rows[TOTAL],))

    missing = [LABELS[key] for key in (OTHER, GOODWILL) if key not in amounts]
    if missing:
        return Balance(None, " · ".join(missing) + " 표준계정 또는 금액 없음")
    total = amounts[OTHER] + amounts[GOODWILL]
    detail = f"개별 계정 합산 · {describe(OTHER)} + {describe(GOODWILL)} = {total:,}원"
    return Balance(total, detail, (rows[OTHER], rows[GOODWILL]))
