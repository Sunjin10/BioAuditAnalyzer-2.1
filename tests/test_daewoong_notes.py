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
        cls.urls = {item["kind"]: item["url"] for item in sources[RECEIPT]}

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
                    self.assertEqual(row["출처"], self.urls[kind])
                if "원문 미확인" in row["검증 상태"]:
                    for key, value in row.items():
                        if key.endswith(("(원)", "(%)")):
                            self.assertEqual(value, "", (row["항목"], key))

    def test_case_excludes_different_filing_or_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, RECEIPT, "changed"))
            raw = ROOT / "outputs" / f"{PREFIX}_raw.csv"
            sha = hashlib.sha256(raw.read_bytes()).hexdigest()
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, "other", sha))
            self.assertIsNone(publish_daewoong_case(dest, "대웅제약_2025_OFS", RECEIPT, sha))
            self.assertFalse(list(dest.iterdir()))
