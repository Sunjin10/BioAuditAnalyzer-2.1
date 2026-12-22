"""검토 신호를 원본 계정, 확인한 공시 구역, 감사 질문과 증빙에 연결"""
import hashlib
import json
from pathlib import Path

from src.intangible_accounts import resolve_balance
from src.financial_metrics import ACCOUNT_MAP, get_account_row

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
RULE_ACCOUNTS = {
    "REV-01": {"매출액": ("thstrm_amount", "frmtrm_amount")},
    "INV-01": {"매출액": ("thstrm_amount", "frmtrm_amount"),
               "재고자산": ("thstrm_amount", "frmtrm_amount")},
    "INV-02": {"매출원가": ("thstrm_amount", "frmtrm_amount"),
               "재고자산": ("thstrm_amount", "frmtrm_amount", "bfefrmtrm_amount")},
    "INT-01": {"영업권 제외 무형자산": ("thstrm_amount",), "자산총계": ("thstrm_amount",)},
    "INT-02": {"영업권 제외 무형자산": ("thstrm_amount", "frmtrm_amount")},
}
PERIOD_NAMES = {"thstrm_amount": "당기", "frmtrm_amount": "전기",
                "bfefrmtrm_amount": "전전기"}
RULE_KINDS = {"REV-01": ("business", "revenue"), "INV-01": ("business", "inventory"),
              "INV-02": ("business", "inventory"),
              "INT-01": ("intangible",), "INT-02": ("intangible",)}
ISSUES = {
    "REV-01": "수익인식의 발생사실·기간귀속·변동대가와 계약자산의 적정성",
    "INV-01": "재고의 실재성·평가 및 매출과 재고 변동의 기간·범위 일치",
    "INV-02": "기초·기말 평균재고의 비교 가능성과 재고 원가·순실현가능가치 평가",
    "INT-01": "영업권·개발비·기타무형자산의 구분과 인식·상각·손상검토",
    "INT-02": "증가액의 취득·내부개발·사업결합 구분과 자산화·손상검토 근거",
}
ALTERNATIVES = {
    "REV-01": [
        {"explanation": "판매 물량·단가 상승 또는 신제품 매출 확대",
         "evidence": "품목·지역별 매출 명세와 출하·반품·단가 자료를 대사",
         "challenge": "매출이 늘어도 반품·할인 증가나 회수 지연이 동반되는지 확인"},
        {"explanation": "계약상 마일스톤 달성이나 라이선스 제공 시점의 집중",
         "evidence": "기술이전 주석과 계약·달성통지·수행의무 이행 증빙을 대사",
         "challenge": "달성 조건 미충족, 환불·추가 이행 조건 또는 수익인식 시점 차이가 있는지 확인"},
        {"explanation": "연결 범위·환율 또는 비교표시 변경의 영향",
         "evidence": "연결 범위 변동·회계정책 주석과 동일 범위·환율 기준 매출을 비교",
         "challenge": "범위를 맞춘 뒤에도 증가가 유지되는지 확인"},
    ],
    "inventory": [
        {"explanation": "신제품 출시·공급 대응을 위한 선제 생산이나 안전재고 확보",
         "evidence": "제품별 생산계획·확정 주문·재고 연령과 기말 이후 판매를 비교",
         "challenge": "예상 판매가 실현되지 않거나 유효기간 임박·장기체화가 늘었는지 확인"},
        {"explanation": "제품·원재료 구성, 단가 또는 매출원가 구성의 변화",
         "evidence": "재고 주석의 구성별 잔액과 원가·평가충당금 변동을 대사",
         "challenge": "평가충당금 감소나 원가배부 변경이 회전율을 왜곡하는지 확인"},
        {"explanation": "인수·연결 범위 또는 환율의 영향",
         "evidence": "신규 연결 재고와 관련 매출원가를 분리하고 환율 변동 영향을 대사",
         "challenge": "동일 범위 비교 후에도 회전 저하와 재고 누적이 지속되는지 확인"},
    ],
    "intangible": [
        {"explanation": "외부 기술도입·자산 취득 또는 사업결합",
         "evidence": "취득계약·대가 지급·취득가액 배분과 주석 증감표를 대사",
         "challenge": "권리 이전, 자산 구분과 측정 근거가 충분한지 확인"},
        {"explanation": "개발단계 지출의 자산화",
         "evidence": "프로젝트별 지출과 자산화 요건 충족 시점·승인·사업성 자료를 대사",
         "challenge": "요건 충족 전 지출이나 중단된 개발 프로젝트가 포함되는지 확인"},
        {"explanation": "상각·손상·처분·환율 등 여러 변동의 순효과",
         "evidence": "기초잔액부터 기말잔액까지 자산별 증감명세와 분개를 연결",
         "challenge": "총액의 순증가로 개별 자산의 손상 징후가 가려지는지 확인"},
    ],
}


def load_review_data():
    sources = DATA_DIR / "review_sources.json"
    observations = DATA_DIR / "review_observations.json"
    return (
        json.loads(sources.read_text(encoding="utf-8")) if sources.exists() else {},
        json.loads(observations.read_text(encoding="utf-8")) if observations.exists() else {},
    )


def source_rows(raw, account, periods, scope, year):
    """계정별 실제 사용 기간과 원본 행 연결"""
    if account != "영업권 제외 무형자산":
        row = get_account_row(raw, account)
        if row is None:
            raise ValueError(f"신호 산출 계정 {account}의 출처 확인 불가")
        method = ("표준계정 ID" if row["account_id"] in ACCOUNT_MAP[account][1]
                  else "정확한 계정명")
        return [(row, periods, method)]

    selected = {}
    for field in periods:
        balance = resolve_balance(raw, field, scope=scope, year=year)
        if balance.amount is None:
            raise ValueError(balance.detail)
        for row in balance.sources:
            _, fields, methods = selected.setdefault(row["account_id"], (row, [], []))
            fields.append(field)
            methods.append(f"{PERIOD_NAMES[field]} {balance.detail}")
    return [(row, fields, " / ".join(methods)) for row, fields, methods in selected.values()]


def build_audit_reviews(raw, risk, pbc, *, company, year, scope,
                        raw_path=None, sources=None, observations=None):
    if sources is None or observations is None:
        saved_sources, saved_observations = load_review_data()
        sources = saved_sources if sources is None else sources
        observations = saved_observations if observations is None else observations
    if scope not in ("CFS", "OFS"):
        raise ValueError("재무제표 기준은 CFS 또는 OFS만 허용")
    if "bsns_year" in raw:
        years = set(raw["bsns_year"].dropna().astype(str)) - {""}
        if years and years != {str(year)}:
            raise ValueError("원본 자료와 분석 사업연도 불일치")
    receipts = set()
    if "rcept_no" in raw:
        receipts = set(raw["rcept_no"].dropna().astype(str)) - {""}
    if len(receipts) > 1:
        raise ValueError("원본 자료에 여러 접수번호 포함")
    receipt = next(iter(receipts), None)
    raw_sha = hashlib.sha256(Path(raw_path).read_bytes()).hexdigest() if raw_path else None
    reviews = []
    for signal in risk.to_dict("records"):
        rule = signal["규칙"]
        if rule not in RULE_ACCOUNTS:
            raise ValueError(f"{rule}: 회계 검토 연결 정의 없음")
        inputs = []
        for account, periods in RULE_ACCOUNTS[rule].items():
            for row, fields, method in source_rows(raw, account, periods, scope, year):
                inputs.append({
                    "account": account, "accountName": row.get("account_nm", account),
                    "accountId": row["account_id"], "statement": row["sj_div"],
                    "matchMethod": method, "currency": row.get("currency", "미확인"),
                    "amounts": [{"period": PERIOD_NAMES[field], "field": field,
                                 "value": str(row.get(field, ""))} for field in fields],
                })
        linked_sections = []
        # 연결 기준으로 확인한 주석은 다른 범위에 재사용하지 않음
        for section in sources.get(receipt, []) if scope == "CFS" else []:
            if section["receipt"] != receipt:
                raise ValueError("주석과 원본의 접수번호 불일치")
            if section["kind"] not in RULE_KINDS[rule]:
                continue
            item = dict(section)
            observation = observations.get(section["sha256"])
            if observation and observation["receipt"] == receipt:
                item["observation"] = observation
            linked_sections.append(item)
        related_pbc = [item for item in pbc.to_dict("records") if item["규칙"] == rule]
        alternative_group = ("inventory" if rule.startswith("INV") else
                             "intangible" if rule.startswith("INT") else rule)
        alternatives = list(ALTERNATIVES[alternative_group])
        if rule == "INT-01":
            alternatives.append({
                "explanation": "다른 자산의 감소로 인한 영업권 제외 무형자산 비중 상승",
                "evidence": "영업권 제외 무형자산과 총자산 증감내역을 함께 비교",
                "challenge": "비중 상승이 실제 영업권 제외 무형자산 증가와 구분되는지 확인"})
        reviews.append({
            "rule": rule, "company": company, "year": year, "scope": scope,
            "fact": signal["근거"], "issue": ISSUES[rule],
            "standards": signal["관련 기준"],
            "receipt": receipt, "rawSha256": raw_sha,
            "reportUrl": (f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={receipt}"
                          if receipt else None),
            "inputs": inputs, "sections": linked_sections,
            "sourceStatus": "관련 원문 위치 확인" if linked_sections else "관련 주석 확인 대기",
            "causeStatus": "원인 판단 대기",
            "evidence": related_pbc, "alternatives": alternatives,
        })
    return reviews
