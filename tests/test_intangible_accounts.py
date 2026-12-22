from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

from scripts import build_dashboard
from scripts.run_int02 import process_company
from src.audit_review import build_audit_reviews
from src.biotech_pbc import build_biotech_pbc_report
from src.biotech_risk import build_biotech_risk_report
from src.financial_metrics import calculate_metrics
from src.int02_integration import merge_int02
from src.intangible_accounts import METRIC
from src.intangible_change import analyze_intangible_change


TOTAL = "ifrs-full_IntangibleAssetsAndGoodwill"
OTHER = "ifrs-full_IntangibleAssetsOtherThanGoodwill"
GOODWILL = "ifrs-full_Goodwill"
BILLION = 1_000_000_000


def statement(*accounts):
    rows = [("ifrs-full_Assets", 200, 200), *accounts]
    names = {TOTAL: "무형자산", OTHER: "무형자산", GOODWILL: "영업권"}
    return pd.DataFrame([
        {"sj_div": "BS", "account_id": key, "account_nm": names.get(key, key),
         "thstrm_amount": str(now * BILLION) if now is not None else "",
         "frmtrm_amount": str(prior * BILLION) if prior is not None else "-"}
        for key, now, prior in rows
    ])


class IntangibleMappingTests(unittest.TestCase):
    def analyze(self, raw):
        metrics, details = calculate_metrics(raw, "가상", 2025, "CFS", with_details=True)
        result = analyze_intangible_change(raw, scope="CFS", year=2025)
        risk = build_biotech_risk_report(metrics)
        self.assertEqual(result["int01"] is True, "INT-01" in risk["규칙"].values)
        if result["ratio"] is None:
            self.assertTrue(pd.isna(metrics.iloc[0][METRIC]))
        else:
            self.assertAlmostEqual(metrics.iloc[0][METRIC], float(result["ratio"]))
        self.assertIn(result["current_detail"], details[METRIC])
        return result

    def test_combined_only_without_verified_note(self):
        result = self.analyze(statement((TOTAL, 32, 20)))
        self.assertIsNone(result["current"])
        self.assertIsNone(result["int01"])
        self.assertIsNone(result["int02"])
        self.assertIn("영업권 주석 미확인", result["current_detail"])

    def test_direct_amount_takes_priority(self):
        for extra in [(), ((GOODWILL, None, 0),), ((GOODWILL, 5, 4), (TOTAL, 32, 20))]:
            result = self.analyze(statement((OTHER, 27, 16), *extra))
            self.assertEqual(result["current"], 27 * BILLION)
            self.assertEqual(result["previous"], 16 * BILLION)
            self.assertIn(OTHER, result["current_detail"])
            self.assertNotIn(TOTAL, result["current_detail"])
            self.assertFalse(result["int01"])
            self.assertTrue(result["int02"])

    def test_components_and_explicit_zero(self):
        for goodwill in (0, 5):
            raw = statement((TOTAL, 30, 20), (GOODWILL, goodwill, 0))
            result = self.analyze(raw)
            self.assertEqual(result["current"], (30 - goodwill) * BILLION)
            self.assertEqual(result["previous"], 20 * BILLION)
            self.assertEqual(result["int01"], goodwill == 0)
            self.assertEqual(result["int02"], goodwill == 0)
            for key in (TOTAL, GOODWILL):
                self.assertIn(key, result["current_detail"])

    def test_note_scope_period_and_amount_must_match(self):
        path = Path(__file__).resolve().parents[1] / "outputs/알테오젠_2025_CFS_raw.csv"
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
        for key, value in [("corp_code", "wrong"), ("rcept_no", "20260318001528"),
                           ("bsns_year", "2024"), ("reprt_code", "11012"), ("fs_div", "OFS"),
                           ("thstrm_nm", "제 17 기"), ("thstrm_amount", "120119431976"),
                           ("currency", "")]:
            with self.subTest(key=key):
                changed = raw.assign(**{key: value})
                result = self.analyze(changed)
                self.assertIsNone(result["current"])
                self.assertIsNone(result["int02"])
        for scope in (None, "OFS"):
            self.assertIsNone(analyze_intangible_change(raw, scope=scope)["current"])
        result = self.analyze(raw)
        self.assertIn("당기 기말) 0원", result["current_detail"])
        self.assertIn("112,983,012원", result["previous_detail"])
        self.assertEqual(result["change"], 8093928830)

    def test_unverified_note_or_missing_goodwill_never_becomes_zero(self):
        from src.intangible_accounts import NOTES
        path = Path(__file__).resolve().parents[1] / "outputs/대웅제약_2025_CFS_raw.csv"
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
        note = NOTES["20260318001528"]
        for changes in ({"sha256": "x"}, {"unit": "백만 원"}):
            with patch.dict(note, changes):
                self.assertIsNone(self.analyze(raw)["current"])
        for invalid in (None, -1, 400000000, False):
            with patch.dict(note["periods"]["2024"], goodwill=invalid):
                result = self.analyze(raw)
                self.assertIsNone(result["previous"])
                self.assertIsNone(result["int02"])
                self.assertFalse(result["int01"])

    def test_legacy_ids_and_unrelated_statement(self):
        raw = statement(("ifrs_IntangibleAssetsOtherThanGoodwill", 30, 20),
                        ("ifrs_Goodwill", 2, 0), (TOTAL, 99, 99))
        raw.loc[3, "sj_div"] = "CF"
        self.assertEqual(self.analyze(raw)["current"], 30 * BILLION)

    def test_unverified_or_missing_component(self):
        for accounts in [((TOTAL, 32, 20),), ((GOODWILL, 32, 20),),
                         ((TOTAL, 32, 20), (GOODWILL, None, 0)),
                         (("custom", 32, 20), (GOODWILL, 0, 0))]:
            with self.subTest(accounts=accounts):
                raw = statement(*accounts)
                raw.loc[1, "account_nm"] = "무형자산"
                result = self.analyze(raw)
                for key in ("current", "ratio", "change", "int01", "int02"):
                    self.assertIsNone(result[key])

    def test_duplicate_or_disagreement(self):
        for accounts, reason in [
            ([(TOTAL, 32, 20)] * 2, "중복"),
            ([(OTHER, 30, 18), (GOODWILL, 2, 2), (GOODWILL, 2, 2)], "중복"),
            ([(TOTAL, 32, 20), (OTHER, 30, 18), (GOODWILL, 3, 2)], "불일치"),
        ]:
            with self.subTest(accounts=accounts):
                result = self.analyze(statement(*accounts))
                self.assertIsNone(result["current"])
                self.assertIsNone(result["int02"])
                self.assertIn(reason, result["current_detail"])

    def test_malformed_or_incomparable_components(self):
        for field, value in [("thstrm_amount", "1,2"), ("thstrm_amount", "-1"),
                             ("thstrm_amount", "1.5"), ("thstrm_nm", "다른 기간"),
                             ("fs_div", "OFS")]:
            with self.subTest(field=field):
                raw = statement((OTHER, 30, 18), (GOODWILL, 2, 2))
                raw["thstrm_nm"] = "당기"
                raw["fs_div"] = "CFS"
                raw.loc[2, field] = value
                self.assertIsNone(self.analyze(raw)["current"])

    def test_only_previous_unavailable(self):
        for previous in (None, 0):
            result = self.analyze(statement((OTHER, 30, previous)))
            self.assertEqual(result["previous"], previous)
            self.assertTrue(result["int01"])
            self.assertIsNone(result["change_rate"])
            self.assertIsNone(result["int02"])

    def test_report_and_evidence_paths(self):
        for accounts, expected in [
            ([(OTHER, 30, 18), (GOODWILL, 2, 2)], {OTHER}),
            ([(TOTAL, 32, None), (OTHER, None, 18), (GOODWILL, 2, 2)],
             {TOTAL, OTHER, GOODWILL}),
            ([(TOTAL, 32, 20)], set()),
        ]:
            with self.subTest(accounts=accounts), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "outputs"
                out.mkdir()
                prefix = "가상_2025_CFS"
                report = Path(tmp) / "reports" / f"{prefix}_report.md"
                report.parent.mkdir()
                report.touch()
                raw = statement(*accounts)
                metrics = calculate_metrics(raw, "가상", 2025, "CFS")
                risk = build_biotech_risk_report(metrics)
                pbc = build_biotech_pbc_report(risk)
                for name, frame in [("raw", raw), ("metrics", metrics),
                                    ("risk", risk), ("pbc", pbc)]:
                    frame.to_csv(out / f"{prefix}_{name}.csv", index=False)
                with redirect_stdout(StringIO()):
                    path = process_company("가상", 2025, raw_path=out / f"{prefix}_raw.csv")
                    risk, pbc = merge_int02("가상", 2025, screen_path=path)
                screen = pd.read_csv(path).iloc[0]
                text = report.read_text()
                if not expected:
                    self.assertTrue(risk.empty and pbc.empty)
                    self.assertTrue(pd.isna(screen["당기 영업권 제외 무형자산(원)"]))
                    self.assertEqual(screen["INT-01"], "계산 불가")
                    self.assertEqual(screen["INT-02"], "계산 불가")
                    self.assertIn("영업권 주석 미확인", text)
                    self.assertNotIn("계산 불가%", text)
                    self.assertNotIn("미충족", text)
                    continue
                reviews = build_audit_reviews(raw, risk, pbc, company="가상",
                                              year=2025, scope="CFS")
                inputs = next(r["inputs"] for r in reviews if r["rule"] == "INT-02")
                self.assertEqual({i["accountId"] for i in inputs}, expected)
                for item in inputs:
                    key = item["accountId"]
                    self.assertIn(key, text)
                    fields = [a["field"] for a in item["amounts"]]
                    if TOTAL in expected:
                        self.assertEqual(fields, ["thstrm_amount" if key != OTHER else "frmtrm_amount"])
                    else:
                        self.assertEqual(fields, ["thstrm_amount", "frmtrm_amount"])

    def test_dashboard_includes_calculation_paths_and_nulls(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            (root / "outputs").mkdir()
            (root / "web").mkdir()
            for file in (*build_dashboard.WEB_ASSETS, "content.json"):
                shutil.copyfile(build_dashboard.ROOT / "web" / file, root / "web" / file)
            path = root / "outputs" / "대웅제약_2025_CFS_raw.csv"
            with patch.object(build_dashboard, "ROOT", root):
                for accounts, expected in [
                    ([(OTHER, 30, 20), (GOODWILL, 0, 0)], 30 * BILLION),
                    ([(TOTAL, 30, 20)], None),
                ]:
                    statement(*accounts).to_csv(path, index=False)
                    payload = build_dashboard.build_dashboard(root / "dist")
                    company = payload["companies"][0]
                    screen = company["intangible"]
                    self.assertEqual(screen["당기 영업권 제외 무형자산(원)"], expected)
                    self.assertEqual(company["metrics"][METRIC], 15 if expected else None)
                    self.assertEqual(screen["INT-02"], "기준 충족" if expected else "계산 불가")
                    self.assertEqual(len(company["risk"]), 2 if expected else 0)
                    report = root / "dist" / "downloads" / "대웅제약_2025_CFS_report.md"
                    self.assertIn(screen["당기 산출 근거"], report.read_text())
                    self.assertIn(screen["당기 산출 근거"], company["details"][METRIC])

    def test_three_year_ratios_use_the_correct_note_period(self):
        opening = {"대웅제약": 60848079000, "유한양행": 118154416000,
                   "알테오젠": 112983012, "셀트리온": 11429619420000}
        for company, goodwill in opening.items():
            path = build_dashboard.ROOT / "outputs" / f"{company}_2025_CFS_raw.csv"
            raw = pd.read_csv(path, dtype=str, keep_default_na=False)
            rows = raw[raw.sj_div == "BS"].set_index("account_id")
            ratios = build_dashboard.build_financial_statements(raw, 2025, "CFS")["ratios"]
            prior = int(rows.loc[TOTAL, "bfefrmtrm_amount"]) - goodwill
            assets = int(rows.loc["ifrs-full_Assets", "bfefrmtrm_amount"])
            self.assertAlmostEqual(ratios[0]["values"][METRIC], prior / assets * 100)
            for period, label in zip(ratios, ("전기 기초", "전기 기말", "당기 기말")):
                self.assertIn(label, period["details"][METRIC])
                self.assertIn(rows.loc[TOTAL, "rcept_no"], period["details"][METRIC])

    def test_four_company_regression(self):
        expected = {
            "대웅제약": (306676025127, 285861690278, 12.98, False, True),
            "셀트리온": (1900724589696, 1787812349208, 8.51, False, True),
            "알테오젠": (120119431975, 112025503145, 17.19, True, False),
            "유한양행": (184673758675, 169684883733, 5.73, False, True),
        }
        for name, values in expected.items():
            with self.subTest(company=name):
                path = Path(__file__).resolve().parents[1] / "outputs" / f"{name}_2025_CFS_raw.csv"
                result = self.analyze(pd.read_csv(path, dtype=str, keep_default_na=False))
                self.assertEqual((result["current"], result["previous"],
                                  round(float(result["ratio"]), 2),
                                  result["int01"], result["int02"]), values)
