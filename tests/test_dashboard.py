import io
import json
from decimal import Decimal
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from urllib.parse import unquote

import pandas as pd
from bs4 import BeautifulSoup

from scripts.build_dashboard import ROOT, build_dashboard, build_financial_statements
from src.financial_metrics import calculate_metrics


class DashboardTests(unittest.TestCase):
    def test_downloads_match_displayed_metrics_signals_and_sources(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            destination = Path(directory)
            payload = build_dashboard(destination)
            self.assertEqual(len(payload["companies"]), 4)
            for company in payload["companies"]:
                prefix = company["id"]
                with self.subTest(company=prefix):
                    downloads = destination / "downloads"
                    if prefix == "대웅제약_2025_CFS":
                        page = destination / company["manualCase"]
                        soup = BeautifulSoup(page.read_text(encoding="utf-8"), "html.parser")
                        links = {unquote(a["href"]) for a in soup.select("a[href]")}
                        self.assertIn(f"./#{prefix}/overview", links)
                        for name in ("inventory_notes", "intangibles_notes", "development_notes",
                                     "raw", "rule_evaluations"):
                            filename = f"{prefix}_{name}.csv"
                            self.assertIn(f"./downloads/{filename}", links)
                            self.assertTrue((downloads / filename).is_file())
                    else:
                        self.assertIsNone(company["manualCase"])
                        self.assertIsNone(company["notes"])
                    raw = pd.read_csv(downloads / f"{prefix}_raw.csv",
                                      dtype=str, keep_default_na=False,
                                      encoding="utf-8-sig")
                    metrics = calculate_metrics(raw, company["name"],
                                                company["year"], company["scope"])
                    for name, value in metrics.iloc[0].items():
                        actual = company["metrics"][name]
                        if pd.isna(value):
                            self.assertIsNone(actual)
                        elif isinstance(value, float):
                            self.assertAlmostEqual(actual, value)
                        else:
                            self.assertEqual(actual, value)
                    risk = pd.read_csv(downloads / f"{prefix}_risk.csv",
                                       encoding="utf-8-sig")
                    pbc = pd.read_csv(downloads / f"{prefix}_pbc.csv",
                                      encoding="utf-8-sig")
                    self.assertEqual(len(risk), len(company["risk"]))
                    self.assertEqual(len(company["auditReviews"]), len(risk))
                    exported_reviews = json.loads(
                        (downloads / f"{prefix}_audit_review.json").read_text(
                            encoding="utf-8"))
                    self.assertEqual(exported_reviews, company["auditReviews"])
                    for review in company["auditReviews"]:
                        self.assertEqual(review["receipt"], company["receipt"])
                        self.assertEqual(review["rawSha256"], company["rawSha256"])
                        self.assertTrue(review["sections"])
                        self.assertTrue(review["evidence"])
                        self.assertEqual(review["causeStatus"], "원인 판단 대기")
                    self.assertEqual(len(pbc), len(company["pbc"]))
                    self.assertLessEqual(risk["규칙"].eq("INT-02").sum(), 1)
                    report = (downloads / f"{prefix}_report.md").read_text(
                        encoding="utf-8")
                    self.assertIn(f"탐지된 신호 수: {len(risk)}건", report)
                    self.assertIn("계산 근거·불가 이유", report)
                    self.assertIn("추가 검토 신호별 회계 검토 근거", report)
                    for review in company["auditReviews"]:
                        self.assertIn(review["issue"], report)
                        self.assertIn(review["sections"][0]["url"], report)
                    self.assertEqual(report.count("<!-- INT02_START -->"), 1)
                    self.assertIn(company["receipt"], report)
                    self.assertEqual(len(company["rawSha256"]), 64)
                    self.assertTrue(company["business"]["summary"])
                    self.assertTrue(company["business"]["sourceUrl"].startswith("https://"))
                    periods = {2023: "bfefrmtrm_amount", 2024: "frmtrm_amount",
                               2025: "thstrm_amount"}
                    for group in company["financials"]["groups"].values():
                        source = raw.loc[raw["sj_div"].eq(group["statement"])]
                        self.assertEqual(len(group["rows"]), len(source))
                        for row in group["rows"]:
                            original = raw.loc[int(row["id"])]
                            self.assertEqual(row["name"], original["account_nm"])
                            for year, field in periods.items():
                                value = original.get(field, "").strip().replace(",", "")
                                if value in ("", "-"):
                                    self.assertIsNone(row["values"][str(year)])
                                else:
                                    if value.startswith("(") and value.endswith(")"):
                                        value = "-" + value[1:-1]
                                    self.assertEqual(Decimal(row["values"][str(year)]),
                                                     Decimal(value))
                    latest = company["financials"]["ratios"][-1]["values"]
                    for name, value in company["metrics"].items():
                        self.assertEqual(latest[name] if name != "기업" and
                                         name != "재무제표기준" else value, value)
                    for signal in company["risk"]:
                        keys = payload["ruleStandards"][signal["규칙"]]
                        self.assertTrue(keys)
                        for key in keys:
                            self.assertIn(key, payload["standards"])
                    self.assertEqual(
                        (downloads / f"{prefix}_raw.csv").read_bytes(),
                        (ROOT / "outputs" / f"{prefix}_raw.csv").read_bytes())


    def test_manual_figures_reconcile_to_overview(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            payload = build_dashboard(Path(folder))
        reviewed, = [c for c in payload["companies"] if c["notes"] is not None]
        self.assertEqual(reviewed["id"], "대웅제약_2025_CFS")
        notes = reviewed["notes"]
        previous, current = notes["periods"]
        increase = current["inventory"] - previous["inventory"]
        self.assertEqual(sum(r["delta"] for r in notes["changes"]), increase)
        main = sum(r["delta"] for r in notes["changes"] if r["name"] in ("상품", "원재료"))
        self.assertEqual(round(main * 100 / increase, 2), 71.59)
        self.assertEqual([round(p["allowanceRate"], 2) for p in notes["periods"]], [4.64, 3.42])
        self.assertEqual([p["projectGap"] for p in notes["periods"]], [2, -1])
        self.assertEqual([p["costGapWon"] for p in notes["periods"]], [-24_587_320_851, 140])
        amounts = current["development"]
        self.assertEqual(amounts["기초"], previous["development"]["기말"])
        self.assertEqual(sum(amounts[k] for k in ("기초", "취득", "상각", "손상")), amounts["기말"])
        self.assertEqual(notes["trial"]["id"], "DWP16001304")
        self.assertEqual(notes["trial"]["gross"] - notes["trial"]["loss"], notes["trial"]["net"])

    def test_downloads_match_repository_exports_for_all_companies(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()):
            payload = build_dashboard(Path(folder))
            for company in payload["companies"]:
                prefix = company["id"]
                files = list((ROOT / "outputs").glob(f"{prefix}_*.csv"))
                files.append(ROOT / "reports" / f"{prefix}_report.md")
                for source in files:
                    with self.subTest(file=source.name):
                        self.assertEqual((Path(folder) / "downloads" / source.name).read_bytes(),
                                         source.read_bytes())
                matched = [r for r in company["evaluations"] if r["평가 상태"] == "기준 충족"]
                self.assertCountEqual([r["규칙"] for r in matched], [r["규칙"] for r in company["risk"]])
                self.assertTrue(all(r["규칙"] in {m["규칙"] for m in matched} for r in company["pbc"]))

    def test_financial_rows_keep_missing_zero_decimal_and_exact_won(self):
        raw = pd.DataFrame([
            {"sj_div": "BS", "account_id": "ifrs-full_Assets",
             "account_nm": "자산총계", "thstrm_amount": "9007199254740993",
             "frmtrm_amount": "0", "bfefrmtrm_amount": "-"},
            {"sj_div": "IS", "account_id": "ifrs-full_BasicEarningsLossPerShare",
             "account_nm": "기본주당이익", "thstrm_amount": "(12.50)",
             "frmtrm_amount": "0.00", "bfefrmtrm_amount": ""},
        ])
        result = build_financial_statements(raw, 2025)
        self.assertEqual(result["years"], [2023, 2024, 2025])
        assets = result["groups"]["balance"]["rows"][0]
        self.assertEqual(assets["values"]["2025"], "9007199254740993")
        self.assertEqual(assets["values"]["2024"], "0")
        self.assertIsNone(assets["values"]["2023"])
        eps = result["groups"]["income"]["rows"][0]
        self.assertEqual(eps["unit"], "원/주")
        self.assertEqual(eps["values"]["2025"], "-12.50")
        self.assertEqual(result["groups"]["cash"]["rows"], [])

    def test_nonfinite_statement_amount_is_rejected(self):
        raw = pd.DataFrame([{
            "sj_div": "BS", "account_id": "ifrs-full_Assets",
            "account_nm": "자산총계", "thstrm_amount": "Infinity"
        }])
        with self.assertRaisesRegex(ValueError, "유효하지 않은 금액"):
            build_financial_statements(raw, 2025)
