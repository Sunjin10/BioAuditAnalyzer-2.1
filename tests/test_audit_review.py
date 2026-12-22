import json
import unittest
from pathlib import Path

import pandas as pd

from src.audit_review import build_audit_reviews, load_review_data

ROOT = Path(__file__).resolve().parents[1]


class AuditReviewTests(unittest.TestCase):
    def setUp(self):
        prefix = "대웅제약_2025_CFS"
        self.raw_path = ROOT / "outputs" / f"{prefix}_raw.csv"
        self.raw = pd.read_csv(self.raw_path, dtype=str, keep_default_na=False,
                               encoding="utf-8-sig")
        self.risk = pd.read_csv(ROOT / "outputs" / f"{prefix}_risk.csv",
                                dtype=str, keep_default_na=False, encoding="utf-8-sig")
        self.pbc = pd.read_csv(ROOT / "outputs" / f"{prefix}_pbc.csv",
                               dtype=str, keep_default_na=False, encoding="utf-8-sig")
        self.sources, self.observations = load_review_data()

    def build(self, **kwargs):
        options = dict(company="대웅제약", year=2025, scope="CFS",
                       raw_path=self.raw_path, sources=self.sources,
                       observations=self.observations)
        options.update(kwargs)
        return build_audit_reviews(self.raw, self.risk, self.pbc, **options)

    def test_each_signal_has_traceable_inputs_notes_and_evidence(self):
        reviews = self.build()
        self.assertEqual({r["rule"] for r in reviews}, {"INT-02"})
        for review in reviews:
            self.assertEqual(review["causeStatus"], "원인 판단 대기")
            self.assertTrue(review["evidence"])
            self.assertTrue(review["alternatives"])
            self.assertTrue(review["sections"])
            for section in review["sections"]:
                self.assertEqual(section["receipt"], review["receipt"])
                self.assertIn("rcpNo=" + review["receipt"], section["url"])
                self.assertIn("연결", section["title"])
                self.assertEqual(len(section["sha256"]), 64)
            for item in review["inputs"]:
                rows = self.raw[(self.raw["account_id"] == item["accountId"]) &
                                (self.raw["sj_div"] == item["statement"])]
                self.assertEqual(len(rows), 1)
                for amount in item["amounts"]:
                    self.assertEqual(amount["value"], rows.iloc[0][amount["field"]])
            self.assertTrue(all(p["규칙"] == review["rule"] for p in review["evidence"]))

    def test_note_observations_require_matching_content_hash(self):
        sources = json.loads(json.dumps(self.sources))
        for section in sources["20260318001528"]:
            section["sha256"] = "0" * 64
        for review in self.build(sources=sources):
            self.assertTrue(review["sections"])
            self.assertTrue(all("observation" not in item for item in review["sections"]))

    def test_missing_receipt_does_not_borrow_other_company_notes(self):
        self.raw = self.raw.drop(columns="rcept_no")
        with self.assertRaisesRegex(ValueError, "영업권 주석 미확인"):
            self.build()
        self.raw.loc[self.raw.account_nm == "무형자산", "account_id"] = "ifrs-full_IntangibleAssetsOtherThanGoodwill"
        for review in self.build():
            self.assertIsNone(review["reportUrl"])
            self.assertEqual(review["sections"], [])
            self.assertEqual(review["sourceStatus"], "관련 주석 확인 대기")

    def test_separate_statements_do_not_link_consolidated_notes(self):
        with self.assertRaisesRegex(ValueError, "연결 범위"):
            self.build(scope="OFS")
        self.raw.loc[self.raw.account_nm == "무형자산", "account_id"] = "ifrs-full_IntangibleAssetsOtherThanGoodwill"
        for review in self.build(scope="OFS"):
            self.assertEqual(review["sections"], [])

    def test_mixed_receipts_are_rejected(self):
        self.raw.loc[0, "rcept_no"] = "20260312001236"
        with self.assertRaisesRegex(ValueError, "여러 접수번호"):
            self.build()

    def test_duplicate_account_source_is_rejected(self):
        extra = self.raw[self.raw["account_id"].eq(
            "ifrs-full_IntangibleAssetsAndGoodwill")]
        self.raw = pd.concat([self.raw, extra], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "계정 중복으로 원문 확인 필요"):
            self.build()

    def test_no_signals_produces_no_review_claims(self):
        self.assertEqual(build_audit_reviews(
            self.raw, self.risk.iloc[:0], self.pbc, company="대웅제약",
            year=2025, scope="CFS", sources={}, observations={}), [])


    def test_wrong_report_year_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "원본 자료와 분석 사업연도 불일치"):
            self.build(year=2024)

    def test_mismatched_note_receipt_is_rejected(self):
        sources = json.loads(json.dumps(self.sources))
        sources["20260318001528"][0]["receipt"] = "20260312001236"
        with self.assertRaisesRegex(ValueError, "주석과 원본의 접수번호 불일치"):
            self.build(sources=sources)
