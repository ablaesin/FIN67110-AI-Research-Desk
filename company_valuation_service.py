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


def _observed_cagr(values: list[float]) -> float | None:
    """Return a multi-year CAGR only for a usable, positive annual series."""
    if len(values) < 3 or min(values) <= 0:
        return None
    return (values[-1] / values[0]) ** (1 / (len(values) - 1)) - 1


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


def _relative_crosscheck(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """Turn derived WRDS multiple distributions into visible, non-controlling checks."""
    saved = evidence.get("relative_valuation", {})
    if not isinstance(saved, dict) or not isinstance(saved.get("by_ticker"), dict):
        return None
    target = str(saved.get("target") or evidence.get("ticker") or "").upper()
    target_history = saved["by_ticker"].get(target, {})
    price = evidence.get("price", {}).get("value")
    shares = evidence.get("financial_inputs", {}).get("current_common_shares_outstanding", {}).get("value")
    eps, revenue = _number(evidence, "diluted_eps"), _number(evidence, "revenue")
    try:
        price, shares = float(price), float(shares)
    except (TypeError, ValueError):
        return None
    output: dict[str, Any] = {"source": saved.get("source"), "method": saved.get("method"),
                              "information_limit": saved.get("information_limit"), "target_history": target_history}
    for name, input_value, per_share in (("earnings", eps, eps), ("revenue", revenue, revenue / shares if revenue is not None else None)):
        values = []
        for peer in saved.get("peers", []):
            stats = saved["by_ticker"].get(peer, {}).get(f"{name}_multiple")
            if isinstance(stats, dict) and isinstance(stats.get("median"), (int, float)):
                values.append(float(stats["median"]))
        peer_median = sorted(values)[len(values) // 2] if values else None
        history = target_history.get(f"{name}_multiple") if isinstance(target_history, dict) else None
        if name == "earnings":
            current_multiple = price / input_value if input_value and input_value > 0 else None
        else:
            current_multiple = price / per_share if per_share and per_share > 0 else None
        entry: dict[str, Any] = {"current_multiple": current_multiple, "target_historical": history, "peer_median": peer_median}
        if per_share and per_share > 0:
            entry["target_historical_implied_per_share"] = {
                key: float(history[key]) * per_share for key in ("p25", "median", "p75") if isinstance(history, dict) and isinstance(history.get(key), (int, float))
            }
            if peer_median is not None:
                entry["peer_median_implied_per_share"] = peer_median * per_share
        output[name] = entry
    return output


def _attach_consistency_review(result: dict[str, Any]) -> dict[str, Any]:
    """Flag material gaps between an intrinsic base case and market cross-checks.

    Relative multiples are not silently blended into intrinsic value.  They
    are an independent check.  A gap of at least 30% requires an explicit
    review in the report and recommendation, rather than a mechanical rating.
    """
    try:
        base = float(result["scenarios"]["base"]["equity_value_per_share"])
    except (KeyError, TypeError, ValueError):
        return result
    crosscheck = result.get("relative_valuation_crosscheck", {})
    comparisons: list[dict[str, Any]] = []
    if isinstance(crosscheck, dict):
        for metric in ("earnings", "revenue"):
            data = crosscheck.get(metric, {})
            if not isinstance(data, dict):
                continue
            implied = data.get("target_historical_implied_per_share", {})
            for source, value in (("target historical median", implied.get("median") if isinstance(implied, dict) else None),
                                  ("peer median", data.get("peer_median_implied_per_share"))):
                if not isinstance(value, (int, float)) or value <= 0:
                    continue
                gap = base / float(value) - 1
                comparisons.append({"metric": metric, "reference": source, "reference_value_per_share": float(value),
                                    "base_value_per_share": base, "difference_from_base": gap,
                                    "investigation_required": abs(gap) >= .30})
    triggers = [item for item in comparisons if item["investigation_required"]]
    result["valuation_consistency_review"] = {
        "threshold": .30,
        "comparisons": comparisons,
        "material_discrepancy": bool(triggers),
        "required_review": (
            "Base intrinsic value differs by at least 30% from one or more historical or peer multiple references. "
            "The methods are not blended. The report must explain differences in growth duration, margins, reinvestment, discount rates, and accounting-capital limits before relying on either result."
            if triggers else
            "No available historical or peer multiple reference differs from the base intrinsic value by 30% or more."
        ),
    }
    return result


def _alternative_result(evidence: dict[str, Any], method: str, cases: dict[str, float], assumptions: dict[str, Any],
                        *, cost_of_equity: float, limitations: list[str] | None = None) -> dict[str, Any]:
    core = _market_core(evidence)
    assert core is not None  # callers validate this first
    price = core[0]
    if any(value <= 0 for value in cases.values()):
        raise valuation.ValuationInputError("the alternative valuation produced a non-positive equity value per share")
    result = {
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
    relative = _relative_crosscheck(evidence)
    if relative:
        result["relative_valuation_crosscheck"] = relative
    return _attach_consistency_review(result)


def _earnings_book_value(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """Multi-stage residual-income valuation when FCFF bridge evidence is incomplete.

    This is an equity model, not a disguised FCFF model.  It projects reported
    earnings through an evidence-derived finite horizon, rolls book equity
    forward at a fading ROE, and discounts the implied distributable earnings.
    That lets a high-ROE business retain a documented growth period without
    treating today's earnings as an immediate no-growth perpetuity.
    """
    core = _market_core(evidence)
    net_income, equity = _number(evidence, "net_income"), _number(evidence, "equity")
    if core is None or net_income is None or equity is None or net_income <= 0 or equity <= 0:
        return None
    inputs = evidence.get("financial_inputs", {})
    revenue_history = _history(inputs, "revenue")
    historical_revenue_cagr = _observed_cagr(revenue_history)
    if historical_revenue_cagr is None:
        return None
    historical_income_cagr = _observed_cagr(_history(inputs, "net_income"))
    # Revenue and earnings reflect different but complementary economics.  A
    # profitable firm can compound earnings faster than sales through operating
    # leverage, mix, and capital efficiency.  Use both reported series when
    # the earnings CAGR is within a broad, reviewable plausibility band rather
    # than mechanically discarding that evidence in favor of revenue alone.
    usable_income_cagr = historical_income_cagr if historical_income_cagr is not None and -.20 <= historical_income_cagr <= .35 else None
    observed_growth = (historical_revenue_cagr + usable_income_cagr) / 2 if usable_income_cagr is not None else historical_revenue_cagr
    _, beta, risk_free, erp, shares = core
    cost_equity = risk_free + beta * erp
    current_roe = net_income / equity
    if cost_equity <= .03 or current_roe <= 0:
        return None
    # Long-lived high-return businesses receive a longer explicit period. A
    # cyclical or lower-return company remains at five years. This is a stated
    # duration rule, not a ticker-specific override.
    forecast_years = 10 if current_roe >= .20 and observed_growth >= .06 else (7 if observed_growth >= .06 else 5)
    terminal_roe = max(cost_equity + .02, current_roe * .70)
    settings = {"bear": (.60, .015), "base": (.85, .025), "bull": (1.00, .03)}
    cases: dict[str, float] = {}
    details: dict[str, dict[str, float]] = {}
    for name, (growth_fraction, terminal_growth) in settings.items():
        five_or_ten_year_growth = min(.20, max(0.0, observed_growth * growth_fraction))
        if terminal_growth >= cost_equity:
            return None
        book, earnings, present_value = equity, net_income, 0.0
        for year in range(1, forecast_years + 1):
            earnings *= 1 + five_or_ten_year_growth
            forecast_roe = current_roe + (terminal_roe - current_roe) * year / forecast_years
            required_book = earnings / forecast_roe
            distributable = earnings - (required_book - book)
            present_value += distributable / (1 + cost_equity) ** year
            book = required_book
        next_earnings = earnings * (1 + terminal_growth)
        next_book = next_earnings / terminal_roe
        terminal_distributable = next_earnings - (next_book - book)
        terminal_value = terminal_distributable / (cost_equity - terminal_growth)
        cases[name] = (present_value + terminal_value / (1 + cost_equity) ** forecast_years) / shares
        details[name] = {"forecast_years": forecast_years, "earnings_growth": five_or_ten_year_growth,
                         "terminal_growth": terminal_growth, "terminal_roe": terminal_roe,
                         "present_value_of_terminal": terminal_value / (1 + cost_equity) ** forecast_years / shares}
    output = _alternative_result(
        evidence,
        "multi-stage residual-income equity valuation; used because a complete FCFF enterprise-to-equity bridge is unavailable",
        cases,
        {
            "reported_net_income": net_income,
            "reported_common_equity": equity,
            "reported_return_on_equity": current_roe,
            "historical_revenue_cagr": historical_revenue_cagr,
            "historical_net_income_cagr": historical_income_cagr,
            "selected_growth_anchor": observed_growth,
            "cost_of_equity": cost_equity,
            "scenario_rules": "bear/base/bull use 60%/85%/100% of a reported growth anchor, capped at 20%, over a 5/7/10-year duration selected from reported growth and ROE. The anchor averages revenue and net-income CAGRs when the net-income CAGR is within -20% to 35%; otherwise it is revenue CAGR. Book equity rolls forward to a terminal ROE equal to 70% of current ROE, but never less than cost of equity plus 2%; terminal growth is 1.5%/2.5%/3.0%",
        },
        cost_of_equity=cost_equity,
        limitations=["This is an equity residual-income method, not FCFF. It uses reported book equity and earnings; acquisitions, buybacks, and unrecorded intangible value can make those accounting measures less representative of economic capital."],
    )
    for name, detail in details.items():
        output["scenarios"][name].update(detail)
    return output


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
    # A loss maker's bull case needs a defensible destination margin.  When
    # saved SEC peer evidence supplies comparable profitable operating margins,
    # use its median as an *upper scenario reference*, bounded below the point
    # where a generic software or platform model would become implausible.
    # The base case remains below that reference and never treats a non-GAAP
    # management metric as a GAAP margin forecast.
    peer_margins: list[float] = []
    for peer in evidence.get("peers", {}).values():
        try:
            margin = float(peer.get("ratios", {}).get("operating_margin", {}).get("value"))
        except (AttributeError, TypeError, ValueError):
            continue
        if 0 < margin < .60:
            peer_margins.append(margin)
    peer_median_margin = sorted(peer_margins)[len(peer_margins) // 2] if peer_margins else None
    bull_margin = min(.35, max(.18, peer_median_margin)) if peer_median_margin is not None else .18
    terminal_margins = [.05, .12, bull_margin]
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
    # A high-growth loss maker is not assumed to become mature in five years.
    # Years 6–10 fade the initially observed growth rate to terminal growth.
    forecast_years = 10 if observed_growth >= .15 else 7
    cases: dict[str, float] = {}
    details: dict[str, dict[str, float]] = {}
    for name, growth, margin, reinvest, terminal_growth in zip(("bear", "base", "bull"), growths, terminal_margins, reinvestment, terminal_growths):
        pv = 0.0
        forecast_revenue = revenue
        for year in range(1, forecast_years + 1):
            annual_growth = growth if year <= 5 else growth + (terminal_growth - growth) * (year - 5) / (forecast_years - 5)
            forecast_revenue *= 1 + annual_growth
            forecast_margin = current_margin + (margin - current_margin) * min(year, 5) / 5
            ebit = forecast_revenue * forecast_margin
            # Loss years receive no artificial tax benefit in this model.
            fcff = max(ebit, 0.0) * (1 - .21) * (1 - reinvest)
            pv += fcff / (1 + cost_equity) ** year
        terminal_fcff = forecast_revenue * margin * (1 - .21) * (1 - reinvest)
        terminal_value = terminal_fcff * (1 + terminal_growth) / (cost_equity - terminal_growth)
        cases[name] = (pv + terminal_value / (1 + cost_equity) ** forecast_years + net_cash) / shares
        details[name] = {"forecast_years": forecast_years, "initial_five_year_revenue_growth": growth,
                         "terminal_growth": terminal_growth, "terminal_ebit_margin": margin,
                         "terminal_reinvestment_rate": reinvest,
                         "present_value_of_terminal": terminal_value / (1 + cost_equity) ** forecast_years / shares}
    output = _alternative_result(
        evidence,
        "revenue-to-profitability enterprise valuation; used because current operating income is negative",
        cases,
        {
            "current_revenue": revenue,
            "current_operating_margin": current_margin,
            "observed_two_year_revenue_growth": observed_growth,
            "cost_of_equity": cost_equity,
            "net_cash_after_reported_long_term_debt": net_cash,
            "peer_operating_margin_reference": peer_median_margin,
            "scenario_rules": "the initial five years use 50%/75%/100% of observed two-year growth, bounded at 20%/25%/30%; high-growth companies then fade that rate to terminal growth through year 10; terminal EBIT margins are 5%/12%/the saved SEC-peer median (or 18% when no usable peer margin exists), bounded at 35%; terminal reinvestment is 50%/40%/30%; tax is 21% only on positive forecast EBIT",
        },
        cost_of_equity=cost_equity,
        limitations=["Forward profitability and terminal-margin assumptions are scenario assumptions, not management guidance. A peer-margin reference is not proof that the issuer will attain that margin. Current losses receive no assumed tax benefit."],
    )
    for name, detail in details.items():
        output["scenarios"][name].update(detail)
    return output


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
        relative = _relative_crosscheck(evidence)
        if relative:
            result["relative_valuation_crosscheck"] = relative
        return _attach_consistency_review(result)
    except (KeyError, TypeError, ValueError, valuation.ValuationInputError) as error:
        alternate = _earnings_book_value(evidence) or _revenue_profitability_value(evidence)
        if alternate is not None:
            alternate.setdefault("limitations", []).append("FCFF was not used: " + str(error))
            return alternate
        result["limitations"].append(str(error))
        return result
