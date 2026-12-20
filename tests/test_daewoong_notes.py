"""대웅제약 수동 분석과 저장된 연결 공시의 일치 여부 확인"""
import csv
import hashlib
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scripts.build_dashboard import ROOT, publish_daewoong_case

PREFIX = "대웅제약_2025_CFS"
RECEIPT = "20260318001528"
KIND = "https://kind.krx.co.kr/external/2026/03/18/002184/20260318010190/11011.htm"


def rows(suffix):
    path = ROOT / "outputs" / f"{PREFIX}_{suffix}.csv"
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


class DaewoongNotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = rows("raw")
        cls.case = (ROOT / "docs/case_study_daewoong_2025.md").read_text(encoding="utf-8")
        sources = json.loads((ROOT / "data/review_sources.json").read_text(encoding="utf-8"))
        cls.sections = {item["kind"]: item for item in sources[RECEIPT]}

    def account(self, statement, name):
        row, = [r for r in self.raw if r["sj_div"] == statement
                and r["account_id"] == "ifrs-full_" + name]
        self.assertEqual((row["rcept_no"], row["currency"]), (RECEIPT, "KRW"))
        return [Decimal(row[key + "_amount"]) for key in ("bfefrmtrm", "frmtrm", "thstrm")]

    def test_balance_sheet_totals_and_changes(self):
        for suffix, account, columns in (
            ("inventory", "Inventories", ("2024년(원)", "2025년(원)", "증감액(원)")),
            ("intangibles", "IntangibleAssetsAndGoodwill",
             ("2024년 말(원)", "2025년 기말(원)", "순증감(원)")),
        ):
            with self.subTest(account=account):
                _, prior, current = self.account("BS", account)
                total = rows(suffix + "_notes")[0]
                self.assertEqual(total["공시 위치"], "재무상태표")
                for column, amount in zip(columns, (prior, current, current - prior)):
                    self.assertEqual(Decimal(total[column]), amount)
                    self.assertIn(f"{amount:,}", self.case)
                self.assertIn(f"{(current - prior) / 10**8:.2f}억 원", self.case)

    def test_inventory_turnover_and_days(self):
        opening, prior, current = self.account("BS", "Inventories")
        _, old_cost, new_cost = self.account("CIS", "CostOfSales")
        old = 2 * old_cost / (opening + prior)
        new = 2 * new_cost / (prior + current)
        interim = 2 * new_cost / (opening + prior)
        self.assertIn(f"| {old:.4f} | {new:.4f} | −{old - new:.4f} | −{(1 - new / old):.2%}", self.case)
        self.assertIn(f"{interim - old:.4f}회 상승", self.case)
        self.assertIn(f"{interim - new:.4f}회 하락", self.case)
        self.assertIn(f"| {365 / old:.2f} | {365 / new:.2f} | +{365 / new - 365 / old:.2f}", self.case)
        growth = (current - prior) * 100 / prior
        self.assertEqual(rows("inventory_notes")[0]["증가율(%)"], f"{growth:.4f}")

    def test_source_scope_and_missing_amounts(self):
        for suffix, kind in (("inventory", "inventory"), ("intangibles", "intangible")):
            for row in rows(suffix + "_notes"):
                self.assertEqual((row["공시접수번호"], row["범위"]), (RECEIPT, "연결(CFS)"))
                if row["공시 위치"].startswith("연결 주석"):
                    self.assertEqual(row["출처"], self.sections[kind]["url"])
                    self.assertEqual(row["대조 대상 원문"], KIND)
                    if row["2025년 대조 기준값"]:
                        self.assertEqual(row["기준값 출처"], "검토 요청 시 제공")
                if "원문 미확인" in row["검증 상태"]:
                    for key, value in row.items():
                        if key.endswith(("(원)", "(%)")):
                            self.assertEqual(value, "", (row["항목"], key))

    def test_report_scope_and_observation_identity(self):
        self.assertIn(KIND, self.case)
        for row in self.raw:
            self.assertEqual((row["rcept_no"], row["bsns_year"], row["reprt_code"]),
                             (RECEIPT, "2025", "11011"))
        for kind in ("inventory", "intangible"):
            self.assertTrue(self.sections[kind]["title"].endswith("(연결)"))
        notes = json.loads((ROOT / "data/review_observations.json").read_text(encoding="utf-8"))
        section = self.sections["intangible"]
        observation = notes[section["sha256"]]
        self.assertEqual(observation["receipt"], RECEIPT)
        self.assertEqual(observation["title"], section["title"])

    def test_reference_totals_round_to_thousands(self):
        for suffix, account, difference in (
            ("inventory", "Inventories", 103),
            ("intangibles", "IntangibleAssetsAndGoodwill", -127),
        ):
            with self.subTest(account=account):
                total, = [r for r in rows(suffix + "_notes")
                          if r["공시 위치"].startswith("연결 주석") and r["항목"].endswith("합계")]
                self.assertEqual(total["기준값 단위"], "천 원")
                balance = self.account("BS", account)[-1]
                reference = Decimal(total["2025년 대조 기준값"])
                self.assertEqual(reference, round(balance / 1000))
                self.assertEqual(reference * 1000 - balance, difference)

    def test_inventory_expense_units_and_cost_of_sales(self):
        inventory = {row["항목"]: row for row in rows("inventory_notes")}
        allowance = inventory["재고자산 평가충당금 기말잔액"]
        loss = inventory["재고자산 평가손실"]
        self.assertEqual((allowance["기준값 단위"], allowance["2025년 대조 기준값"]),
                         ("천 원", "11013139"))
        self.assertEqual((loss["기준값 단위"], loss["2025년 대조 기준값"]), ("백만 원", "14264"))
        self.assertIn(f'{int(loss["2025년 대조 기준값"]) * 1000:,}천 원', self.case)
        _, prior, current = self.account("CIS", "CostOfSales")
        self.assertIn(f"| {prior / 10**6:,.0f} | {current / 10**6:,.0f} |", self.case)
        self.assertEqual(inventory["비용으로 인식한 재고자산"]["2024년 대조 기준값"], "")

    def test_development_reference_bridge_and_project_impairment(self):
        notes = {r["항목"]: r for r in rows("intangibles_notes") if r["2025년 대조 기준값"]}
        self.assertEqual({r["기준값 단위"] for r in notes.values()}, {"천 원"})
        development = notes["개발비 순장부금액"]
        old, new = (int(development[f"{year}년 대조 기준값"]) for year in (2024, 2025))
        _, prior, current = self.account("BS", "IntangibleAssetsAndGoodwill")
        residual = round(current / 1000) - new - (round(prior / 1000) - old)
        self.assertEqual((new - old, residual), (25_777_794, -4_963_459))
        self.assertIn(f"+{new - old:,}", self.case)
        self.assertIn(f"−{-residual:,}", self.case)
        gross, loss, net = (int(notes["개발비 중 DWP16001304 " + field]["2025년 대조 기준값"])
                            for field in ("총장부금액", "당기 손상차손", "순장부금액"))
        self.assertEqual(gross - loss, net)
        self.assertIn(f"| {gross:,} | {loss:,} | {net:,} | 0 |", self.case)
        self.assertIn(f"{net / new:.2%}", self.case)

    def test_case_excludes_different_filing_or_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, RECEIPT, "changed"))
            raw = ROOT / "outputs" / f"{PREFIX}_raw.csv"
            sha = hashlib.sha256(raw.read_bytes()).hexdigest()
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, "other", sha))
            self.assertIsNone(publish_daewoong_case(dest, "대웅제약_2025_OFS", RECEIPT, sha))
            self.assertFalse(list(dest.iterdir()))
