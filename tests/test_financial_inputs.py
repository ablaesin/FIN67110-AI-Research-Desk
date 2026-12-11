"""Regression tests for Phase 1 valuation-input evidence collection."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import desk


def annual(value: float, end: str, filed: str, tag: str, *, unit: str = "USD") -> dict:
    return {"val": value, "start": f"{end[:4]}-01-01", "end": end, "filed": filed,
            "form": "10-K", "fp": "FY", "accn": "0000000000-00-000001", "unit": unit, "tag": tag}


def instant(value: float, end: str, filed: str, tag: str, *, namespace: str = "us-gaap") -> dict:
    return {"val": value, "end": end, "filed": filed, "form": "10-K", "fp": "FY",
            "accn": "0000000000-00-000001", "unit": "shares" if namespace == "dei" else "USD", "tag": tag}


def facts_for(rows: dict[str, list[dict]], *, dei: dict[str, list[dict]] | None = None) -> dict:
    return {"facts": {"us-gaap": {tag: {"units": {"USD": values}} for tag, values in rows.items()},
                      "dei": {tag: {"units": {"shares": values}} for tag, values in (dei or {}).items()}}}


class FinancialInputTests(unittest.TestCase):
    def test_ko_uses_aligned_profitable_calculated_tax_rate_and_current_shares(self) -> None:
        end, filed = "2025-12-31", "2026-02-20"
        facts = facts_for({
            "Revenues": [annual(47_941, end, filed, "Revenues")],
            "OperatingIncomeLoss": [annual(13_762, end, filed, "OperatingIncomeLoss")],
            "IncomeTaxExpenseBenefit": [annual(2_861, end, filed, "IncomeTaxExpenseBenefit")],
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": [annual(15_998, end, filed, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
            "CashAndCashEquivalentsAtCarryingValue": [instant(10_270, end, filed, "CashAndCashEquivalentsAtCarryingValue")],
            "LongTermDebtAndCapitalLeaseObligations": [instant(42_119, end, filed, "LongTermDebtAndCapitalLeaseObligations")],
        }, dei={"EntityCommonStockSharesOutstanding": [instant(4_300, "2026-02-18", filed, "EntityCommonStockSharesOutstanding", namespace="dei")]})
        numbers = desk.annual_numbers(facts, as_of="2026-10-27")
        inputs = desk.valuation_inputs(facts, numbers, as_of="2026-10-27", release={"acceptanceDateTime": "2026-10-27T10:58:13Z"})
        self.assertEqual(inputs["tax"]["tax_treatment"], "profitable_calculated_effective_tax_rate")
        self.assertAlmostEqual(inputs["tax"]["effective_tax_rate"], 2_861 / 15_998)
        self.assertEqual(inputs["balance_sheet"]["long_term_debt"]["value"], 42_119)
        self.assertEqual(inputs["current_common_shares_outstanding"]["value"], 4_300)

    def test_tol_uses_reported_annual_tax_rate_when_consolidated_pretax_tag_is_absent(self) -> None:
        end, filed = "2025-10-31", "2025-12-19"
        facts = facts_for({
            "Revenues": [annual(10_967, end, filed, "Revenues")],
            "OperatingIncomeLoss": [annual(1_721, end, filed, "OperatingIncomeLoss")],
            "IncomeTaxExpenseBenefit": [annual(445, end, filed, "IncomeTaxExpenseBenefit")],
            "EffectiveIncomeTaxRateContinuingOperations": [annual(.248, end, filed, "EffectiveIncomeTaxRateContinuingOperations", unit="pure")],
            "CashAndCashEquivalentsAtCarryingValue": [instant(1_000, end, filed, "CashAndCashEquivalentsAtCarryingValue")],
        }, dei={"EntityCommonStockSharesOutstanding": [instant(95, "2025-12-17", filed, "EntityCommonStockSharesOutstanding", namespace="dei")]})
        numbers = desk.annual_numbers(facts, as_of="2026-12-07")
        inputs = desk.valuation_inputs(facts, numbers, as_of="2026-12-07", release={})
        self.assertNotIn("income_before_income_taxes", numbers)
        self.assertEqual(inputs["tax"]["tax_treatment"], "profitable_reported_effective_tax_rate")
        self.assertEqual(inputs["tax"]["effective_tax_rate"], .248)
        self.assertEqual(inputs["tax"]["reported_effective_tax_rate"]["tag"], "EffectiveIncomeTaxRateContinuingOperations")
        self.assertEqual(inputs["current_common_shares_outstanding"]["value"], 95)

    def test_snow_loss_does_not_apply_effective_tax_rate(self) -> None:
        end, filed = "2026-01-31", "2026-03-20"
        facts = facts_for({
            "RevenueFromContractWithCustomerExcludingAssessedTax": [annual(4_684, end, filed, "RevenueFromContractWithCustomerExcludingAssessedTax")],
            "OperatingIncomeLoss": [annual(-1_435, end, filed, "OperatingIncomeLoss")],
            "IncomeTaxExpenseBenefit": [annual(17, end, filed, "IncomeTaxExpenseBenefit")],
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": [annual(-1_312, end, filed, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")],
            "EffectiveIncomeTaxRateContinuingOperations": [annual(-.013, end, filed, "EffectiveIncomeTaxRateContinuingOperations", unit="pure")],
        })
        numbers = desk.annual_numbers(facts, as_of="2026-12-02")
        inputs = desk.valuation_inputs(facts, numbers, as_of="2026-12-02", release={})
        self.assertEqual(inputs["tax"]["tax_treatment"], "loss_making_no_normalized_tax_rate")
        self.assertIsNone(inputs["tax"]["effective_tax_rate"])

    def test_inputs_exclude_facts_filed_after_the_release_cutoff(self) -> None:
        facts = facts_for({"Revenues": [
            annual(100, "2025-12-31", "2026-02-01", "Revenues"),
            annual(200, "2026-12-31", "2027-02-01", "Revenues"),
        ]})
        numbers = desk.annual_numbers(facts, as_of="2026-12-02")
        inputs = desk.valuation_inputs(facts, numbers, as_of="2026-12-02", release={"acceptanceDateTime": "2026-12-02T21:06:39Z"})
        self.assertEqual(inputs["fiscal_period_end"], "2025-12-31")
        self.assertEqual(inputs["annual_history"]["revenue"][0]["value"], 100)
        self.assertEqual(inputs["information_cutoff"]["release_acceptance_timestamp"], "2026-12-02T21:06:39Z")

    def test_annual_history_rejects_a_q4_context_mislabeled_as_fy(self) -> None:
        annual_row = annual(1_000, "2025-12-31", "2026-02-01", "Revenues")
        q4_row = {**annual(250, "2025-12-31", "2026-02-01", "Revenues"), "start": "2025-10-01"}
        facts = facts_for({"Revenues": [annual_row, q4_row]})
        history = desk.annual_metric_history(facts, "revenue", ("Revenues",), as_of="2026-12-02")
        self.assertEqual([row["value"] for row in history], [1_000])


if __name__ == "__main__":
    unittest.main()
