import argparse
from pathlib import Path
from decimal import Decimal
import pandas as pd

from src.intangible_accounts import METRIC
from src.intangible_change import analyze_intangible_change
from src.rule_evaluation import EOK, status

START = "<!-- INT02_START -->"
END = "<!-- INT02_END -->"


def format_number(value, unit="%"):
    if value is None:
        return "계산 불가"
    if unit == "억 원":
        value = Decimal(value) / EOK
    return f"{value:,.2f}{unit}"


def update_report(report_path, section):
    original = report_path.read_text(encoding="utf-8")

    if START in original:
        if END not in original:
            raise ValueError("보고서 INT-02 구역 표시 오류")

        before, remaining = original.split(START, 1)
        _, after = remaining.split(END, 1)

        updated = (
            before.rstrip() + "\n\n" +
            START + "\n" + section + "\n" + END +
            after
        )
    else:
        updated = (
            original.rstrip() + "\n\n" +
            START + "\n" + section + "\n" + END + "\n"
        )

    report_path.write_text(updated, encoding="utf-8")


def process_company(company, year, *, raw_path=None):
    if raw_path is None:
        files = list(Path("outputs").glob(f"{company}_{year}_*_raw.csv"))
        if len(files) != 1:
            raise ValueError(f"{company}: 원본 CSV {len(files)}개 발견")
        raw_path = files[0]

    output_dir = raw_path.parent
    report_dir = output_dir.parent / "reports"
    prefix = raw_path.stem.removesuffix("_raw")
    fs_div = prefix.rsplit("_", 1)[-1]

    raw = pd.read_csv(
        raw_path,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    result = analyze_intangible_change(raw, scope=fs_div, year=year)

    # 기존 프로그램의 저장 비율과 교차 검증
    metrics_path = output_dir / (
        f"{prefix}_metrics.csv"
    )

    metrics = pd.read_csv(
        metrics_path,
        encoding="utf-8-sig"
    )

    if len(metrics) != 1:
        raise ValueError(f"{company}: 재무지표 행 수 확인 필요")

    saved = metrics.iloc[0][METRIC]
    ratio = result["ratio"]
    if pd.isna(saved) != (ratio is None) or (
        ratio is not None and abs(Decimal(str(saved)) - ratio) >= Decimal("0.02")
    ):
        raise ValueError(f"{company}: 기존 영업권 제외 무형자산 비중과 불일치, 기본 분석 재실행 필요")

    screen_path = export_intangible(company, year, fs_div, output_dir, prefix, result)
    append_intangible_section(report_dir / f"{prefix}_report.md", result)
    return screen_path


def export_intangible(company, year, fs_div, output_dir, prefix, result):
    ratio = result["ratio"]
    # 1. 원본 금액 기반 분석 결과 CSV
    screen = pd.DataFrame([{
        "기업": company,
        "사업연도": year,
        "재무제표기준": fs_div,
        "당기 영업권 제외 무형자산(원)": result["current"],
        "전기 영업권 제외 무형자산(원)": result["previous"],
        "증감액(원)": result["change"],
        "증감률(%)": result["change_rate"],
        "총자산대비비중(%)": ratio,
        "INT-01": status(result["int01"]),
        "INT-02": status(result["int02"]),
        "당기 산출 근거": result["current_detail"],
        "전기 산출 근거": result["previous_detail"],
    }])

    screen_path = output_dir / f"{prefix}_intangible_screen.csv"

    screen.to_csv(
        screen_path,
        index=False,
        encoding="utf-8-sig"
    )

    # 2. INT-02 발생 시 추가 PBC 생성
    pbc_columns = [
        "기업", "규칙", "요청자료",
        "검증목적", "검증절차"
    ]

    pbc_rows = []

    if result["int02"]:
        pbc_rows = [
            {
                "기업": company,
                "규칙": "INT-02",
                "요청자료": "영업권 제외 무형자산 증감명세서",
                "검증목적": "당기 증가 원인 및 잔액 구성 파악",
                "검증절차": (
                    "기초잔액, 취득, 처분, 상각, "
                    "손상, 사업결합 등 변동내역 대사"
                ),
            },
            {
                "기업": company,
                "규칙": "INT-02",
                "요청자료": (
                    "주요 증가분의 계약서·취득증빙 및 "
                    "해당 시 개발비 자산화 근거"
                ),
                "검증목적": "주요 증가분의 인식 적정성 검토",
                "검증절차": (
                    "증가 유형별 증빙 확인 및 "
                    "관련 회계기준 검토"
                ),
            },
        ]

    pd.DataFrame(
        pbc_rows,
        columns=pbc_columns
    ).to_csv(
        output_dir / f"{prefix}_intangible_pbc.csv",
        index=False,
        encoding="utf-8-sig"
    )

    return screen_path


def append_intangible_section(report_path, result):
    ratio = result["ratio"]
    if not report_path.exists():
        raise FileNotFoundError(report_path)

    if result["int02"] is None:
        opinion = ("전기 잔액 0원으로 증감률 계산 불가" if result["previous"] == 0
                   else "당기 또는 전기 잔액 확인 필요")
    elif result["int02"]:
        opinion = "영업권 제외 무형자산의 증가 구성 및 인식 근거 추가 확인"
    else:
        opinion = "설정된 INT-02 증가 조건 미충족"

    section = f"""## 영업권 제외 무형자산 분석 (INT-01·INT-02)

| 검토 항목 | 결과 |
|---|---:|
| 당기 잔액 | {format_number(result["current"], "억 원")} |
| 전기 잔액 | {format_number(result["previous"], "억 원")} |
| 증감액 | {format_number(result["change"], "억 원")} |
| 증감률 | {format_number(result["change_rate"])} |
| 영업권 제외 무형자산 비중 | {format_number(ratio)} |
| INT-01 | {status(result["int01"])} |
| INT-02 | {status(result["int02"])} |

- 당기 산출 근거 · {result["current_detail"]}
- 전기 산출 근거 · {result["previous_detail"]}

**INT-02 검토 의견:** {opinion}

**확인자료 추천** · {
    "영업권 제외 무형자산 증감명세서, 주요 증가분 증빙"
    if result["int02"]
    else "INT-02에 따른 추가 확인자료 없음"
}

*INT-02의 100억 원 및 5% 기준은 학습용 임계값으로,
감사상 중요성이나 회계오류 여부를 의미하지 않음*
"""

    update_report(report_path, section)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--company",
        nargs="+",
        required=True
    )
    parser.add_argument(
        "--year",
        type=int,
        required=True
    )

    args = parser.parse_args()

    for company in args.company:
        process_company(company, args.year)

    print("\nINT-02 분석 및 보고서 반영 완료!")


if __name__ == "__main__":
    main()
