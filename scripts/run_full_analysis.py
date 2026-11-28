import argparse
import pandas as pd

from src.audit_review import build_audit_reviews
from src.financial_metrics import calculate_metrics
from src.biotech_profile import build_focus_report
from src.report_writer import save_company_report

from scripts.run_company import main as run_company
from scripts.run_int02 import process_company
from src.int02_integration import merge_int02


def main():
    parser = argparse.ArgumentParser(
        description="BioAuditAnalyzer 2.1 통합 분석"
    )

    parser.add_argument(
        "--company",
        required=True,
        help="분석할 기업명"
    )

    parser.add_argument(
        "--year",
        type=int,
        required=True,
        help="분석 사업연도"
    )

    parser.add_argument(
        "--model",
        choices=[
            "unknown",
            "license",
            "manufacturing",
            "mixed"
        ],
        default="unknown"
    )

    args = parser.parse_args()

    # 1. 기존 기업 분석 실행
    print("\n[1/3] 기본 재무분석 실행", flush=True)

    company, raw_path = run_company([
        "--company",
        args.company,
        "--year",
        str(args.year),
        "--model",
        args.model
    ])

    # 2. 무형자산 변동 분석 및 보고서 반영
    print("\n[2/3] INT-02 분석 실행", flush=True)

    screen_path = process_company(
        company, args.year, raw_path=raw_path
    )

    print("\n[3/3] INT-02 위험·PBC 통합", flush=True)

    risk, pbc = merge_int02(
        company,
        args.year,
        business_model=args.model,
        screen_path=screen_path
    )

    # 최종 INT-02 병합 결과로 보고서와 감사 검토 근거를 함께 갱신한다.
    raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    scope = raw_path.stem.split("_")[-2]
    metrics, details = calculate_metrics(raw, company, args.year, scope,
                                         with_details=True)
    report_path = raw_path.parent.parent / "reports" / (
        raw_path.stem.removesuffix("_raw") + "_report.md")
    receipt = next((value for value in raw.get("rcept_no", []) if value), None)
    reviews = build_audit_reviews(raw, risk, pbc, company=company, year=args.year,
                                  scope=scope, raw_path=raw_path)
    save_company_report(
        metrics, build_focus_report(metrics, args.model), risk, pbc, args.model,
        report_path, receipt_no=receipt, metric_details=details,
        audit_reviews=reviews)
    process_company(company, args.year, raw_path=raw_path)

    print("\nBioAuditAnalyzer 통합 분석 완료!")


if __name__ == "__main__":
    main()
