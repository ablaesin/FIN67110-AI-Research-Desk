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

    def test_profitable_company_without_complete_debt_bridge_uses_earnings_book_method(self) -> None:
        evidence = _base_evidence(net_income=120, operating_income=150, revenue=1000, equity=800,
                                  cfo=105, capex=15)
        result = company_valuation_service.build(evidence)
        self.assertEqual(result["status"], "complete")
        self.assertIn("residual-income", result["method"])
        self.assertIn("forecast_years", result["scenarios"]["base"])
        self.assertGreaterEqual(result["scenarios"]["base"]["forecast_years"], 5)
        self.assertLess(result["scenarios"]["bear"]["equity_value_per_share"], result["scenarios"]["base"]["equity_value_per_share"])
        self.assertLess(result["scenarios"]["base"]["equity_value_per_share"], result["scenarios"]["bull"]["equity_value_per_share"])

    def test_loss_making_company_uses_revenue_to_profitability_without_current_tax_benefit(self) -> None:
        evidence = _base_evidence(net_income=-100, operating_income=-120, revenue=1000, equity=300,
                                  cfo=80, capex=20, long_debt=100, cash=250, investments=50)
        evidence["financial_inputs"]["tax"] = {"tax_treatment": "loss_making_no_normalized_tax_rate"}
        evidence["financial_inputs"]["annual_history"]["revenue"] = [
            {"value": 1000, "period_end": "2025-12-31"}, {"value": 750, "period_end": "2024-12-31"}, {"value": 550, "period_end": "2023-12-31"}
        ]
        result = company_valuation_service.build(evidence)
        self.assertEqual(result["status"], "complete")
        self.assertIn("revenue-to-profitability", result["method"])
        self.assertIn("no assumed tax benefit", " ".join(result["limitations"]))

    def test_relative_crosscheck_is_visible_but_not_used_as_intrinsic_value(self) -> None:
        evidence = _base_evidence(net_income=120, operating_income=150, revenue=1000, equity=800, cfo=105, capex=15)
        evidence["relative_valuation"] = {
            "target": "TEST", "peers": ["PEER"], "source": "Synthetic authorized source", "method": "Synthetic method", "information_limit": "Synthetic limitation",
            "by_ticker": {"TEST": {"earnings_multiple": {"p25": 10, "median": 12, "p75": 15}, "revenue_multiple": {"p25": 1, "median": 1.2, "p75": 1.5}},
                          "PEER": {"earnings_multiple": {"p25": 9, "median": 11, "p75": 13}, "revenue_multiple": {"p25": .8, "median": 1, "p75": 1.2}}},
        }
        result = company_valuation_service.build(evidence)
        self.assertIn("relative_valuation_crosscheck", result)
        self.assertEqual(result["relative_valuation_crosscheck"]["earnings"]["target_historical_implied_per_share"]["median"], 12 * 12)
        self.assertTrue(result["valuation_consistency_review"]["material_discrepancy"])
        self.assertAlmostEqual(result["valuation_consistency_review"]["threshold"], .30)


def _base_evidence(*, net_income, operating_income, revenue, equity, cfo, capex, cash=100, investments=None, long_debt=None):
    """Minimal dated evidence; intentionally omits full FCFF bridge inputs."""
    def fact(value):
        return {"value": value, "period_end": "2025-12-31", "as_of": "2025-12-31", "source": "SEC 10-K"}
    balance = {"cash_and_cash_equivalents": fact(cash)}
    if investments is not None: balance["short_term_investments"] = fact(investments)
    if long_debt is not None: balance["long_term_debt"] = fact(long_debt)
    return {
        "release_date": "2026-02-15",
        "price": {"value": 20, "date": "2026-02-14"},
        "annual_numbers": {"net_income": fact(net_income), "operating_income": fact(operating_income), "revenue": fact(revenue), "equity": fact(equity), "cash_from_operations": fact(cfo), "capital_expenditures": fact(capex), "diluted_eps": fact(12)},
        "financial_inputs": {"tax": {"tax_treatment": "profitable_calculated_effective_tax_rate", "effective_tax_rate": .21},
                             "current_common_shares_outstanding": fact(10), "balance_sheet": balance,
                             "annual_history": {"revenue": [fact(revenue), fact(revenue * .8), fact(revenue * .6)]}},
        "valuation_market_inputs": {"beta": {"value": 1.0}, "risk_free_rate": {"value": .04}, "equity_risk_premium": {"value": .05}},
    }


if __name__ == "__main__":
    unittest.main()
