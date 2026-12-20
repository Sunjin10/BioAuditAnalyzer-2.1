"""저장된 공시를 기존 분석 엔진으로 재계산해 웹 열람용 파일 생성"""
import argparse
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from scripts.run_int02 import process_company
from src.audit_review import build_audit_reviews
from src.biotech_pbc import build_biotech_pbc_report
from src.biotech_profile import build_focus_report
from src.biotech_risk import build_biotech_risk_report
from src.financial_metrics import calculate_metrics
from src.int02_integration import merge_int02
from src.report_writer import save_company_report

ROOT = Path(__file__).resolve().parents[1]
MODELS = {"알테오젠": "license", "대웅제약": "manufacturing",
          "유한양행": "mixed", "셀트리온": "mixed"}


def records(frame):
    # pandas에서 계산 불가 값을 JSON null로 직렬화
    return json.loads(frame.to_json(orient="records", force_ascii=False))



def build_financial_statements(raw, year):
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
            shifted, "", period_year, "", with_details=True)
        ratios.append({"year": period_year,
                       "values": records(frame)[0], "details": details})
    return {"years": [value for value, _ in periods],
            "groups": statements, "ratios": ratios}

def build_dashboard(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "app.js"):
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
        raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False,
                          encoding="utf-8-sig")
        metrics, details = calculate_metrics(raw, company, year, scope,
                                             with_details=True)
        focus = build_focus_report(metrics, business_model=model)
        risk = build_biotech_risk_report(metrics, business_model=model)
        pbc = build_biotech_pbc_report(risk, business_model=model)
        prefix = raw_path.stem.removesuffix("_raw")
        receipt = next((value for value in raw.get("rcept_no", []) if value), None)

        # 기존 INT-02 실행기와 병합기로 웹과 명령행의 판정 통일
        with tempfile.TemporaryDirectory() as folder:
            output_dir = Path(folder) / "outputs"
            output_dir.mkdir()
            report_path = Path(folder) / "reports" / f"{prefix}_report.md"
            report_path.parent.mkdir()
            report_path.write_text("", encoding="utf-8")
            temp_raw = output_dir / raw_path.name
            shutil.copyfile(raw_path, temp_raw)
            for suffix, frame in (("metrics", metrics), ("risk", risk), ("pbc", pbc)):
                frame.to_csv(output_dir / f"{prefix}_{suffix}.csv",
                             index=False, encoding="utf-8-sig")
            screen_path = process_company(company, year, raw_path=temp_raw)
            risk, pbc = merge_int02(company, year, business_model=model,
                                   screen_path=screen_path)
            screen = pd.read_csv(screen_path, encoding="utf-8-sig")
            reviews = build_audit_reviews(
                raw, risk, pbc, company=company, year=year, scope=scope,
                raw_path=raw_path)
            save_company_report(metrics, focus, risk, pbc, model, report_path,
                                receipt_no=receipt, metric_details=details, audit_reviews=reviews)
            # 최종 보고서에도 원본 금액 기반 INT-02 상세 내역 유지
            process_company(company, year, raw_path=temp_raw)
            for path in output_dir.glob("*.csv"):
                shutil.copyfile(path, downloads / path.name)
            shutil.copyfile(report_path, downloads / report_path.name)
            (downloads / f"{prefix}_audit_review.json").write_text(
                json.dumps(reviews, ensure_ascii=False, indent=2, allow_nan=False),
                encoding="utf-8")

        companies.append({
            "id": prefix, "name": company, "year": year, "scope": scope,
            "business": content["businesses"][company],
            "financials": build_financial_statements(raw, year),
            "model": model, "metrics": records(metrics)[0], "details": details,
            "focus": records(focus), "risk": records(risk), "pbc": records(pbc),
            "auditReviews": reviews,
            "intangible": records(screen)[0], "receipt": receipt,
            "rawSha256": hashlib.sha256(raw_path.read_bytes()).hexdigest(),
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
