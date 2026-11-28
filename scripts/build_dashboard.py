"""저장된 공시를 기존 분석 엔진으로 재계산해 웹 열람용 파일을 만든다."""
import argparse
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from scripts.run_int02 import process_company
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
    # pandas가 계산 불가 값을 JSON null로 직렬화한다.
    return json.loads(frame.to_json(orient="records", force_ascii=False))


def build_dashboard(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "style.css", "app.js"):
        shutil.copyfile(ROOT / "web" / name, destination / name)
    downloads = destination / "downloads"
    downloads.mkdir(exist_ok=True)
    companies = []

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

        # 기존 INT-02 실행기와 병합기를 사용해 웹과 명령행의 판정을 맞춘다.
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
            save_company_report(metrics, focus, risk, pbc, model, report_path,
                                receipt_no=receipt, metric_details=details)
            # 최종 보고서에도 원본 금액 기반 INT-02 상세를 유지한다.
            process_company(company, year, raw_path=temp_raw)
            for path in output_dir.glob("*.csv"):
                shutil.copyfile(path, downloads / path.name)
            shutil.copyfile(report_path, downloads / report_path.name)

        companies.append({
            "id": prefix, "name": company, "year": year, "scope": scope,
            "model": model, "metrics": records(metrics)[0], "details": details,
            "focus": records(focus), "risk": records(risk), "pbc": records(pbc),
            "intangible": records(screen)[0], "receipt": receipt,
            "rawSha256": hashlib.sha256(raw_path.read_bytes()).hexdigest(),
            "sourceUrl": (f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}"
                          if receipt else None),
        })

    if not companies:
        raise ValueError("웹에 표시할 원본 CSV가 없습니다.")
    payload = {"builtAt": datetime.now(timezone.utc).isoformat(),
               "companies": companies}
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
