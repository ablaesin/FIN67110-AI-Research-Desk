"""Direct regression tests for the separate Phase 2 FCFF engine."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


PATH = Path(__file__).resolve().parents[1] / "skills" / "company-valuation" / "valuation.py"
SPEC = importlib.util.spec_from_file_location("company_valuation", PATH)
valuation = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(valuation)

S = valuation.SourcedValue


def financials(*, operating_income=1_000.0, tax=0.25, da=100.0, capex=120.0, current_nwc=300.0, prior_nwc=250.0):
    return valuation.FinancialInputs(S(operating_income, "2025-12-31", "10-K"), S(tax, "2025-12-31", "10-K"),
                                     S(da, "2025-12-31", "10-K"), S(capex, "2025-12-31", "10-K"),
                                     S(current_nwc, "2025-12-31", "10-K"), S(prior_nwc, "2024-12-31", "10-K"))


def structure(*, cash=200.0, non_operating_assets=0.0, debt=400.0, nci=20.0, claims=10.0, shares=100.0):
    return valuation.CapitalStructure(S(cash, "2025-12-31", "10-K"), S(non_operating_assets, "2025-12-31", "10-K"),
                                      S(debt, "2025-12-31", "10-K"), S(nci, "2025-12-31", "10-K"), S(claims, "2025-12-31", "10-K"),
                                      S(shares, "2025-12-31", "10-K cover"))


def market(*, beta=1.0):
    return valuation.MarketInputs(S(beta, "2025-12-31", "LSEG beta export"), S(.04, "2025-12-31", "Treasury"),
                                  S(.05, "2025-12-31", "ERP methodology"), S(.06, "2025-12-31", "10-K debt note"),
                                  S(1_000.0, "2025-12-31", "LSEG close * shares"))


class CompanyValuationTests(unittest.TestCase):
    def test_fcff_uses_nopat_and_operating_working_capital_change(self):
        values = financials()
        self.assertEqual(valuation.nopat(values), 750.0)
        self.assertEqual(valuation.change_in_operating_working_capital(values), 50.0)
        self.assertEqual(valuation.fcff(values), 680.0)

    def test_working_capital_excludes_financing_balances_and_keeps_sources(self):
        balance = valuation.WorkingCapitalBalance(
            {"receivables": S(80, "2025-12-31", "10-K balance sheet"), "inventory": S(120, "2025-12-31", "10-K balance sheet")},
            {"accounts payable": S(70, "2025-12-31", "10-K balance sheet")},
            {"cash": S(50, "2025-12-31", "10-K balance sheet"), "debt": S(90, "2025-12-31", "10-K balance sheet")},
        )
        self.assertEqual(balance.value().value, 130)
        with self.assertRaises(valuation.ValuationInputError):
            valuation.WorkingCapitalBalance({"cash": S(1, "2025-12-31", "10-K")}, {"accounts payable": S(1, "2025-12-31", "10-K")}, {})
        with self.assertRaises(valuation.ValuationInputError):
            valuation.WorkingCapitalBalance({"inventory": S(1, "2025-12-31", "10-K")}, {"fairlife contingent consideration": S(1, "2025-12-31", "10-K")}, {})

    def test_debt_and_noncontrolling_interests_reduce_equity_value(self):
        self.assertEqual(valuation.equity_value_per_share(2_000.0, structure()), 17.7)
        self.assertEqual(valuation.equity_value_per_share(2_000.0, structure(non_operating_assets=80.0)), 18.5)
        with self.assertRaises(valuation.ValuationInputError):
            valuation.CapitalStructure(S(200, "2025-12-31", "10-K"), S(0, "2025-12-31", "10-K"), S(400, "2025-12-31", "10-K"),
                                       S(20, "2025-12-31", "10-K"), S(10, "2025-12-31", "10-K"),
                                       S(100, "2025-12-31", "weighted-average diluted shares"))

    def test_captive_finance_asset_and_funding_stay_together(self):
        pair = valuation.FinancialAssetFundingPair(S(200.816, "2025-10-31", "10-K mortgage loans held for sale"),
                                                   S(150.0, "2025-10-31", "10-K mortgage company loan facility"))
        self.assertAlmostEqual(pair.net_financial_asset(), 50.816)

    def test_missing_or_loss_making_inputs_do_not_become_zero(self):
        with self.assertRaises(valuation.ValuationInputError):
            financials(operating_income=-1)
        with self.assertRaises(valuation.ValuationInputError):
            valuation.SourcedValue(1, "", "10-K")

    def test_capm_and_wacc_are_deterministic_and_dated(self):
        rate = valuation.wacc(market(), structure(), .25)
        self.assertAlmostEqual(valuation.capm_cost_of_equity(market()), .09)
        self.assertAlmostEqual(rate, .07714285714285714)

    def test_beta_requires_matched_returns_and_uses_ols_slope(self):
        self.assertAlmostEqual(valuation.matched_return_beta([.02, .04, -.02], [.01, .02, -.01]), 2.0)
        with self.assertRaises(valuation.ValuationInputError):
            valuation.matched_return_beta([.01], [.01])

    def test_terminal_growth_and_information_inputs_are_guarded(self):
        with self.assertRaises(valuation.ValuationInputError):
            valuation.enterprise_value(100, .08, valuation.Scenario("bad", .03, .08))
        with self.assertRaises(valuation.ValuationInputError):
            valuation.valuation_range(financials(), market(), structure(), (valuation.Scenario("base", .03, .02),), "2025-12-30")

    def test_history_methodology_changes_assumptions_for_stable_and_cyclical_cases(self):
        stable = valuation.scenario_assumptions([100, 104, 108], [.20, .20, .21], [10, 11, 12])
        cyclical = valuation.scenario_assumptions([100, 140, 105], [.25, .12, .22], [12, -3, 8])
        self.assertNotEqual(stable[1].five_year_growth, cyclical[1].five_year_growth)
        self.assertLessEqual(stable[2].terminal_growth, .025)
        self.assertLessEqual(cyclical[2].terminal_growth, .025)

    def test_range_sensitivity_and_reverse_dcf(self):
        inputs, capital, assumptions = financials(), structure(), market()
        cases = (valuation.Scenario("bear", .00, .015), valuation.Scenario("base", .03, .02), valuation.Scenario("bull", .05, .025))
        result = valuation.valuation_range(inputs, assumptions, capital, cases)
        self.assertLess(result["bear"]["equity_value_per_share"], result["bull"]["equity_value_per_share"])
        grid = valuation.sensitivity(inputs, capital, result["base"]["wacc"], [.02, .03], [-.01, .01], .02)
        self.assertEqual(len(grid), 4)
        audit_value = valuation.independently_recomputed_equity_value(valuation.fcff(inputs), result["base"]["wacc"], cases[1], capital)
        self.assertAlmostEqual(audit_value, result["base"]["equity_value_per_share"])
        observed = valuation.enterprise_value(valuation.fcff(inputs), result["base"]["wacc"], valuation.Scenario("observed", .03, .02)) + 200 - 400 - 20 - 10
        implied = valuation.reverse_dcf_growth(observed, inputs, assumptions, capital, .02)
        self.assertGreater(implied, -.20)
        self.assertLess(implied, .30)


if __name__ == "__main__":
    unittest.main()
