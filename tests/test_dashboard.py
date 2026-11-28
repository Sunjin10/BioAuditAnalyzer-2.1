import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import pandas as pd

from scripts.build_dashboard import ROOT, build_dashboard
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
                    self.assertEqual(len(pbc), len(company["pbc"]))
                    self.assertLessEqual(risk["규칙"].eq("INT-02").sum(), 1)
                    report = (downloads / f"{prefix}_report.md").read_text(
                        encoding="utf-8")
                    self.assertIn(f"탐지된 신호 수: {len(risk)}건", report)
                    self.assertIn("계산 근거·불가 이유", report)
                    self.assertEqual(report.count("<!-- INT02_START -->"), 1)
                    self.assertIn(company["receipt"], report)
                    self.assertEqual(len(company["rawSha256"]), 64)
                    self.assertEqual(
                        (downloads / f"{prefix}_raw.csv").read_bytes(),
                        (ROOT / "outputs" / f"{prefix}_raw.csv").read_bytes())
