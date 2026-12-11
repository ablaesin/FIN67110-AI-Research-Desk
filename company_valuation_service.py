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


def _working_capital(balance: dict[str, Any], label: str, normalization: dict[str, Any] | None = None) -> Any:
    """Use only specifically named operating components, never broad current assets."""
    assets = {name: _sourced(item, name) for name in ("accounts_receivable_current", "inventory")
              if isinstance(item := balance.get(name), dict)}
    liabilities = {name: _sourced(item, name) for name in ("accounts_payable_current", "accrued_liabilities_current")
                   if isinstance(item := balance.get(name), dict)}
    if normalization and normalization.get("period") == label and normalization.get("liability_reduction"):
        reduction = _sourced(normalization["liability_reduction"], "non-operating contingent-consideration adjustment")
        if "accounts_payable_current" not in liabilities:
            raise valuation.ValuationInputError("working-capital normalization requires the reported accounts-payable balance")
        original = liabilities["accounts_payable_current"]
        if reduction.value >= original.value:
            raise valuation.ValuationInputError("working-capital normalization exceeds the reported liability balance")
        liabilities["accounts_payable_current"] = valuation.SourcedValue(
            original.value - reduction.value, original.as_of,
            original.source + "; less " + reduction.source,
        )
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


def _number(evidence: dict[str, Any], label: str) -> float | None:
    """Return one reported annual number; never convert an absent fact to zero."""
    item = evidence.get("annual_numbers", {}).get(label)
    if isinstance(item, dict) and item.get("value") is not None:
        return float(item["value"])
    values = evidence.get("financial_inputs", {}).get("annual_history", {}).get(label, [])
    if values and isinstance(values[0], dict) and values[0].get("value") is not None:
        return float(values[0]["value"])
    return None


def _market_core(evidence: dict[str, Any]) -> tuple[float, float, float, float, float] | None:
    """Return price, beta, risk-free rate, ERP, and common shares when dated inputs exist."""
    market = evidence.get("valuation_market_inputs", {})
    price = evidence.get("price", {})
    shares = evidence.get("financial_inputs", {}).get("current_common_shares_outstanding", {})
    try:
        values = (float(price["value"]), float(market["beta"]["value"]), float(market["risk_free_rate"]["value"]),
                  float(market["equity_risk_premium"]["value"]), float(shares["value"]))
    except (KeyError, TypeError, ValueError):
        return None
    if values[0] <= 0 or values[1] < 0 or values[4] <= 0:
        return None
    return values


def _alternative_result(evidence: dict[str, Any], method: str, cases: dict[str, float], assumptions: dict[str, Any],
                        *, cost_of_equity: float, limitations: list[str] | None = None) -> dict[str, Any]:
    core = _market_core(evidence)
    assert core is not None  # callers validate this first
    price = core[0]
    if any(value <= 0 for value in cases.values()):
        raise valuation.ValuationInputError("the alternative valuation produced a non-positive equity value per share")
    return {
        "method": method,
        "status": "complete",
        "information_cutoff": str(evidence.get("release_date") or evidence.get("price", {}).get("date")),
        "market_price": price,
        "cost_of_equity": cost_of_equity,
        # These are equity models.  WACC is deliberately not implied where a
        # complete debt bridge is not available.
        "wacc": None,
        "scenarios": {name: {"equity_value_per_share": value, "wacc": cost_of_equity} for name, value in cases.items()},
        "assumptions": assumptions,
        "sensitivity": {f"scenario_{name}": value for name, value in cases.items()},
        "reverse_dcf_five_year_fcff_growth": None,
        "limitations": limitations or [],
    }


def _earnings_book_value(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """Residual-income equity valuation for profitable companies without a full FCFF bridge.

    It is useful for cyclicals and financial firms because it values normalized
    owner earnings relative to reported common equity.  It does not label an
    incomplete debt bridge as FCFF.
    """
    core = _market_core(evidence)
    net_income, equity = _number(evidence, "net_income"), _number(evidence, "equity")
    cfo, capex = _number(evidence, "cash_from_operations"), _number(evidence, "capital_expenditures")
    if core is None or net_income is None or equity is None or net_income <= 0 or equity <= 0:
        return None
    # When cash-flow facts exist, average accrual earnings and reported cash
    # earnings after capex.  This smooths one-period cyclicality without using
    # an unsourced sector multiple.  If cash facts do not exist, keep reported
    # net income rather than fabricate a cash conversion.
    cash_earnings = cfo - capex if cfo is not None and capex is not None else None
    cfo_history, capex_history = _history(evidence.get("financial_inputs", {}), "cash_from_operations"), _history(evidence.get("financial_inputs", {}), "capital_expenditures")
    historical_cash_earnings = [left - right for left, right in zip(cfo_history, capex_history) if left - right > 0]
    normalized_cash_earnings = (sum(historical_cash_earnings) / len(historical_cash_earnings)
                                if historical_cash_earnings else cash_earnings)
    normalized = ((net_income + normalized_cash_earnings) / 2
                  if normalized_cash_earnings is not None and normalized_cash_earnings > 0 else net_income)
    _, beta, risk_free, erp, shares = core
    cost_equity = risk_free + beta * erp
    if cost_equity <= .03:
        return None
    # A residual-income terminal model.  The scenarios change normalized
    # earnings and perpetuity growth symmetrically; terminal growth stays below
    # the CAPM cost of equity in every case.
    settings = {"bear": (.75, .01), "base": (1.00, .02), "bull": (1.15, .025)}
    cases: dict[str, float] = {}
    for name, (earnings_factor, growth) in settings.items():
        if growth >= cost_equity:
            return None
        residual_income = normalized * earnings_factor - cost_equity * equity
        cases[name] = (equity + residual_income / (cost_equity - growth)) / shares
    return _alternative_result(
        evidence,
        "normalized earnings and residual-income valuation; used because a complete FCFF enterprise-to-equity bridge is unavailable",
        cases,
        {
            "reported_net_income": net_income,
            "reported_cash_earnings_after_capex": cash_earnings,
            "three_year_average_cash_earnings_after_capex": normalized_cash_earnings,
            "normalized_earnings": normalized,
            "reported_common_equity": equity,
            "cost_of_equity": cost_equity,
            "scenario_rules": "normalized earnings average reported net income with the available three-year average cash from operations less capital expenditures; bear/base/bull use 75%/100%/115% of normalized earnings and 1.0%/2.0%/2.5% terminal growth; residual income is normalized earnings less the equity charge",
        },
        cost_of_equity=cost_equity,
        limitations=["This is an equity residual-income cross-check, not FCFF. It cannot replace a complete operating working-capital and debt review."],
    )


def _revenue_profitability_value(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """Revenue-to-profitability valuation for loss-making operating companies.

    Forecast tax applies only after forecast EBIT becomes positive.  It is not
    an effective-tax-rate shortcut for the current loss.
    """
    core = _market_core(evidence)
    revenue, operating_income = _number(evidence, "revenue"), _number(evidence, "operating_income")
    if core is None or revenue is None or operating_income is None or revenue <= 0 or operating_income >= 0:
        return None
    inputs = evidence.get("financial_inputs", {})
    history = _history(inputs, "revenue")
    if len(history) < 3 or min(history) <= 0:
        return None
    growth_rates = [history[i] / history[i - 1] - 1 for i in range(1, len(history))]
    observed_growth = sum(growth_rates) / len(growth_rates)
    # Half, three-quarters, and all of observed growth, bounded so five years
    # of high historical growth is not mechanically extrapolated forever.
    growths = [max(-.05, min(.20, observed_growth * .50)), max(-.03, min(.25, observed_growth * .75)), max(0.0, min(.30, observed_growth))]
    terminal_margins = [.05, .12, .18]
    reinvestment = [.50, .40, .30]
    terminal_growths = [.02, .025, .03]
    price, beta, risk_free, erp, shares = core
    cost_equity = risk_free + beta * erp
    if cost_equity <= max(terminal_growths):
        return None
    balance = inputs.get("balance_sheet", {})
    cash = balance.get("cash_and_cash_equivalents", {})
    investments = balance.get("short_term_investments", {})
    long_debt = balance.get("long_term_debt", {})
    if not all(isinstance(item, dict) and item.get("value") is not None for item in (cash, long_debt)):
        return None
    net_cash = float(cash["value"]) + (float(investments["value"]) if isinstance(investments, dict) and investments.get("value") is not None else 0.0) - float(long_debt["value"])
    current_margin = operating_income / revenue
    cases: dict[str, float] = {}
    for name, growth, margin, reinvest, terminal_growth in zip(("bear", "base", "bull"), growths, terminal_margins, reinvestment, terminal_growths):
        pv = 0.0
        for year in range(1, 6):
            forecast_revenue = revenue * (1 + growth) ** year
            forecast_margin = current_margin + (margin - current_margin) * year / 5
            ebit = forecast_revenue * forecast_margin
            # Loss years receive no artificial tax benefit in this model.
            fcff = max(ebit, 0.0) * (1 - .21) * (1 - reinvest)
            pv += fcff / (1 + cost_equity) ** year
        terminal_revenue = revenue * (1 + growth) ** 5
        terminal_fcff = terminal_revenue * margin * (1 - .21) * (1 - reinvest)
        terminal_value = terminal_fcff * (1 + terminal_growth) / (cost_equity - terminal_growth)
        cases[name] = (pv + terminal_value / (1 + cost_equity) ** 5 + net_cash) / shares
    return _alternative_result(
        evidence,
        "revenue-to-profitability enterprise valuation; used because current operating income is negative",
        cases,
        {
            "current_revenue": revenue,
            "current_operating_margin": current_margin,
            "observed_two_year_revenue_growth": observed_growth,
            "cost_of_equity": cost_equity,
            "net_cash_after_reported_long_term_debt": net_cash,
            "scenario_rules": "five-year revenue growth uses 50%/75%/100% of observed two-year growth, bounded at 20%/25%/30%; terminal EBIT margins are 5%/12%/18%; terminal reinvestment is 50%/40%/30%; tax is 21% only on positive forecast EBIT",
        },
        cost_of_equity=cost_equity,
        limitations=["Forward profitability and terminal-margin assumptions are scenario assumptions, not management guidance. Current losses receive no assumed tax benefit."],
    )


def build(evidence: dict[str, Any]) -> dict[str, Any]:
    """Return either a complete FCFF range or explicit, reviewable blockers."""
    result: dict[str, Any] = {"method": "deterministic FCFF valuation; separate from the course worksheet", "status": "not_ready", "limitations": []}
    financial = evidence.get("financial_inputs", {})
    market = evidence.get("valuation_market_inputs", {})
    if not isinstance(financial, dict) or not financial:
        result["limitations"].append("Saved run predates the traceable financial-input collection layer.")
        return result
    tax = financial.get("tax", {})
    # FCFF has the highest input standard.  A company that fails that standard
    # may still have enough dated evidence for a clearly labelled equity or
    # forward-profitability valuation, so try those methods before reporting
    # an unavailable value.
    if tax.get("tax_treatment") not in {"profitable_calculated_effective_tax_rate", "profitable_reported_effective_tax_rate"}:
        alternate = _revenue_profitability_value(evidence) or _earnings_book_value(evidence)
        if alternate is not None:
            return alternate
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
        # The collector writes a review record when the selected annual filing
        # has no separately reported material claim beyond debt and NCI.  This
        # is an explicit, reviewable zero -- never a missing-tag default.
        other_claims = financial.get("other_material_claims")
        if other_claims is None:
            raise valuation.ValuationInputError("other material claims have not been reviewed for the enterprise-to-equity bridge")
        prior_normalization = financial.get("working_capital_normalization")
        inputs = valuation.FinancialInputs(
            _sourced(current.get("operating_income", {}), "operating income"),
            valuation.SourcedValue(float(tax["effective_tax_rate"]), str(current["operating_income"]["period_end"]), str(tax.get("effective_tax_rate_source"))),
            _sourced(current.get("depreciation_and_amortization", {}), "depreciation and amortization"),
            _sourced(current.get("capital_expenditures", {}), "capital expenditures"),
            _working_capital(balances, "current operating working capital", prior_normalization),
            _working_capital(prior, "prior operating working capital", prior_normalization),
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
            "working_capital_normalization": prior_normalization,
        })
        return result
    except (KeyError, TypeError, ValueError, valuation.ValuationInputError) as error:
        alternate = _earnings_book_value(evidence) or _revenue_profitability_value(evidence)
        if alternate is not None:
            alternate.setdefault("limitations", []).append("FCFF was not used: " + str(error))
            return alternate
        result["limitations"].append(str(error))
        return result
