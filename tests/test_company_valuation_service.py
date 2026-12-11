"""Safeguards for integration around the deterministic FCFF engine."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import company_valuation_service


class CompanyValuationServiceTests(unittest.TestCase):
    def test_old_runs_are_labelled_not_ready(self) -> None:
        result = company_valuation_service.build({})
        self.assertEqual(result["status"], "not_ready")
        self.assertIn("predates", result["limitations"][0])

    def test_missing_noncontrolling_interest_is_not_silently_zero(self) -> None:
        evidence = {
            "financial_inputs": {
                "tax": {"tax_treatment": "profitable_calculated_effective_tax_rate", "effective_tax_rate": .2},
                "annual_history": {"operating_income": [{"value": 10, "period_end": "2025-12-31"}]},
                "balance_sheet": {"current_debt": {"value": 1, "period_end": "2025-12-31"}, "long_term_debt": {"value": 2, "period_end": "2025-12-31"}},
                "prior_balance_sheet": {"current_debt": {"value": 1, "period_end": "2024-12-31"}, "long_term_debt": {"value": 2, "period_end": "2024-12-31"}},
            },
            "valuation_market_inputs": {},
        }
        result = company_valuation_service.build(evidence)
        self.assertEqual(result["status"], "not_ready")
        self.assertTrue(result["limitations"])


if __name__ == "__main__":
    unittest.main()
