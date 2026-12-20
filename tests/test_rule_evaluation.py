from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from scripts import build_dashboard, run_analysis
from src.biotech_risk import build_biotech_risk_report
from src.financial_metrics import calculate_metrics
from src.intangible_accounts import METRIC
from src.intangible_change import analyze_intangible_change
from src.rule_evaluation import (
    BELOW, INVENTORY, MET, PRIOR_TURNOVER, REVENUE, TURNOVER, UNKNOWN, evaluate_rules,
)


RULES = ["REV-01", "INV-01", "INV-02", "INT-01", "INT-02"]


def balances():
    # 모든 규칙의 임계값과 일치하는 가상 공시
    return pd.DataFrame([
        ("IS", "ifrs-full_Revenue", "매출액", 150, 100, 90),
        ("IS", "ifrs-full_CostOfSales", "매출원가", 5035, 4000, 0),
        ("BS", "ifrs-full_Inventories", "재고자산", 330, 200, 200),
        ("BS", "ifrs-full_Assets", "자산총계", 1400000000000, 1400000000000, 0),
        ("BS", "ifrs-full_IntangibleAssetsAndGoodwill", "무형자산",
         210000000000, 200000000000, 0),
    ], columns=["sj_div", "account_id", "account_nm", "thstrm_amount",
                "frmtrm_amount", "bfefrmtrm_amount"]).astype(str)


def evaluate(raw):
    metrics, details = calculate_metrics(raw, "테스트", 2025, "CFS", with_details=True)
    return evaluate_rules(metrics.iloc[0], details, analyze_intangible_change(raw)).set_index("규칙")


class EvaluationTests(unittest.TestCase):
    def test_all_exact_thresholds_inclusive(self):
        rows = evaluate(balances())
        self.assertEqual(list(rows.index), RULES)
        self.assertEqual(rows["실제 계산값"].tolist(),
                         ["50.00%", "15.00%p", "5.00%", "15.00%", "100.00억 원 / 5.00%"])
        self.assertTrue(rows["평가 상태"].eq(MET).all())
        self.assertTrue(rows["계산 불가 사유"].eq("").all())

    def test_below_limits_and_unrounded_amount(self):
        raw = balances()
        raw["thstrm_amount"] = ["149", "5036", "327", "1400000000000", "209999999999"]
        rows = evaluate(raw)
        self.assertTrue(rows["평가 상태"].eq(BELOW).all())
        self.assertIn("99.99999999억 원", rows.loc["INT-02", "실제 계산값"])
        self.assertTrue(rows["계산 불가 사유"].eq("").all())

    def test_missing_revenue_affects_only_dependent_rules(self):
        raw = balances()
        raw.loc[0, "frmtrm_amount"] = "-"
        rows = evaluate(raw)
        self.assertEqual(rows["평가 상태"].tolist(), [UNKNOWN, UNKNOWN, MET, MET, MET])
        for rule in ("REV-01", "INV-01"):
            self.assertIn("전기 매출액 금액 없음", rows.loc[rule, "계산 불가 사유"])

    def test_prior_balance_zero_preserves_known_change(self):
        raw = balances()
        raw.loc[4, "frmtrm_amount"] = "0"
        rows = evaluate(raw)
        self.assertEqual(rows.loc["INT-01", "평가 상태"], MET)
        self.assertEqual(rows.loc["INT-02", "평가 상태"], UNKNOWN)
        self.assertIn("0원", rows.loc["INT-02", "계산 불가 사유"])
        self.assertEqual(rows.loc["INT-02", "실제 계산값"], "2,100.00억 원 / —")

    def test_invalid_denominators(self):
        for index, field, value, rule, reason in [
            (0, "frmtrm_amount", "0", "REV-01", "전기 매출액"),
            (2, "frmtrm_amount", "-1", "INV-01", "전기 재고자산"),
            (1, "frmtrm_amount", "0", "INV-02", "전기 재고자산회전율"),
            (2, "bfefrmtrm_amount", "", "INV-02", "전전기 재고자산"),
            (3, "thstrm_amount", "-1", "INT-01", "당기 자산총계"),
        ]:
            with self.subTest(rule=rule, reason=reason):
                raw = balances()
                raw.loc[index, field] = value
                row = evaluate(raw).loc[rule]
                self.assertEqual(row["평가 상태"], UNKNOWN)
                self.assertIn(reason, row["계산 불가 사유"])

    def test_zero_average_inventory(self):
        raw = balances()
        raw.loc[2, ["thstrm_amount", "frmtrm_amount"]] = "0"
        rows = evaluate(raw)
        self.assertEqual(rows.loc["INV-02", "평가 상태"], UNKNOWN)
        self.assertIn("평균 재고자산", rows.loc["INV-02", "계산 불가 사유"])

    def test_nonfinite_values_do_not_trigger(self):
        row = {"기업": "테스트", REVENUE: float("nan"), INVENTORY: None, METRIC: float("inf"),
               TURNOVER: pd.NA, PRIOR_TURNOVER: float("-inf")}
        rows = evaluate_rules(row)
        self.assertTrue(rows["평가 상태"].eq(UNKNOWN).all())
        self.assertTrue(rows["계산 불가 사유"].ne("").all())
        self.assertTrue(build_biotech_risk_report(pd.DataFrame([row])).empty)

    def test_missing_reasons_reach_dashboard_and_markdown(self):
        raw = balances()
        raw.loc[:, "frmtrm_amount"] = ""
        raw.loc[3, "thstrm_amount"] = "0"
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            root = Path(folder)
            shutil.copytree(build_dashboard.ROOT / "web", root / "web",
                            ignore=shutil.ignore_patterns("dist"))
            (root / "outputs").mkdir()
            prefix = "대웅제약_2025_CFS"
            raw.to_csv(root / "outputs" / f"{prefix}_raw.csv", index=False)
            with patch.object(build_dashboard, "ROOT", root):
                payload = build_dashboard.build_dashboard(root / "dist")
            company = payload["companies"][0]
            self.assertEqual(company["risk"], [])
            self.assertEqual(company["pbc"], [])
            report = (root / "dist/downloads" / f"{prefix}_report.md").read_text()
            self.assertIn("탐지된 신호 수: 0건", report)
            self.assertEqual(len(company["evaluations"]), 5)
            for row in company["evaluations"]:
                self.assertEqual(row["평가 상태"], UNKNOWN)
                self.assertTrue(row["계산 불가 사유"])
                self.assertIn(row["계산 불가 사유"], report)

    def test_saved_dashboard_and_reports_reconcile(self):
        expected = {
            "대웅제약": ({"INT-01", "INT-02"}, 5),
            "셀트리온": ({"INT-01", "INV-02"}, 7),
            "알테오젠": ({"REV-01", "INV-01", "INV-02", "INT-01"}, 11),
            "유한양행": ({"INV-02", "INT-02"}, 5),
        }
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            destination = Path(folder)
            companies = build_dashboard.build_dashboard(destination)["companies"]
            self.assertEqual({c["name"] for c in companies}, set(expected))
            for company in companies:
                rules, requests = expected[company["name"]]
                prefix = company["id"]
                saved = run_analysis.OUTPUT_DIR
                comparisons = destination / "downloads"
                for suffix in ("raw", "metrics", "focus", "rule_evaluations", "risk",
                               "pbc", "intangible_screen", "intangible_pbc"):
                    file = f"{prefix}_{suffix}.csv"
                    self.assertEqual((saved / file).read_bytes(), (comparisons / file).read_bytes(), file)
                file = f"{prefix}_report.md"
                report = (run_analysis.PROJECT_ROOT / "reports" / file).read_text()
                self.assertEqual(report, (comparisons / file).read_text())
                rows = company["evaluations"]
                self.assertEqual([r["규칙"] for r in rows], RULES)
                self.assertEqual({r["규칙"] for r in rows if r["평가 상태"] == MET}, rules)
                self.assertTrue(all(r["평가 상태"] in (MET, BELOW) for r in rows))
                self.assertEqual({r["규칙"] for r in company["risk"]}, rules)
                self.assertEqual({r["규칙"] for r in company["pbc"]}, rules)
                self.assertEqual(len(company["pbc"]), requests)
                self.assertIn(f"탐지된 신호 수: {len(rules)}건", report)
                self.assertIn(f"추천 자료 항목 수: {requests}건", report)
                for row in rows:
                    self.assertIn("| " + " | ".join(row.values()) + " |", report)

    def test_aggregate_exports_match_company_files(self):
        outputs = run_analysis.OUTPUT_DIR
        for suffix, names in (
            ("risk", ["audit_risk_report", "audit_risk_signals",
                      "audit_risk_report_final", "audit_risk_report_modular"]),
            ("pbc", ["pbc_request_list", "pbc_request_list_final", "pbc_request_list_modular"]),
        ):
            companies = pd.concat([
                pd.read_csv(outputs / f"{company}_2025_CFS_{suffix}.csv")
                for company in run_analysis.MODELS
            ], ignore_index=True)
            for name in names:
                with self.subTest(name=name):
                    aggregate = pd.read_csv(outputs / f"{name}.csv")
                    fields = list(companies.columns.intersection(aggregate.columns))
                    self.assertTrue({"기업", "규칙"}.issubset(fields))
                    pd.testing.assert_frame_equal(
                        companies[fields].sort_values(fields, ignore_index=True),
                        aggregate[fields].sort_values(fields, ignore_index=True))
