import argparse

from scripts.run_company import main as run_company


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

    run_company([
        "--company", args.company, "--year", str(args.year), "--model", args.model
    ])
    print("\nBioAuditAnalyzer 통합 분석 완료")


if __name__ == "__main__":
    main()
