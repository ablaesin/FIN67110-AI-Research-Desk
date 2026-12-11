"""Safeguards for integration around the deterministic FCFF engine."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import company_valuation_service


class CompanyValuationServiceTests(unittest.TestCase):

    def test_failed_loss_maker_alternative_does_not_abort_the_research_run(self) -> None:
        evidence = {"financial_inputs": {"tax": {"tax_treatment": "loss_making_no_effective_tax_rate"}}}
        with patch.object(company_valuation_service, "_revenue_profitability_value", side_effect=company_valuation_service.valuation.ValuationInputError("non-positive equity value")), \
             patch.object(company_valuation_service, "_earnings_book_value", return_value=None):
            result = company_valuation_service._legacy_build(evidence)
        self.assertEqual(result["status"], "not_ready")
        self.assertIn("revenue-to-profitability valuation was not completed", " ".join(result["limitations"]))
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

    def test_forward_comparable_scenarios_are_economically_ordered(self) -> None:
        evidence = _base_evidence(net_income=120, operating_income=150, revenue=1000, equity=800, cfo=105, capex=15)
        evidence["ticker"] = "TEST"
        evidence["relative_valuation"] = {
            "target": "TEST", "peers": ["LOWMULT"], "by_ticker": {
                "TEST": {"earnings_multiple": {"p25": 10, "median": 15, "p75": 20, "observations": 5},
                         "revenue_multiple": {"p25": 1, "median": 2, "p75": 3, "observations": 5}},
                "LOWMULT": {"earnings_multiple": {"p25": 2, "median": 3, "p75": 4, "observations": 5},
                            "revenue_multiple": {"p25": .2, "median": .3, "p75": .4, "observations": 5}},
            },
        }
        result = company_valuation_service.build(evidence)
        values = [result["scenarios"][name]["equity_value_per_share"] for name in ("bear", "base", "bull")]
        self.assertLess(values[0], values[1])
        self.assertLess(values[1], values[2])

    def test_profitable_forward_case_uses_disclosed_seventy_thirty_weights(self) -> None:
        evidence = _base_evidence(net_income=120, operating_income=150, revenue=1000, equity=800, cfo=105, capex=15)
        evidence["ticker"] = "TEST"
        evidence["relative_valuation"] = {
            "target": "TEST", "peers": [], "by_ticker": {
                "TEST": {"earnings_multiple": {"p25": 10, "median": 10, "p75": 10},
                         "revenue_multiple": {"p25": 2, "median": 2, "p75": 2}},
            },
        }
        result = company_valuation_service.build(evidence)
        base = result["scenarios"]["base"]
        expected = .70 * base["forward_earnings_value"] + .30 * base["forward_revenue_value"]
        self.assertAlmostEqual(base["equity_value_per_share"], expected)
        self.assertEqual(result["assumptions"]["methodology_weights"], {"forward_price_to_earnings": .70, "forward_price_to_sales": .30})

    def test_positive_eps_and_net_income_can_support_pe_when_operating_income_tag_is_absent(self) -> None:
        evidence = _base_evidence(net_income=120, operating_income=0, revenue=1000, equity=800, cfo=105, capex=15)
        evidence["annual_numbers"].pop("operating_income")
        evidence["ticker"] = "TEST"
        evidence["relative_valuation"] = {"target": "TEST", "peers": [], "by_ticker": {"TEST": {
            "earnings_multiple": {"p25": 10, "median": 12, "p75": 14},
            "revenue_multiple": {"p25": 1, "median": 1.2, "p75": 1.4},
        }}}
        result = company_valuation_service.build(evidence)
        self.assertIn("forward earnings", result["method"])
        self.assertIsNotNone(result["scenarios"]["base"]["forward_earnings_value"])

    def test_market_premium_to_target_history_requires_substantive_review(self) -> None:
        result = {"market_price": 200, "scenarios": {"base": {"equity_value_per_share": 100}},
                  "relative_valuation_crosscheck": {"earnings": {"target_historical_implied_per_share": {"median": 100}}}}
        company_valuation_service._attach_consistency_review(result)
        review = result["valuation_consistency_review"]
        self.assertTrue(review["material_discrepancy"])
        self.assertTrue(any(item["reference"] == "market price versus target historical median" for item in review["comparisons"]))

    def test_segment_or_product_growth_is_not_consolidated_annual_guidance(self) -> None:
        evidence = {"earnings_release_excerpt": (
            "For the full-year fiscal 2027, product revenue is expected to grow 39%. "
            "Microsoft Cloud revenue increased 31% in the quarter."
        )}
        self.assertIsNone(company_valuation_service._guidance_growth(evidence))

    def test_consolidated_annual_revenue_guidance_is_retained(self) -> None:
        evidence = {"earnings_release_excerpt": (
            "For the full year, consolidated revenue is expected to grow 8%."
        )}
        self.assertAlmostEqual(company_valuation_service._guidance_growth(evidence), .08)

    def test_explicit_annual_guidance_controls_the_next_year_growth_anchor(self) -> None:
        evidence = {
            "financial_inputs": {"annual_history": {
                "revenue": [{"value": 300.0}, {"value": 150.0}, {"value": 100.0}],
                "net_income": [{"value": 30.0}, {"value": 15.0}, {"value": 10.0}],
            }},
            "earnings_release_excerpt": "For the fiscal year, consolidated revenue is expected to grow 12%.",
        }
        anchor, detail = company_valuation_service._forward_growth(evidence, profitable=True)
        self.assertAlmostEqual(anchor, .12)
        self.assertEqual(detail["growth_anchor_source"], "explicit consolidated annual revenue guidance")

    def test_completed_valuation_uses_symmetric_fifteen_percent_decision_threshold(self) -> None:
        result = {"status": "complete", "market_price": 100,
                  "scenarios": {"bear": {"equity_value_per_share": 110}, "base": {"equity_value_per_share": 116}, "bull": {"equity_value_per_share": 125}}}
        company_valuation_service._attach_recommendation(result)
        self.assertEqual(result["recommendation"]["rating"], "Buy")
        result["scenarios"] = {"bear": {"equity_value_per_share": 70}, "base": {"equity_value_per_share": 84}, "bull": {"equity_value_per_share": 95}}
        company_valuation_service._attach_recommendation(result)
        self.assertEqual(result["recommendation"]["rating"], "Sell")
        result["scenarios"] = {"bear": {"equity_value_per_share": 85}, "base": {"equity_value_per_share": 105}, "bull": {"equity_value_per_share": 120}}
        company_valuation_service._attach_recommendation(result)
        self.assertEqual(result["recommendation"]["rating"], "Hold")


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
