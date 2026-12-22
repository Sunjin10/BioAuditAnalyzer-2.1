"""재무상태표의 기간별 영업권 제외 무형자산과 원본 계정 추적"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


TOTAL = "IntangibleAssetsAndGoodwill"
OTHER = "IntangibleAssetsOtherThanGoodwill"
GOODWILL = "Goodwill"
LABELS = {TOTAL: "무형자산·영업권 합계", OTHER: "영업권 제외 무형자산", GOODWILL: "영업권"}
METRIC = "영업권 제외 무형자산 비중(%)"

DATA = Path(__file__).resolve().parents[1] / "data"
NOTES = json.loads((DATA / "goodwill_notes.json").read_text(encoding="utf-8"))
SOURCES = json.loads((DATA / "review_sources.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Balance:
    amount: int | None
    detail: str
    sources: tuple[pd.Series, ...] = ()


def note_goodwill(row, period, total, scope, year):
    """동일 공시의 연결 주석에서 수동 확인한 영업권 장부금액만 사용"""
    receipt = str(row.get("rcept_no", ""))
    note = NOTES.get(receipt)
    if not note:
        return Balance(None, "동일 접수번호의 영업권 주석 미확인")
    if scope is None:
        scope = str(row.get("fs_div"))
    if scope != note["scope"] or scope != "CFS" or str(row.get("fs_div", scope)) != scope:
        return Balance(None, "영업권 주석과 연결 범위 일치 여부 미확인")
    if any(str(row.get(key, "")) != note[key] for key in ("corp_code", "bsns_year", "reprt_code")):
        return Balance(None, "영업권 주석과 기업·사업연도·보고서 불일치")
    if str(row.get("currency")) not in ("KRW", "원"):
        return Balance(None, "본표 원화 단위 미확인")
    sources = [s for s in SOURCES.get(receipt, []) if s["kind"] == "intangible"]
    if (len(sources) != 1 or sources[0]["receipt"] != receipt
            or sources[0]["title"] != note["title"] or sources[0]["sha256"] != note["sha256"]):
        return Balance(None, "연결 무형자산 주석 출처 또는 원문 해시 불일치")
    offset = {"thstrm_amount": 0, "frmtrm_amount": 1, "bfefrmtrm_amount": 2}[period]
    fiscal_year = int(year if year is not None else note["bsns_year"]) - offset
    entry = note["periods"].get(str(fiscal_year))
    if not entry or entry["term"] != str(row.get(period.replace("_amount", "_nm"))):
        return Balance(None, "영업권 주석과 본표 표시 기간 불일치")
    if entry["combinedWon"] != total:
        return Balance(None, "주석 검토 시 대사한 본표 합산 금액과 불일치")
    amount = entry.get("goodwill")
    scale = {"천 원": 1000, "원": 1}.get(note["unit"])
    if type(amount) is not int or amount < 0 or not scale:
        return Balance(None, "주석 영업권 장부금액 또는 단위 미확인")
    detail = (f"DART {receipt} · {note['title']} · {note['table']} · "
              f"{fiscal_year}년 말({entry['position']}) {amount:,}{note['unit']}")
    if scale == 1000:
        detail += f" × 1,000 = {amount * scale:,}원"
    return Balance(amount * scale, detail)


def resolve_balance(raw, period, *, scope=None, year=None):
    """영업권 제외 계정 우선 사용, 합산 계정은 영업권 장부금액 확인 후 차감"""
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
        if any(amount > total for amount in amounts.values()):
            return Balance(None, "구성 계정 금액이 합산 계정 금액 초과")
        if OTHER in amounts and GOODWILL in amounts:
            parts = amounts[OTHER] + amounts[GOODWILL]
            if total != parts:
                return Balance(None, f"합산 계정 {total:,}원과 구성 계정 합계 {parts:,}원 불일치")

    if OTHER in amounts:
        return Balance(amounts[OTHER], "영업권 제외 본표 계정 · " + describe(OTHER), (rows[OTHER],))
    if TOTAL not in amounts:
        return Balance(None, "영업권 제외 무형자산 및 합산 계정 금액 미확인")

    if GOODWILL in amounts:
        goodwill = Balance(amounts[GOODWILL], describe(GOODWILL), (rows[GOODWILL],))
    else:
        goodwill = note_goodwill(rows[TOTAL], period, total, scope, year)
        if goodwill.amount is None:
            return goodwill
    if goodwill.amount > total:
        return Balance(None, "영업권 장부금액이 합산 계정 금액 초과")
    amount = total - goodwill.amount
    detail = (f"본표 {describe(TOTAL)} · 차감 근거 {goodwill.detail} · "
              f"영업권 제외 {total:,} − {goodwill.amount:,} = {amount:,}원")
    return Balance(amount, detail, (rows[TOTAL], *goodwill.sources))
