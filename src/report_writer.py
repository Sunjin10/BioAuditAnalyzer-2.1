
from pathlib import Path
from numbers import Real

import pandas as pd

from src.rule_evaluation import evaluate_rules


def format_value(value):
    """보고서 표시 형식 지정"""
    if pd.isna(value):
        return "계산 불가"

    if isinstance(value, Real) and not isinstance(value, bool):
        return f"{value:,.2f}"

    return str(value).replace("|", "\\|").replace("\n", " ")


def markdown_table(df, columns):
    """DataFrame을 Markdown 표로 변환"""
    if df.empty:
        return "해당 항목 없음\n"

    missing = set(columns) - set(df.columns)

    if missing:
        raise ValueError(f"보고서 필수 열 누락: {missing}")

    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join(
        ["---"] * len(columns)
    ) + " |"

    rows = []

    for _, row in df.iterrows():
        values = [
            format_value(row[col]) for col in columns
        ]
        rows.append("| " + " | ".join(values) + " |")

    return "\n".join([header, separator] + rows) + "\n"


def save_company_report(
    metrics_df,
    focus_df,
    risk_df,
    pbc_df,
    business_model,
    output_path,
    receipt_no=None,
    metric_details=None,
    audit_reviews=None,
    evaluations=None
):
    """기업별 재무분석 및 회계 검토 결과를 Markdown으로 저장"""

    if len(metrics_df) != 1:
        raise ValueError("한 기업의 분석 결과만 입력 가능")

    row = metrics_df.iloc[0]

    company = str(row["기업"])
    year = int(row["사업연도"])
    fs_div = str(row["재무제표기준"])

    fs_name = {
        "CFS": "연결재무제표",
        "OFS": "별도재무제표"
    }.get(fs_div, fs_div)

    # 기본 재무지표를 세로형 표로 변환
    metadata = {"기업", "사업연도", "재무제표기준"}

    metric_rows = [
        {"지표": col, "값": row[col]}
        for col in metrics_df.columns
        if col not in metadata
    ]

    metric_columns = ["지표", "값"]
    if metric_details is not None:
        for item in metric_rows:
            item["계산 근거·불가 이유"] = metric_details.get(
                item["지표"], "계산 근거 미제공"
            )
        metric_columns.append("계산 근거·불가 이유")

    metric_table = markdown_table(
        pd.DataFrame(metric_rows),
        metric_columns
    )

    focus_table = markdown_table(
        focus_df,
        ["검토항목", "재무지표", "지표값", "계산상태", "검증목적"]
    )

    if evaluations is None:
        evaluations = evaluate_rules(row, metric_details)
    evaluation_table = markdown_table(evaluations, evaluations.columns)

    risk_table = markdown_table(
        risk_df,
        ["규칙", "검토우선순위", "검토 신호", "근거", "관련 기준"]
    )

    pbc_table = markdown_table(
        pbc_df.rename(columns={"요청자료": "확인자료", "검증목적": "회계 검토 목적"}),
        ["규칙", "추천유형", "확인자료", "적용조건", "회계 검토 목적", "검증절차"]
    )

    # 원본 사업보고서 추적 정보
    source_detail = ""

    if receipt_no:
        source_detail = (
            f"- DART 접수번호: {receipt_no}\n"
            f"- 공시 원문: "
            f"https://dart.fss.or.kr/dsaf001/main.do"
            f"?rcpNo={receipt_no}\n"
        )

    report = f"""# {company} | {year}년 재무분석 및 회계 검토 보고서

## 1. 분석 개요

- 기업: {company}
- 사업연도: {year}
- 재무제표 기준: {fs_name}
- 사업모델 설정: {business_model}
- 데이터 출처: 금융감독원 OpenDART, 사업보고서
{source_detail}
공개 재무정보 기반 학습용 분석

## 2. 주요 재무지표

{metric_table}
## 3. 사업모델별 중점 검토항목

{focus_table}
## 4. 규칙별 평가 결과

{evaluation_table}
기준 충족 규칙만 추가 검토 신호와 확인자료 추천에 반영. 계산 불가는 회계오류나 정상 여부에 대한 판단을 의미하지 않음

### 추가 검토 신호

{risk_table}
탐지된 신호 수: {len(risk_df)}건

검토 신호가 없어도 회계위험이 존재할 수 있음

## 5. 확인자료 추천 및 검증절차(PBC)

{pbc_table}
추천 자료 항목 수: {len(pbc_df)}건

추천 확인자료는 실제로 수령하거나 검증한 감사증거가 아님

## 6. 분석의 한계

1. 실제 감사의견을 제시하거나 회계오류를 판정하지 않음
2. 탐지 기준은 학습용 임계값으로, 공식 감사위험 판정 기준이 아님
3. 사업모델은 사용자가 지정하며 자동 검증하지 않음
4. 공개 재무제표만으로 계약조건, LOT별 유효기간,
   개발비 자산화의 적정성 등 확정 불가
5. 실제 감사에서는 자료의 완전성·정확성 및
   충분하고 적합한 감사증거의 확보 여부 별도 검토 필요
"""

    if audit_reviews is not None:
        report += audit_review_section(audit_reviews)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")

    return path



def audit_review_section(reviews):
    """다운로드용 보고서에도 웹과 동일한 근거·미확인 원인·증빙 포함"""
    parts = ["\n## 추가 검토 신호별 회계 검토 근거\n",
             "원본 수치, 주석 확인 내용, 가능한 설명, 원인 판단 상태 구분\n"]
    for review in reviews:
        parts.extend([
            f"### {review['rule']} · {review['company']}\n",
            f"- 관찰된 변화 · {review['fact']}",
            f"- 원인 판단 상태 · {review['causeStatus']}",
            f"- 회계 쟁점 · {review['issue']}",
            f"- 관련 기준 · {review['standards']}",
            f"- 자료 · {review['year']}년 · {review['scope']} · 접수번호 {review['receipt']}",
        ])
        if review["reportUrl"]:
            parts.append(f"- [사업보고서 원문]({review['reportUrl']})")
        inputs = [{
            "계정": item["accountName"], "표준 ID": item["accountId"],
            "본표": item["statement"],
            "원본 금액": " / ".join(
                f"{amount['period']} {amount['value'] or '미확인'}"
                for amount in item["amounts"]),
            "통화": item["currency"],
        } for item in review["inputs"]]
        parts.append("\n" + markdown_table(pd.DataFrame(inputs),
                                          ["계정", "표준 ID", "본표", "원본 금액", "통화"]))
        parts.append("\n**연결한 사업보고서·주석**\n")
        for section in review["sections"]:
            parts.append(f"- [{section['title']}]({section['url']}) · {section['status']}")
            if section.get("observation"):
                observation = section["observation"]
                parts.append("  " + observation["summary"])
                if snapshot := observation.get("kindSnapshot"):
                    parts.append(f"  - DART 주석 구간 SHA-256 · `{section['sha256']}`")
                    parts.append(f"  - 수동 검토 자료 · [KIND 사업보고서]({snapshot['url']}) · "
                                 f"{snapshot['filename']} · 전체 HTML SHA-256 · `{snapshot['sha256']}`")
        if not review["sections"]:
            parts.append("- 관련 주석 확인 대기")
        parts.append("\n**추가 확인할 증빙**\n")
        parts.append(markdown_table(pd.DataFrame(review["evidence"]),
                                    ["요청자료", "검증목적", "검증절차"]))
        parts.append("\n**가능한 대안적 설명 · 가설**\n")
        alternatives = pd.DataFrame(review["alternatives"]).rename(columns={
            "explanation": "가능한 설명", "evidence": "판별 자료",
            "challenge": "함께 확인할 반대 증거"})
        parts.append(markdown_table(alternatives,
                                    ["가능한 설명", "판별 자료", "함께 확인할 반대 증거"]))
        parts.append(f"\n원본 CSV SHA-256 · {review['rawSha256'] or '미확인'}\n")
    return "\n".join(parts)
