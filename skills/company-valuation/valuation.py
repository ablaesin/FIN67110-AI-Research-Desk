"""Deterministic FCFF valuation for profitable nonfinancial companies.

This module is deliberately separate from the course worksheet.  The worksheet
remains the submitted-course benchmark; this code uses a complete FCFF to
enterprise-value bridge only when every required, dated input is supplied.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from statistics import mean, pstdev
from typing import Iterable


class ValuationInputError(ValueError):
    """A valuation input is absent, undated, or economically invalid."""


@dataclass(frozen=True)
class SourcedValue:
    value: float
    as_of: str
    source: str

    def __post_init__(self) -> None:
        if not self.as_of or not self.source or not isfinite(self.value):
            raise ValuationInputError("each valuation input needs a finite value, date, and source")


_FINANCING_WORKING_CAPITAL_WORDS = (
    "cash", "debt", "borrow", "marketable", "tax payable", "mortgage loan", "mortgage company", "escrow",
    "contingent consideration", "acquisition consideration",
)


@dataclass(frozen=True)
class WorkingCapitalBalance:
    """Reviewed operating-current-balance components at one reporting date.

    Excluded financing components remain named and sourced so the reviewer can
    see that they were considered.  They do not enter operating working capital.
    """
    operating_assets: dict[str, SourcedValue]
    operating_liabilities: dict[str, SourcedValue]
    excluded_financing_or_nonoperating: dict[str, SourcedValue]

    def __post_init__(self) -> None:
        if not self.operating_assets or not self.operating_liabilities:
            raise ValuationInputError("working capital needs reviewed operating assets and liabilities")
        for label in list(self.operating_assets) + list(self.operating_liabilities):
            if any(word in label.lower() for word in _FINANCING_WORKING_CAPITAL_WORDS):
                raise ValuationInputError(f"{label} is financing or nonoperating and cannot enter operating working capital")

    def value(self) -> SourcedValue:
        values = list(self.operating_assets.values()) + list(self.operating_liabilities.values())
        dates = {item.as_of for item in values}
        if len(dates) != 1:
            raise ValuationInputError("working-capital components must share one balance-sheet date")
        return SourcedValue(sum(item.value for item in self.operating_assets.values()) - sum(item.value for item in self.operating_liabilities.values()),
                            values[0].as_of, "; ".join(item.source for item in values))


@dataclass(frozen=True)
class CapitalStructure:
    cash: SourcedValue
    non_operating_assets: SourcedValue
    total_debt: SourcedValue
    noncontrolling_interests: SourcedValue
    other_claims: SourcedValue
    diluted_shares: SourcedValue

    def __post_init__(self) -> None:
        if self.diluted_shares.value <= 0:
            raise ValuationInputError("dated diluted shares must be greater than zero")
        if "weighted-average" in self.diluted_shares.source.lower() or "weighted average" in self.diluted_shares.source.lower():
            raise ValuationInputError("use shares outstanding or a dated diluted share estimate, not weighted-average EPS shares")
        for field in (self.cash, self.non_operating_assets, self.total_debt, self.noncontrolling_interests, self.other_claims):
            if field.value < 0:
                raise ValuationInputError("capital-structure values must be non-negative; use the correct bridge field")


@dataclass(frozen=True)
class FinancialAssetFundingPair:
    """A captive-finance asset and the debt that funds it.

    Neither item belongs in core working capital.  The asset is carried as a
    non-operating financial asset and the funding remains debt in the bridge.
    """
    financial_asset: SourcedValue
    associated_debt: SourcedValue

    def __post_init__(self) -> None:
        if self.financial_asset.value < 0 or self.associated_debt.value < 0:
            raise ValuationInputError("financial-subsidiary assets and debt must be non-negative")

    def net_financial_asset(self) -> float:
        return self.financial_asset.value - self.associated_debt.value


@dataclass(frozen=True)
class MarketInputs:
    beta: SourcedValue
    risk_free_rate: SourcedValue
    equity_risk_premium: SourcedValue
    pre_tax_cost_of_debt: SourcedValue
    market_equity_value: SourcedValue

    def __post_init__(self) -> None:
        if self.beta.value < 0:
            raise ValuationInputError("beta cannot be negative in this long-only FCFF model")
        for field in (self.risk_free_rate, self.equity_risk_premium, self.pre_tax_cost_of_debt):
            if not 0 <= field.value < 1:
                raise ValuationInputError("rates must be decimal values from zero through less than one")
        if self.market_equity_value.value <= 0:
            raise ValuationInputError("market equity value must be positive")


@dataclass(frozen=True)
class FinancialInputs:
    operating_income: SourcedValue
    effective_tax_rate: SourcedValue
    depreciation_and_amortization: SourcedValue
    capital_expenditures: SourcedValue
    current_operating_working_capital: SourcedValue
    prior_operating_working_capital: SourcedValue

    def __post_init__(self) -> None:
        if self.operating_income.value <= 0:
            raise ValuationInputError("this FCFF engine is limited to profitable companies; use the Phase 3 method")
        if not 0 <= self.effective_tax_rate.value < 1:
            raise ValuationInputError("effective tax rate must be a decimal from zero through less than one")
        if self.depreciation_and_amortization.value < 0 or self.capital_expenditures.value < 0:
            raise ValuationInputError("D&A and capital expenditures must be reported as positive cash-flow amounts")


@dataclass(frozen=True)
class Scenario:
    name: str
    five_year_growth: float
    terminal_growth: float
    margin_adjustment: float = 0.0


def nopat(inputs: FinancialInputs) -> float:
    return inputs.operating_income.value * (1 - inputs.effective_tax_rate.value)


def change_in_operating_working_capital(inputs: FinancialInputs) -> float:
    """Positive change consumes cash. Financing balances must not enter either input."""
    return inputs.current_operating_working_capital.value - inputs.prior_operating_working_capital.value


def fcff(inputs: FinancialInputs) -> float:
    value = nopat(inputs) + inputs.depreciation_and_amortization.value - inputs.capital_expenditures.value - change_in_operating_working_capital(inputs)
    if not isfinite(value):
        raise ValuationInputError("FCFF could not be calculated from the supplied inputs")
    return value


def capm_cost_of_equity(market: MarketInputs) -> float:
    return market.risk_free_rate.value + market.beta.value * market.equity_risk_premium.value


def validate_information_cutoff(items: Iterable[SourcedValue], cutoff: str) -> None:
    """Refuse data dated after the release-time valuation information set."""
    if not cutoff:
        raise ValuationInputError("a valuation information cutoff is required")
    late = [item for item in items if item.as_of > cutoff]
    if late:
        raise ValuationInputError("valuation input is dated after the stated information cutoff")


def wacc(market: MarketInputs, structure: CapitalStructure, tax_rate: float) -> float:
    if not 0 <= tax_rate < 1:
        raise ValuationInputError("tax rate must be a decimal from zero through less than one")
    debt, equity = structure.total_debt.value, market.market_equity_value.value
    if debt + equity <= 0:
        raise ValuationInputError("capital structure must contain debt or market equity")
    return (equity / (debt + equity) * capm_cost_of_equity(market)
            + debt / (debt + equity) * market.pre_tax_cost_of_debt.value * (1 - tax_rate))


def enterprise_value(base_fcff: float, discount_rate: float, scenario: Scenario, years: int = 5) -> float:
    if base_fcff <= 0:
        raise ValuationInputError("positive base FCFF is required for a perpetuity valuation")
    if not 0 < discount_rate < 1:
        raise ValuationInputError("discount rate must be between zero and one")
    if scenario.terminal_growth < 0 or scenario.terminal_growth >= discount_rate:
        raise ValuationInputError("terminal growth must be non-negative and lower than the discount rate")
    if years < 1:
        raise ValuationInputError("forecast years must be at least one")
    adjusted = base_fcff * (1 + scenario.margin_adjustment)
    if adjusted <= 0:
        raise ValuationInputError("scenario margin adjustment makes FCFF non-positive")
    pv = sum(adjusted * (1 + scenario.five_year_growth) ** year / (1 + discount_rate) ** year for year in range(1, years + 1))
    final_fcff = adjusted * (1 + scenario.five_year_growth) ** years
    terminal = final_fcff * (1 + scenario.terminal_growth) / (discount_rate - scenario.terminal_growth)
    return pv + terminal / (1 + discount_rate) ** years


def equity_value_per_share(enterprise: float, structure: CapitalStructure) -> float:
    equity = (enterprise + structure.cash.value + structure.non_operating_assets.value - structure.total_debt.value
              - structure.noncontrolling_interests.value - structure.other_claims.value)
    return equity / structure.diluted_shares.value


def valuation_range(inputs: FinancialInputs, market: MarketInputs, structure: CapitalStructure,
                    scenarios: Iterable[Scenario], information_cutoff: str | None = None) -> dict[str, dict[str, float]]:
    if information_cutoff:
        validate_information_cutoff((inputs.operating_income, inputs.effective_tax_rate, inputs.depreciation_and_amortization,
                                     inputs.capital_expenditures, inputs.current_operating_working_capital,
                                     inputs.prior_operating_working_capital, market.beta, market.risk_free_rate,
                                     market.equity_risk_premium, market.pre_tax_cost_of_debt, market.market_equity_value,
                                     structure.cash, structure.non_operating_assets, structure.total_debt, structure.noncontrolling_interests,
                                     structure.other_claims, structure.diluted_shares), information_cutoff)
    rate, base = wacc(market, structure, inputs.effective_tax_rate.value), fcff(inputs)
    result: dict[str, dict[str, float]] = {}
    for scenario in scenarios:
        ev = enterprise_value(base, rate, scenario)
        result[scenario.name] = {"enterprise_value": ev, "equity_value_per_share": equity_value_per_share(ev, structure), "wacc": rate}
    return result


def independently_recomputed_equity_value(base_fcff: float, discount_rate: float, scenario: Scenario,
                                          structure: CapitalStructure, years: int = 5) -> float:
    """A separate arithmetic implementation for audit tests and review output."""
    discounted_cashflows = 0.0
    for year in range(1, years + 1):
        discounted_cashflows += base_fcff * (1 + scenario.margin_adjustment) * (1 + scenario.five_year_growth) ** year / (1 + discount_rate) ** year
    final_cashflow = base_fcff * (1 + scenario.margin_adjustment) * (1 + scenario.five_year_growth) ** years
    terminal_value = final_cashflow * (1 + scenario.terminal_growth) / (discount_rate - scenario.terminal_growth)
    enterprise = discounted_cashflows + terminal_value / (1 + discount_rate) ** years
    return ((enterprise + structure.cash.value + structure.non_operating_assets.value - structure.total_debt.value
             - structure.noncontrolling_interests.value - structure.other_claims.value) / structure.diluted_shares.value)


def sensitivity(inputs: FinancialInputs, structure: CapitalStructure, base_wacc: float,
                growth_rates: Iterable[float], wacc_shifts: Iterable[float], terminal_growth: float) -> dict[str, float]:
    """Return per-share base-case values keyed by stated WACC and five-year growth."""
    base = fcff(inputs)
    values: dict[str, float] = {}
    for shift in wacc_shifts:
        rate = base_wacc + shift
        for growth in growth_rates:
            scenario = Scenario("sensitivity", growth, terminal_growth)
            values[f"wacc={rate:.4f};growth={growth:.4f}"] = equity_value_per_share(enterprise_value(base, rate, scenario), structure)
    return values


def reverse_dcf_growth(observed_equity_value: float, inputs: FinancialInputs, market: MarketInputs,
                       structure: CapitalStructure, terminal_growth: float, low: float = -0.20,
                       high: float = 0.30) -> float:
    """Solve the five-year FCFF growth rate implied by a market equity value.

    This bounded bisection result is a diagnostic, not a forecast.
    """
    if observed_equity_value <= 0:
        raise ValuationInputError("observed market equity value must be positive")
    rate, base = wacc(market, structure, inputs.effective_tax_rate.value), fcff(inputs)
    def implied_equity(growth: float) -> float:
        implied = enterprise_value(base, rate, Scenario("reverse", growth, terminal_growth))
        return (implied + structure.cash.value + structure.non_operating_assets.value - structure.total_debt.value
                - structure.noncontrolling_interests.value - structure.other_claims.value)
    lower_value, upper_value = implied_equity(low), implied_equity(high)
    if not lower_value <= observed_equity_value <= upper_value:
        raise ValuationInputError("observed equity value is outside the stated reverse-DCF growth bounds")
    target = observed_equity_value
    for _ in range(100):
        mid = (low + high) / 2
        implied = implied_equity(mid)
        if implied < target:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def matched_return_beta(company_returns: Iterable[float], benchmark_returns: Iterable[float]) -> float:
    """OLS slope using matched adjusted-close or matched total-return observations only."""
    company, benchmark = list(company_returns), list(benchmark_returns)
    if len(company) != len(benchmark) or len(company) < 3:
        raise ValuationInputError("beta needs at least three matched company and benchmark return observations")
    if not all(isfinite(value) for value in company + benchmark):
        raise ValuationInputError("beta returns must be finite")
    benchmark_mean = mean(benchmark)
    variance = sum((value - benchmark_mean) ** 2 for value in benchmark)
    if variance == 0:
        raise ValuationInputError("benchmark returns have zero variance")
    covariance = sum((c - mean(company)) * (b - benchmark_mean) for c, b in zip(company, benchmark))
    return covariance / variance


def scenario_assumptions(revenue_history: Iterable[float], operating_margin_history: Iterable[float],
                         fcff_history: Iterable[float], guidance_growth: float | None = None) -> tuple[Scenario, Scenario, Scenario]:
    """Translate observed history into bounded explicit assumptions.

    Guidance can affect year-one context outside this compact model only after a
    dated source has been recorded by the caller.  The terminal rate remains
    capped at 2.5%, below a mature nominal-economy assumption.
    """
    revenue, margins, cashflows = list(revenue_history), list(operating_margin_history), list(fcff_history)
    if len(revenue) < 3 or len(margins) < 3 or len(cashflows) < 3 or min(revenue) <= 0:
        raise ValuationInputError("three positive annual revenue, margin, and FCFF observations are required")
    annual_growth = [(later / earlier) - 1 for earlier, later in zip(revenue, revenue[1:])]
    historical = mean(annual_growth)
    volatility = pstdev(annual_growth)
    # Do not extend one unusual year forever.  These bounds are methodology,
    # not estimates of a company’s future growth.
    base = max(-0.03, min(0.08, historical))
    if guidance_growth is not None:
        base = max(-0.03, min(0.08, (base + guidance_growth) / 2))
    spread = max(0.02, min(0.06, volatility + 0.01))
    margin_trend = margins[-1] - mean(margins)
    cash_risk = 0.01 if min(cashflows) <= 0 else 0.0
    return (
        Scenario("bear", max(-0.08, base - spread - cash_risk), 0.015, min(-0.05, margin_trend - 0.02)),
        Scenario("base", base, 0.020, max(-0.03, min(0.03, margin_trend / 2))),
        Scenario("bull", min(0.12, base + spread), 0.025, max(0.0, min(0.05, margin_trend + 0.02))),
    )
