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
        cls.years = (2024, 2025)
        cls.inventory = {r["항목"]: r for r in rows("inventory_notes")}
        cls.assets = {year: {r["항목"]: r for r in rows("intangibles_notes") if int(r["연도"]) == year}
                      for year in cls.years}
        cls.case = (ROOT / "docs/case_study_daewoong_2025.md").read_text(encoding="utf-8")
        sources = json.loads((ROOT / "data/review_sources.json").read_text(encoding="utf-8"))
        cls.sections = {item["kind"]: item for item in sources[RECEIPT]}

    def account(self, statement, name):
        row, = [r for r in self.raw if r["sj_div"] == statement
                and r["account_id"] == "ifrs-full_" + name]
        self.assertEqual((row["rcept_no"], row["currency"]), (RECEIPT, "KRW"))
        return [Decimal(row[key + "_amount"]) for key in ("bfefrmtrm", "frmtrm", "thstrm")]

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

    def test_report_scope_and_observation_identity(self):
        self.assertIn(KIND, self.case)
        for row in self.raw:
            self.assertEqual((row["rcept_no"], row["bsns_year"], row["reprt_code"]),
                             (RECEIPT, "2025", "11011"))
        notes = json.loads((ROOT / "data/review_observations.json").read_text(encoding="utf-8"))
        for kind in ("inventory", "intangible"):
            section = self.sections[kind]
            self.assertTrue(section["title"].endswith("(연결)"))
            observation = notes[section["sha256"]]
            self.assertEqual(observation["receipt"], RECEIPT)
            self.assertEqual(observation["title"], section["title"])
            self.assertIn("KIND", observation["status"])
            self.assertEqual(observation["dartSectionSha256"], section["sha256"])
            snapshot = observation["kindSnapshot"]
            self.assertEqual(snapshot["url"], KIND)
            self.assertEqual(snapshot["sha256"], "d3ed8cbb5a9dd5b213deb9c53a5b346b623a3ee62f43a2d8d9a7ccdaf65d651c")
            self.assertNotEqual(snapshot["sha256"], section["sha256"])
            self.assertIn(snapshot["sha256"], self.case)
            self.assertIn(section["sha256"], self.case)
            self.assertIn(section["url"], self.case)
        for suffix, number in (("inventory", 8), ("intangibles", 14), ("development", 14)):
            for r in rows(suffix + "_notes"):
                self.assertEqual((r["공시접수번호"], r["범위"], r["공시 위치"], r["KIND 원문"]),
                                 (RECEIPT, "연결(CFS)", f"연결 주석 {number}", KIND))

    def test_balance_sheet_totals_and_changes(self):
        inventory = self.inventory["합계"]
        for account, amounts, gaps in (
            ("Inventories", [inventory[f"{y}년 금액"] for y in self.years], [232, 103]),
            ("IntangibleAssetsAndGoodwill",
             [self.assets[y]["무형자산 합계"]["기말"] for y in self.years], [-278, -127]),
        ):
            _, prior, current = self.account("BS", account)
            for amount, balance, gap in zip(amounts, (prior, current), gaps):
                self.assertEqual(int(amount), round(balance / 1000))
                self.assertEqual(int(amount) * 1000 - balance, gap)
                self.assertIn(f"{balance:,}", self.case)
            self.assertIn(f"{current - prior:,}", self.case)
            self.assertIn(f"{(current - prior) / 10**8:.2f}억 원", self.case)

    def test_inventory_components_and_contribution(self):
        total = self.inventory["합계"]
        items = [r for r in self.inventory.values() if r["구분"] == "순장부금액" and r != total]
        self.assertEqual({r["항목"] for r in items}, {"상품", "제품", "재공품", "원재료", "포장재료", "미착품"})
        for year in self.years:
            gross, provision, net = [f"{year}년 {k}" for k in ("총장부금액", "평가충당금", "금액")]
            for col in (gross, provision, net):
                self.assertEqual(sum(int(r[col]) for r in items), int(total[col]))
            for r in items:
                self.assertEqual(int(r[gross]) + int(r[provision]), int(r[net]))
        self.assertEqual(int(total["2025년 평가충당금"]), -11_013_139)
        for r in items + [total]:
            delta = int(r["2025년 금액"]) - int(r["2024년 금액"])
            self.assertEqual(r["단위"], "천 원")
            self.assertEqual(int(r["증감액"]), delta)
            for key, base in (("증가율(%)", r["2024년 금액"]), ("순증가 기여도(%)", total["증감액"])):
                percentage = round(Decimal(delta) * 100 / Decimal(base), 4)
                self.assertEqual(Decimal(r[key]), percentage)
            self.assertIn(f"+{delta:,}", self.case)

    def test_inventory_expenses_distinct_from_cost_of_sales(self):
        loss = self.inventory["재고자산 평가손실"]
        self.assertEqual((loss["단위"], loss["2024년 금액"], loss["2025년 금액"]),
                         ("백만 원", "14728", "14264"))
        expense = self.inventory["비용으로 인식한 재고자산의 금액"]
        self.assertEqual(expense["단위"], "천 원")
        _, prior, current = self.account("CIS", "CostOfSales")
        self.assertEqual(int(expense["2024년 금액"]) * 1000 - prior, -24_587_320_851)
        self.assertEqual(int(expense["2025년 금액"]) * 1000 - current, 140)
        for r in (loss, expense):
            self.assertEqual(r["순증가 기여도(%)"], "")

    def test_intangible_roll_forward_preserves_disclosed_differences(self):
        changes = ("취득", "처분", "상각", "손상", "대체", "기타", "연결범위 변동")
        for year, assets in self.assets.items():
            total = assets["무형자산 합계"]
            components = [r for r in assets.values() if r != total]
            self.assertEqual(len(components), 5)
            for name, row in assets.items():
                self.assertEqual(row["단위"], "천 원")
                if year == 2025:
                    self.assertEqual(row["기초"], self.assets[2024][name]["기말"])
                delta = int(row["기말"]) - int(row["기초"])
                self.assertEqual(delta, int(row["순증감"]))
                difference = delta - sum(int(row[k]) for k in changes)
                self.assertEqual(difference, int(row["기말과 변동 산식 차이"]))
                self.assertEqual(difference, 1 if (year, name) == (2025, "기타무형자산") else 0)
                self.assertEqual(sum(int(row[k]) for k in ("기말 총장부금액", "상각·손상 누계액", "정부보조금")),
                                 int(row["기말"]))
            gaps = {"취득": 1, "상각": -1, "연결범위 변동": -1} if year == 2025 else {}
            for key in ("기초", *changes, "기말", "순증감"):
                self.assertEqual(sum(int(r[key]) for r in components) - int(total[key]), gaps.get(key, 0))
            self.assertEqual(int(assets["영업권"]["기말"]), 60_848_079)
        self.assertEqual(int(self.assets[2025]["개발비"]["순증감"]), 25_777_794)
        self.assertEqual(int(self.assets[2025]["무형자산 합계"]["순증감"]), 20_814_335)

    def test_cash_paid_for_intangibles_and_change_in_payables(self):
        acquired = int(self.assets[2025]["무형자산 합계"]["취득"])
        payable_change = -3_369_610  # 연결 주석 32, 천 원
        paid = self.account("CF", "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities")[-1]
        self.assertEqual(acquired - payable_change, round(paid / 1000))

    def test_project_totals_and_impairment(self):
        projects = rows("development_notes")
        self.assertEqual([int(r["주석 내 번호"]) for r in projects], list(range(1, 28)))
        for year, expected, gap in ((2024, 202_792_657, 2), (2025, 228_570_448, -1)):
            development = self.assets[year]["개발비"]
            expected_gross, expected_accumulated = {
                2024: (230_268_138, -27_475_480), 2025: (251_821_502, -23_251_054)
            }[year]
            self.assertEqual(sum(int(r[f"{year}년 총장부금액"]) for r in projects), expected_gross)
            self.assertEqual(sum(int(r[f"{year}년 상각·손상 누계액"]) for r in projects), expected_accumulated)
            net = sum(int(r[f"{year}년 순장부금액"]) for r in projects)
            self.assertEqual(net, expected)
            self.assertEqual(net - int(development["기말"]), gap)
            charges = [r[f"{year}년 손상차손"] for r in projects]
            self.assertEqual(sum(int(c) for c in charges if c), -int(development["손상"]))
            for r in projects:
                self.assertEqual(r["단위"], "천 원")
                self.assertEqual(int(r["2025년 순장부금액"]) - int(r["2024년 순장부금액"]), int(r["순증감"]))
                gross = int(r[f"{year}년 총장부금액"])
                accumulated = int(r[f"{year}년 상각·손상 누계액"])
                self.assertEqual(int(r[f"{year}년 순장부금액"]) - gross - accumulated,
                                 -1 if (year, r["주석 내 번호"]) == (2024, "27") else 0)
        self.assertEqual(projects[0]["2025년 손상차손"], "")
        self.assertEqual(projects[15]["2025년 손상차손"], "0")

    def test_china_trial_is_one_project(self):
        trial, = [r for r in rows("development_notes") if "DWP16001304" in r["공시 항목"]]
        self.assertEqual(trial["주석 내 번호"], "17")
        gross, loss, net = (int(trial[f"2025년 {field}"]) for field in ("총장부금액", "손상차손", "순장부금액"))
        self.assertEqual((gross, loss, net), (28_331_846, 3_859_302, 24_472_544))
        self.assertEqual(gross - loss, net)
        self.assertEqual(trial["2025년 손상 사유"], "승인 일정 지연")
        self.assertIn(f"| {gross:,} | {loss:,} | {net:,} | 0 |", self.case)
        self.assertIn("2027년 하반기 발매 목표", self.case)

    def test_case_excludes_different_filing_or_raw_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, RECEIPT, "changed"))
            raw = ROOT / "outputs" / f"{PREFIX}_raw.csv"
            sha = hashlib.sha256(raw.read_bytes()).hexdigest()
            self.assertIsNone(publish_daewoong_case(dest, PREFIX, "other", sha))
            self.assertIsNone(publish_daewoong_case(dest, "대웅제약_2025_OFS", RECEIPT, sha))
            self.assertFalse(list(dest.iterdir()))
