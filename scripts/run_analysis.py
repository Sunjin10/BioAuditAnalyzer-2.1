
from pathlib import Path
import pandas as pd

from src.financial_metrics import calculate_metrics
from src.intangible_accounts import METRIC
from src.risk_engine import build_risk_report
from src.pbc_engine import build_pbc_report


# 프로젝트 및 출력 폴더
PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "outputs"


def load_csv(filename):
    """저장된 CSV 파일 읽기"""
    path = OUTPUT_DIR / filename

    if not path.exists():
        raise FileNotFoundError(f"파일 없음: {path}")

    return pd.read_csv(path, encoding="utf-8-sig")


def prepare_metrics():
    """기업별 위험 탐지 입력 데이터 구성"""

    kpis = load_csv("financial_kpis_2025.csv")
    growth = load_csv("financial_growth_2025.csv")
    inventory = load_csv("inventory_analysis.csv")

    # 재고자산 증가율
    inventory_growth = growth.loc[
        growth["계정"] == "재고자산",
        ["기업", "증가율(%)", "재무제표 기준"]
    ].rename(columns={
        "증가율(%)": "재고증가율(%)"
    })

    # 세 데이터 결합
    metrics = (
        kpis[["기업", "매출증가율(%)"]]
        .merge(
            inventory_growth,
            on="기업",
            validate="one_to_one"
        )
        .merge(
            inventory[
                ["기업", "2024년 회전율", "2025년 회전율"]
            ],
            on="기업",
            validate="one_to_one"
        )
    )

    if metrics.empty:
        raise ValueError("분석할 기업 데이터 없음")

    if metrics.isna().any().any():
        raise ValueError("위험 탐지 입력 데이터에 결측값 포함")

    # 요약 CSV의 무형자산 계정명만으로 영업권 포함 여부 확인 불가
    ratios = []
    scopes = metrics.pop("재무제표 기준").str.extract(r"\((CFS|OFS)\)", expand=False)
    for company, scope in zip(metrics["기업"], scopes):
        path = OUTPUT_DIR / f"{company}_2025_{scope}_raw.csv"
        if pd.isna(scope) or not path.exists():
            ratios.append(None)
            continue
        raw = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
        frame = calculate_metrics(raw, company, 2025, scope)
        ratios.append(frame.iloc[0][METRIC])
    metrics[METRIC] = ratios
    return metrics


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 분석 입력 데이터 준비
    metrics = prepare_metrics()

    # 2. 감사 검토 신호 탐지
    risk_report = build_risk_report(metrics)

    # 3. PBC 추천
    pbc_report = build_pbc_report(risk_report)

    # 4. 기존 분석 결과와 비교
    old_path = OUTPUT_DIR / "audit_risk_report.csv"

    if old_path.exists():
        old_report = pd.read_csv(
            old_path, encoding="utf-8-sig"
        )

        old_keys = set(zip(
            old_report["기업"], old_report["규칙"]
        ))
        new_keys = set(zip(
            risk_report["기업"], risk_report["규칙"]
        ))

        # 합계 미확인 기업은 과거 INT-01 판정과 비교 불가
        for company in metrics.loc[metrics[METRIC].isna(), "기업"]:
            old_keys.discard((company, "INT-01"))
            print(f"{company}: 무형자산·영업권 비중 계산 불가, INT-01 비교 제외")

        if old_keys != new_keys:
            raise AssertionError(
                f"탐지 결과 차이: "
                f"기존에만 있음={old_keys - new_keys}, "
                f"신규에만 있음={new_keys - old_keys}"
            )

        print("기존 탐지 결과와 비교 검증 통과")

    # 5. 분석 결과 저장
    metrics.to_csv(
        OUTPUT_DIR / "engine_inputs_2025.csv",
        index=False, encoding="utf-8-sig"
    )

    risk_report.to_csv(
        OUTPUT_DIR / "audit_risk_report_final.csv",
        index=False, encoding="utf-8-sig"
    )

    pbc_report.to_csv(
        OUTPUT_DIR / "pbc_request_list_final.csv",
        index=False, encoding="utf-8-sig"
    )

    print("분석 기업:", len(metrics), "개")
    print("검토 신호:", len(risk_report), "건")
    print("추천 PBC:", len(pbc_report), "건")
    print("최종 보고서 저장 완료!")


if __name__ == "__main__":
    main()
