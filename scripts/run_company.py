
import argparse
import re
from getpass import getpass
from pathlib import Path

from src.dart_client import (
    get_corp_list,
    find_company,
    get_financial_statements
)

from scripts.company_analysis import analyze_company


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="BioAuditAnalyzer 2.1 기업별 공시 조회"
    )

    parser.add_argument(
        "--company",
        required=True,
        help="분석할 기업명"
    )

    parser.add_argument(
        "--year",
        type=int,
        default=2025,
        help="사업연도"
    )

    parser.add_argument(
    "--model",
    choices=["unknown", "license", "manufacturing", "mixed"],
    default="unknown",
    help="제약·바이오 사업모델"
    )
    
    args = parser.parse_args(argv)

    # 인증키는 코드에 저장하지 않음
    api_key = getpass("OpenDART API 키 입력: ")

    print("\n기업 정보 조회 중")

    corp_df = get_corp_list(api_key)

    company = find_company(
        corp_df,
        args.company
    )

    print("기업명:", company["corp_name"])
    print("기업고유번호:", company["corp_code"])
    print("종목코드:", company["stock_code"])

    # 재무제표 자동 수집
    fs, fs_div = get_financial_statements(
        api_key,
        company["corp_code"],
        args.year
    )

    print("\n재무제표 수집 성공!")
    print("사업연도:", args.year)
    print(
        "재무제표 기준:",
        "연결" if fs_div == "CFS" else "별도"
    )
    print("수집 계정 수:", len(fs))

    # 파일 저장
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    safe_name = re.sub(
        r"[^0-9A-Za-z가-힣_-]+",
        "_",
        company["corp_name"]
    )

    output_path = (
        OUTPUT_DIR /
        f"{safe_name}_{args.year}_{fs_div}_raw.csv"
    )

    fs.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    report_path = PROJECT_ROOT / "reports" / f"{safe_name}_{args.year}_{fs_div}_report.md"
    result = analyze_company(output_path, company["corp_name"], args.year, fs_div,
                             args.model, OUTPUT_DIR, report_path)
    for key, title in (("focus", "사업모델별 중점 검토항목"), ("evaluations", "규칙별 평가 결과"),
                       ("risk", "추가 검토 신호"), ("pbc", "사업모델별 확인자료 추천")):
        frame = result[key]
        print(f"\n[{title}]")
        print("해당 항목 없음" if frame.empty else frame.to_string(index=False))
    print("\n기업별 분석 보고서 저장 완료:", report_path)
    print("\n[자동 계산 재무지표]")
    print(result["metrics"].round(2).T.to_string(header=False))
    print("\n분석 CSV 저장 완료:", OUTPUT_DIR)

    # 주요 계정 일부 출력
    print("\n[재무제표 미리보기]")

    columns = [
        "sj_nm",
        "account_nm",
        "thstrm_amount",
        "frmtrm_amount"
    ]

    print(fs.reindex(columns=columns).head(10).to_string(index=False))

    return company["corp_name"], output_path


if __name__ == "__main__":
    main()
