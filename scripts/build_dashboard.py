"""저장된 공시를 기존 분석 엔진으로 재계산해 웹 열람용 파일 생성"""
import argparse
import csv
import hashlib
import json
import shutil
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import mistune
import pandas as pd

from scripts.company_analysis import MODELS, analyze_company
from src.financial_metrics import calculate_metrics, get_amount

ROOT = Path(__file__).resolve().parents[1]
WEB_ASSETS = ("index.html", "style.css", "app.js", "notes.js")


def records(frame):
    # pandas에서 계산 불가 값을 JSON null로 직렬화
    return json.loads(frame.to_json(orient="records", force_ascii=False))



def build_financial_statements(raw, year, scope=None):
    """2025년 보고서의 비교표시 열을 연도별 본표로 제공"""
    periods = [(year - 2, "bfefrmtrm_amount"),
               (year - 1, "frmtrm_amount"), (year, "thstrm_amount")]
    groups = {"income": ("IS", "CIS"), "balance": ("BS",), "cash": ("CF",)}
    statements = {}
    for group, candidates in groups.items():
        statement = next((code for code in candidates
                          if raw["sj_div"].eq(code).any()), candidates[0])
        selected = raw.loc[raw["sj_div"].eq(statement)]
        rows = []
        for index, row in selected.iterrows():
            values = {}
            for period_year, field in periods:
                text = str(row.get(field, "")).strip().replace(",", "")
                if text in ("", "-", "nan", "None"):
                    values[str(period_year)] = None
                    continue
                if text.startswith("(") and text.endswith(")"):
                    text = "-" + text[1:-1]
                try:
                    amount = Decimal(text)
                except InvalidOperation:
                    raise ValueError(f"{row['account_nm']}: 금액 형식 확인 필요") from None
                if not amount.is_finite():
                    raise ValueError(f"{row['account_nm']}: 유효하지 않은 금액")
                # 원 단위 정밀도와 주당이익 소수 자릿수 유지
                values[str(period_year)] = format(amount, "f")
            per_share = ("주당" in row["account_nm"]
                         or "PerShare" in row["account_id"])
            rows.append({"id": str(index), "name": row["account_nm"],
                         "accountId": row["account_id"],
                         "detail": row.get("account_detail", ""),
                         "unit": "원/주" if per_share else "원",
                         "values": values})
        statements[group] = {"statement": statement, "rows": rows}

    ratios = []
    for period_year, field in periods:
        shifted = raw.copy()
        shifted["thstrm_amount"] = raw.get(field, pd.Series("", index=raw.index))
        shifted["thstrm_nm"] = raw.get(field.replace("_amount", "_nm"), "")
        previous_field = {year: "frmtrm_amount",
                          year - 1: "bfefrmtrm_amount"}.get(period_year)
        shifted["frmtrm_amount"] = raw.get(
            previous_field, pd.Series("", index=raw.index))
        shifted["bfefrmtrm_amount"] = (
            raw.get("bfefrmtrm_amount", pd.Series("", index=raw.index))
            if period_year == year else ""
        )
        frame, details = calculate_metrics(
            shifted, "", period_year, scope, with_details=True)
        ratios.append({"year": period_year,
                       "values": records(frame)[0], "details": details})
    return {"years": [value for value, _ in periods],
            "groups": statements, "ratios": ratios}


def publish_daewoong_case(destination, prefix, receipt, raw_sha):
    """수동 검토에 사용한 연결 공시와 원본 파일이 모두 일치할 때만 게시"""
    if (prefix != "대웅제약_2025_CFS" or receipt != "20260318001528"
            or raw_sha != "60395d259eebe0a61852e3e6343248779b855b509c75f58bd01e65cde2a60620"):
        return None

    case = ROOT / "docs" / "case_study_daewoong_2025.md"
    markdown = case.read_text(encoding="utf-8")
    for name in ("inventory", "intangibles", "development"):
        filename = f"{prefix}_{name}_notes.csv"
        shutil.copyfile(ROOT / "outputs" / filename, destination / "downloads" / filename)
    render = mistune.create_markdown(escape=True, plugins=["table"])
    body = render(markdown.replace("](../outputs/", "](./downloads/"))
    filename = "daewoong-2025.html"
    html = f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>대웅제약 2025년 연결 공시 분석 · BioAuditAnalyzer</title>
<link rel="stylesheet" href="./style.css"></head>
<body><main class="case-study">
<a href="./#{prefix}/overview">← 대웅제약 기업 분석</a>
<article>{body}</article>
</main></body></html>
"""
    (destination / filename).write_text(html, encoding="utf-8")
    return filename


def manual_note_data(downloads, prefix, receipt, raw):
    """대웅제약 수동 대사표의 천 원 단위와 손상차손 공란 유지"""
    def read(name):
        path = downloads / f"{prefix}_{name}_notes.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            items = list(csv.DictReader(stream))
        if not items or any(row["공시접수번호"] != receipt or row["범위"] != "연결(CFS)"
                            for row in items):
            raise ValueError(f"{name} 수동 검토 자료의 공시 범위 확인 필요")
        return items

    inventory = read("inventory")
    balances = [row for row in inventory if row["구분"] == "순장부금액"]
    total, = [r for r in balances if r["항목"] == "합계"]
    components = [r for r in balances if r["항목"] != "합계"]
    cost, = [r for r in inventory if r["항목"] == "비용으로 인식한 재고자산의 금액"]
    assets = read("intangibles")
    combined = raw.loc[(raw["sj_div"] == "BS") &
                       (raw["account_id"] == "ifrs-full_IntangibleAssetsAndGoodwill")]
    projects = read("development")
    trial, = [r for r in projects if "DWP16001304" in r["공시 항목"]]
    periods = []
    for year, field in ((2024, "frmtrm_amount"), (2025, "thstrm_amount")):
        by_name = {r["항목"]: r for r in assets if r["연도"] == str(year)}
        development = by_name["개발비"]
        periods.append({
            "year": year,
            "inventory": int(total[f"{year}년 금액"]),
            "allowanceRate": -int(total[f"{year}년 평가충당금"]) * 100 / int(total[f"{year}년 총장부금액"]),
            "combinedWon": int(combined[field].item()),
            "intangibles": int(by_name["무형자산 합계"]["기말"]),
            "development": {k: int(development[k]) for k in ("기초", "취득", "상각", "손상", "기말")},
            "projectGap": sum(int(r[f"{year}년 순장부금액"]) for r in projects) - int(development["기말"]),
            "costGapWon": int(cost[f"{year}년 금액"]) * 1000 - get_amount(raw, "매출원가", field),
        })
    return {
        "periods": periods, "source": total["KIND 원문"],
        "changes": [{"name": r["항목"], "delta": int(r["증감액"])} for r in components],
        "trial": {"id": trial["공시 항목"].split("_")[0], "reason": trial["2025년 손상 사유"],
                  "gross": int(trial["2025년 총장부금액"]), "loss": int(trial["2025년 손상차손"]),
                  "net": int(trial["2025년 순장부금액"])},
    }


def build_dashboard(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for name in WEB_ASSETS:
        shutil.copyfile(ROOT / "web" / name, destination / name)
    downloads = destination / "downloads"
    downloads.mkdir(exist_ok=True)
    companies = []
    content = json.loads((ROOT / "web" / "content.json").read_text(encoding="utf-8"))

    for raw_path in sorted((ROOT / "outputs").glob("*_raw.csv")):
        company, year_text, scope = raw_path.stem.removesuffix("_raw").rsplit("_", 2)
        if company not in MODELS:
            continue
        year = int(year_text)
        model = MODELS[company]
        prefix = raw_path.stem.removesuffix("_raw")
        report_path = downloads / f"{prefix}_report.md"
        result = analyze_company(raw_path, company, year, scope, model, downloads, report_path)
        receipt = result["receipt"]
        shutil.copyfile(raw_path, downloads / raw_path.name)
        (downloads / f"{prefix}_audit_review.json").write_text(
            json.dumps(result["reviews"], ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8")

        raw_sha = hashlib.sha256(raw_path.read_bytes()).hexdigest()
        manual = publish_daewoong_case(destination, prefix, receipt, raw_sha)
        companies.append({
            "id": prefix, "name": company, "year": year, "scope": scope,
            "business": content["businesses"][company],
            "financials": build_financial_statements(result["raw"], year, scope),
            "model": model, "metrics": records(result["metrics"])[0], "details": result["details"],
            "focus": records(result["focus"]), "risk": records(result["risk"]), "pbc": records(result["pbc"]),
            "auditReviews": result["reviews"], "evaluations": records(result["evaluations"]),
            "intangible": records(result["screen"])[0], "receipt": receipt,
            "rawSha256": raw_sha,
            "manualCase": manual,
            "notes": manual_note_data(downloads, prefix, receipt, result["raw"]) if manual else None,
            "inventoryWon": [get_amount(result["raw"], "재고자산", field)
                             for field in ("frmtrm_amount", "thstrm_amount")],
            "sourceUrl": (f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}"
                          if receipt else None),
        })

    if not companies:
        raise ValueError("웹에 표시할 원본 CSV 없음")
    payload = {"builtAt": datetime.now(timezone.utc).isoformat(),
               "companies": companies, "standards": content["standards"],
               "ruleStandards": content["ruleStandards"]}
    (destination / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
        encoding="utf-8"
    )
    print(f"웹 생성 완료 · {len(companies)}개 기업 · {destination}")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, default=ROOT / "web" / "dist")
    build_dashboard(parser.parse_args().destination)
