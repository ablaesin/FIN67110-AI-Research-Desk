"""Build a traceable FCFF valuation only from complete saved evidence.

This is separate from ``skills/spinoff-worksheet``.  The course worksheet is
kept as its historical benchmark.  This service is deterministic and produces
a machine-readable limitation list when a conventional FCFF valuation is not
appropriate or cannot be completed.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any


ROOT = Path(__file__).parent
_SPEC = importlib.util.spec_from_file_location("company_valuation", ROOT / "skills" / "company-valuation" / "valuation.py")
if _SPEC is None or _SPEC.loader is None:  # pragma: no cover - repository integrity check
    raise RuntimeError("The company valuation engine is missing.")
valuation = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(valuation)


def _source(item: dict[str, Any]) -> str:
    return f"SEC {item.get('form', 'filing')} {item.get('accession', 'not recorded')}; XBRL {item.get('tag', 'not recorded')}"


def _sourced(item: dict[str, Any], label: str) -> Any:
    if not isinstance(item, dict) or item.get("value") is None:
        raise valuation.ValuationInputError(f"{label} is unavailable")
    when = str(item.get("period_end") or item.get("as_of") or "")
    if not when:
        raise valuation.ValuationInputError(f"{label} has no date")
    return valuation.SourcedValue(float(item["value"]), when, str(item.get("source") or _source(item)))


def _sum_debt(balance: dict[str, Any]) -> tuple[float, str, str] | None:
    current, long_term = balance.get("current_debt"), balance.get("long_term_debt")
    if not isinstance(current, dict) or not isinstance(long_term, dict):
        return None
    if current.get("value") is None or long_term.get("value") is None or current.get("period_end") != long_term.get("period_end"):
        return None
    return float(current["value"]) + float(long_term["value"]), str(current["period_end"]), f"{_source(current)} + {_source(long_term)}"


def _working_capital(balance: dict[str, Any], label: str) -> Any:
    """Use only specifically named operating components, never broad current assets."""
    assets = {name: _sourced(item, name) for name in ("accounts_receivable_current", "inventory")
              if isinstance(item := balance.get(name), dict)}
    liabilities = {name: _sourced(item, name) for name in ("accounts_payable_current", "accrued_liabilities_current")
                   if isinstance(item := balance.get(name), dict)}
    excluded = {name: _sourced(item, name) for name in ("cash_and_cash_equivalents", "current_debt")
                if isinstance(item := balance.get(name), dict)}
    if not assets or not liabilities:
        raise valuation.ValuationInputError(f"{label} has no complete named operating working-capital components")
    return valuation.WorkingCapitalBalance(assets, liabilities, excluded).value()


def _history(inputs: dict[str, Any], label: str) -> list[float]:
    result = []
    for item in inputs.get("annual_history", {}).get(label, []):
        if isinstance(item, dict) and item.get("value") is not None:
            result.append(float(item["value"]))
    return list(reversed(result))


def _scenarios(inputs: dict[str, Any], financials: Any) -> tuple[Any, ...]:
    revenue = _history(inputs, "revenue")
    operating = _history(inputs, "operating_income")
    if len(revenue) < 3 or len(operating) < 3 or min(revenue) <= 0:
        raise valuation.ValuationInputError("three annual revenue and operating-income observations are required for company-specific scenarios")
    margins = [income / sales for income, sales in zip(operating, revenue)]
    # The engine's scenario method needs cash-flow history only to identify a
    # negative cash-flow regime.  Supply observed FCFF only when the complete
    # annual series becomes available; otherwise current FCFF is repeated only
    # for that binary regime check, not as a growth forecast.
    return valuation.scenario_assumptions(revenue, margins, [valuation.fcff(financials)] * len(revenue))


def build(evidence: dict[str, Any]) -> dict[str, Any]:
    """Return either a complete FCFF range or explicit, reviewable blockers."""
    result: dict[str, Any] = {"method": "deterministic FCFF valuation; separate from the course worksheet", "status": "not_ready", "limitations": []}
    financial = evidence.get("financial_inputs", {})
    market = evidence.get("valuation_market_inputs", {})
    if not isinstance(financial, dict) or not financial:
        result["limitations"].append("Saved run predates the traceable financial-input collection layer.")
        return result
    tax = financial.get("tax", {})
    if tax.get("tax_treatment") not in {"profitable_calculated_effective_tax_rate", "profitable_reported_effective_tax_rate"}:
        result["limitations"].append("A positive, applicable annual effective tax rate is unavailable; conventional NOPAT is not calculated.")
        return result
    if market.get("error"):
        result["limitations"].append(f"Market assumption input unavailable: {market['error']}")
        return result
    try:
        annual = financial.get("annual_history", {})
        current = {name: values[0] for name, values in annual.items() if values}
        balances, prior = financial.get("balance_sheet", {}), financial.get("prior_balance_sheet", {})
        current_debt, prior_debt = _sum_debt(balances), _sum_debt(prior)
        if current_debt is None or prior_debt is None:
            raise valuation.ValuationInputError("current and prior total debt are required")
        shares = financial.get("current_common_shares_outstanding")
        cash = balances.get("cash_and_cash_equivalents")
        nci = balances.get("noncontrolling_interests")
        if nci is None:
            raise valuation.ValuationInputError("noncontrolling interests are not explicitly reported as zero or sourced; the equity bridge is incomplete")
        # Other material claims cannot be inferred from the absence of one tag.
        # An explicit source is required before a live output can claim a value.
        other_claims = financial.get("other_material_claims")
        if other_claims is None:
            raise valuation.ValuationInputError("other material claims have not been reviewed for the enterprise-to-equity bridge")
        inputs = valuation.FinancialInputs(
            _sourced(current.get("operating_income", {}), "operating income"),
            valuation.SourcedValue(float(tax["effective_tax_rate"]), str(current["operating_income"]["period_end"]), str(tax.get("effective_tax_rate_source"))),
            _sourced(current.get("depreciation_and_amortization", {}), "depreciation and amortization"),
            _sourced(current.get("capital_expenditures", {}), "capital expenditures"),
            _working_capital(balances, "current operating working capital"),
            _working_capital(prior, "prior operating working capital"),
        )
        debt_cost = financial.get("pre_tax_cost_of_debt", {})
        if debt_cost.get("value") is None:
            raise valuation.ValuationInputError("a dated pre-tax cost of debt is unavailable")
        price = evidence.get("price", {})
        if price.get("value") is None or not price.get("date"):
            raise valuation.ValuationInputError("a dated market price is unavailable")
        market_inputs = valuation.MarketInputs(
            valuation.SourcedValue(float(market["beta"]["value"]), str(market["beta"]["end"]), str(market["beta"]["method"])),
            _sourced(market.get("risk_free_rate", {}), "risk-free rate"),
            _sourced(market.get("equity_risk_premium", {}), "equity risk premium"),
            valuation.SourcedValue(float(debt_cost["value"]), str(debt_cost["as_of"]), str(debt_cost["method"])),
            valuation.SourcedValue(float(price["value"]) * float(shares["value"]), str(price["date"]), "selected market price × dated common shares outstanding"),
        )
        structure = valuation.CapitalStructure(
            _sourced(cash, "cash"), valuation.SourcedValue(0.0, str(cash["period_end"]), "No non-operating assets supplied after explicit bridge review"),
            valuation.SourcedValue(current_debt[0], current_debt[1], current_debt[2]),
            _sourced(nci, "noncontrolling interests"), _sourced(other_claims, "other material claims"),
            _sourced(shares, "current common shares outstanding"),
        )
        cutoff = str(evidence.get("release_date") or price["date"])
        cases = _scenarios(financial, inputs)
        values = valuation.valuation_range(inputs, market_inputs, structure, cases, cutoff)
        base = values["base"]
        reverse = valuation.reverse_dcf_growth(float(price["value"]) * float(shares["value"]), inputs, market_inputs, structure, cases[1].terminal_growth)
        result.update({
            "status": "complete", "information_cutoff": cutoff, "fcff": valuation.fcff(inputs),
            "cost_of_equity": valuation.capm_cost_of_equity(market_inputs), "wacc": base["wacc"], "scenarios": values,
            "sensitivity": valuation.sensitivity(inputs, structure, base["wacc"], [-.03, 0.0, .03, .06], [-.01, 0.0, .01], cases[1].terminal_growth),
            "reverse_dcf_five_year_fcff_growth": reverse,
            "market_price": float(price["value"]),
        })
        return result
    except (KeyError, TypeError, ValueError, valuation.ValuationInputError) as error:
        result["limitations"].append(str(error))
        return result
