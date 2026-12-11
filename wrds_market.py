#!/usr/bin/env python3
"""Return derived, point-in-time WRDS market inputs without saving raw rows.

This file is run with a separate Python environment that contains the WRDS
client.  It reads a local ``~/.pgpass`` entry for its *username only*; libpq
reads the password.  No password, raw prices, raw returns, or CRSP export is
written into the repository or a research run.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from statistics import mean
from typing import Any
from zoneinfo import ZoneInfo


HOST = "wrds-pgdata.wharton.upenn.edu"
PORT = "9737"
DATABASE = "wrds"
# CRSP supplies the matched monthly total-return series for beta.  Its daily
# CIZ history in this account ends in 2025, so current point-in-time closes
# and volume come from the authorized Compustat North America daily-security
# table.  The two sources are named separately in the output.
COMPUSTAT_DAILY_TABLE = "comp.secd"
MONTHLY_TABLE = "crsp.stkmthsecuritydata"
MONTHLY_INDEX_TABLE = "crsp.wrds_monthlyindexret_query"
LOOKBACK_SESSIONS = 20
LOOKBACK_MONTHS = 60
RELATIVE_LOOKBACK_YEARS = 5


class WRDSMarketError(RuntimeError):
    """A safe error that can be shown to a desk user."""


def pgpass_username(path: Path | None = None) -> str:
    """Read only the matching username from an ignored PostgreSQL password file."""
    path = path or Path.home() / ".pgpass"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise WRDSMarketError("WRDS is not configured on this computer. Create a local ~/.pgpass entry first.") from error
    for line in lines:
        parts = line.split(":", 4)
        if len(parts) == 5 and parts[:3] == [HOST, PORT, DATABASE] and parts[3]:
            return parts[3]
    raise WRDSMarketError("The local ~/.pgpass file has no WRDS entry for this desk.")


def cutoff_date(release_timestamp: str) -> date:
    """Use the last completed regular-session close before a release timestamp."""
    try:
        stamp = datetime.fromisoformat(release_timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise WRDSMarketError("The earnings-release timestamp is invalid; market data cannot be selected.") from error
    if stamp.tzinfo is None:
        raise WRDSMarketError("The earnings-release timestamp needs a time zone; market data cannot be selected.")
    eastern = stamp.astimezone(ZoneInfo("America/New_York"))
    return eastern.date() if eastern.time() >= time(16) else eastern.date() - timedelta(days=1)


def last_completed_month(day: date) -> date:
    return day.replace(day=1) - timedelta(days=1)


def as_date(value: Any) -> date:
    """Normalize WRDS date strings and pandas timestamps without exposing rows."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def ols_beta(company: list[float], benchmark: list[float]) -> tuple[float, float]:
    if len(company) != len(benchmark) or len(company) < 36:
        raise WRDSMarketError("CRSP has fewer than 36 matched monthly total-return observations for beta.")
    company_mean, benchmark_mean = mean(company), mean(benchmark)
    denominator = sum((item - benchmark_mean) ** 2 for item in benchmark)
    if denominator == 0:
        raise WRDSMarketError("CRSP benchmark returns have zero variance in the selected period.")
    numerator = sum((left - company_mean) * (right - benchmark_mean) for left, right in zip(company, benchmark))
    beta = numerator / denominator
    fitted = [company_mean + beta * (item - benchmark_mean) for item in benchmark]
    total = sum((item - company_mean) ** 2 for item in company)
    residual = sum((actual - predicted) ** 2 for actual, predicted in zip(company, fitted))
    return beta, max(0.0, 1.0 - residual / total) if total else 0.0


def _quantiles(values: list[float]) -> dict[str, float] | None:
    """Return transparent nearest-rank quartiles without retaining raw rows."""
    values = sorted(value for value in values if value > 0)
    if not values:
        return None
    def pick(fraction: float) -> float:
        return values[min(len(values) - 1, round((len(values) - 1) * fraction))]
    return {"p25": pick(.25), "median": pick(.50), "p75": pick(.75), "observations": len(values)}


def relative_multiples(db: Any, ticker: str, peers: list[str], cutoff: date) -> dict[str, Any]:
    """Return derived annual P/E and P/S distributions from authorized Compustat.

    These are cross-checks only.  Compustat annual fundamentals do not expose a
    filing-time field in this table, so the output expressly cannot control a
    release-time intrinsic valuation.  No raw licensed rows are saved.
    """
    symbols = sorted({ticker.upper(), *(item.upper() for item in peers if item and item.isalpha() and len(item) <= 8)})
    if not symbols:
        raise WRDSMarketError("No valid tickers were supplied for relative-valuation retrieval.")
    query = """
        SELECT tic, datadate, pdate, prcc_f, epspx, csho, sale, gp, dlc, dltt, che
        FROM comp.funda
        WHERE tic = ANY(%(symbols)s) AND datadate <= %(cutoff)s
          AND pdate IS NOT NULL AND pdate <= %(cutoff)s
          AND indfmt = 'INDL' AND datafmt = 'STD' AND popsrc = 'D' AND consol = 'C'
        ORDER BY tic, datadate DESC
    """
    rows = db.raw_sql(query, params={"symbols": symbols, "cutoff": cutoff})
    per_ticker: dict[str, Any] = {}
    for symbol in symbols:
        subset = rows[rows["tic"] == symbol].head(RELATIVE_LOOKBACK_YEARS)
        earnings: list[float] = []
        revenue: list[float] = []
        ev_revenue: list[float] = []
        ev_gross_profit: list[float] = []
        dates: list[date] = []
        for row in subset.itertuples(index=False):
            try:
                dates.append(as_date(row.datadate))
                if row.prcc_f is not None and row.epspx is not None and float(row.epspx) > 0:
                    multiple = float(row.prcc_f) / float(row.epspx)
                    # A broad documented screen prevents a single tiny-EPS
                    # observation from becoming a peer valuation anchor.
                    if 3 <= multiple <= 80:
                        earnings.append(multiple)
                if row.prcc_f is not None and row.csho is not None and row.sale is not None and float(row.sale) > 0:
                    multiple = float(row.prcc_f) * float(row.csho) / float(row.sale)
                    if .05 <= multiple <= 100:
                        revenue.append(multiple)
                    enterprise = float(row.prcc_f) * float(row.csho) + float(row.dlc or 0) + float(row.dltt or 0) - float(row.che or 0)
                    ev_sales = enterprise / float(row.sale)
                    if .05 <= ev_sales <= 100:
                        ev_revenue.append(ev_sales)
                    if row.gp is not None and float(row.gp) > 0:
                        ev_gp = enterprise / float(row.gp)
                        if .05 <= ev_gp <= 150:
                            ev_gross_profit.append(ev_gp)
            except (TypeError, ValueError):
                continue
        per_ticker[symbol] = {
            "earnings_multiple": _quantiles(earnings),
            "revenue_multiple": _quantiles(revenue),
            "ev_revenue_multiple": _quantiles(ev_revenue),
            "ev_gross_profit_multiple": _quantiles(ev_gross_profit),
            "period_start": min(dates).isoformat() if dates else None,
            "period_end": max(dates).isoformat() if dates else None,
        }
    return {
        "source": "WRDS Compustat annual fundamentals and fiscal-year closing prices",
        "method": "five most recent fiscal observations whose Compustat publication date (pdate) is on or before the valuation cutoff; P/E = fiscal-year closing price / basic EPS; P/S = fiscal-year closing price × shares outstanding / revenue; EV/revenue and EV/gross profit = market capitalization plus debt less cash divided by the stated metric; P/E screened to 3x–80x",
        "information_limit": "Compustat publication dates are used as a point-in-time availability screen. Historical and peer multiples remain market-based valuation inputs, not filing-based intrinsic cash-flow evidence.",
        "target": ticker.upper(), "peers": [item for item in symbols if item != ticker.upper()], "by_ticker": per_ticker,
    }


def connection() -> Any:
    try:
        import wrds
    except ImportError as error:
        raise WRDSMarketError("The isolated WRDS Python environment is not installed on this computer.") from error
    # The WRDS client prints a library-loading banner.  This CLI reserves stdout
    # for its JSON contract, so the parent desk can parse it safely.
    with contextlib.redirect_stdout(io.StringIO()):
        return wrds.Connection(wrds_username=pgpass_username(), verbose=False)


def one_permno(db: Any, ticker: str, cutoff: date) -> int:
    query = f"""
        SELECT permno, mthcaldt
        FROM {MONTHLY_TABLE}
        WHERE ticker = %(ticker)s AND mthcaldt <= %(cutoff)s
        ORDER BY mthcaldt DESC, permno
        LIMIT 10
    """
    records = db.raw_sql(query, params={"ticker": ticker, "cutoff": cutoff})
    if records.empty:
        raise WRDSMarketError(f"CRSP has no point-in-time security identity for {ticker} on or before {cutoff.isoformat()}.")
    newest = records["mthcaldt"].max()
    candidates = sorted({int(value) for value in records.loc[records["mthcaldt"] == newest, "permno"]})
    if len(candidates) != 1:
        raise WRDSMarketError(f"CRSP returned multiple current PERMNOs for {ticker}; select a security manually rather than guessing.")
    return candidates[0]


def latest_date(db: Any, table: str, column: str) -> date:
    result = db.raw_sql(f"SELECT MAX({column}) AS latest FROM {table}")
    value = result.iloc[0]["latest"]
    if value is None:
        raise WRDSMarketError(f"CRSP {table} has no dated observations.")
    return as_date(value)


def compustat_price_beta(db: Any, ticker: str, cutoff: date) -> dict[str, Any]:
    """Calculate a current, matched monthly *price-return* beta.

    Compustat's daily security table supplies current closes and the S&P 500
    index table supplies the matching price index.  We deliberately use price
    returns on both sides.  That avoids silently mixing a security total-return
    series with a price-only index when a security lacks ``trfd``.
    """
    # Need 61 month-end levels to form 60 returns.  Start one additional
    # calendar month early so a partial cutoff month cannot remove the first
    # completed observation.
    start = cutoff.replace(year=cutoff.year - 5) - timedelta(days=32)
    query = f"""
      WITH security_month AS (
        SELECT datadate, prccd, date_trunc('month', datadate)::date AS month_end,
               row_number() OVER (PARTITION BY date_trunc('month', datadate) ORDER BY datadate DESC) AS rn
        FROM {COMPUSTAT_DAILY_TABLE}
        WHERE tic = %(ticker)s AND datadate > %(start)s AND datadate <= %(cutoff)s AND prccd IS NOT NULL
      ), index_month AS (
        SELECT datadate, prccd, date_trunc('month', datadate)::date AS month_end,
               row_number() OVER (PARTITION BY date_trunc('month', datadate) ORDER BY datadate DESC) AS rn
        FROM comp.idx_daily
        WHERE gvkeyx = '000003' AND datadate > %(start)s AND datadate <= %(cutoff)s AND prccd IS NOT NULL
      )
      SELECT s.month_end, s.prccd AS company_close, i.prccd AS index_close
      FROM security_month s JOIN index_month i ON s.month_end = i.month_end
      WHERE s.rn = 1 AND i.rn = 1 ORDER BY s.month_end
    """
    rows = db.raw_sql(query, params={"ticker": ticker, "start": start, "cutoff": cutoff})
    if len(rows) < LOOKBACK_MONTHS + 1:
        raise WRDSMarketError(f"Compustat has {max(0, len(rows) - 1)} matched monthly price returns for {ticker}; 60 are required for beta.")
    rows = rows.iloc[-(LOOKBACK_MONTHS + 1):]
    company = [float(rows.iloc[n].company_close) / float(rows.iloc[n - 1].company_close) - 1 for n in range(1, len(rows))]
    benchmark = [float(rows.iloc[n].index_close) / float(rows.iloc[n - 1].index_close) - 1 for n in range(1, len(rows))]
    beta, r_squared = ols_beta(company, benchmark)
    return {"value": beta, "benchmark": "S&P 500 Composite price index (Compustat gvkeyx 000003)",
            "company_return": "Compustat matched monthly close-to-close price return", "observations": len(company),
            "r_squared": r_squared, "start": as_date(rows.iloc[0].month_end).isoformat(),
            "end": as_date(rows.iloc[-1].month_end).isoformat(), "stale_at_release": False,
            "method": "OLS slope of 60 matched monthly price returns; no dividend adjustment on either series"}


def fetch(ticker: str, release_timestamp: str, *, beta_only: bool = False, relative_peers: list[str] | None = None,
          include_relative_multiples: bool = False) -> dict[str, Any]:
    """Fetch only the selected close, 20-session liquidity, and beta summary."""
    ticker = ticker.upper().strip()
    if not ticker.isalpha() or len(ticker) > 6:
        raise WRDSMarketError("WRDS market retrieval requires a one-to-six-letter U.S. ticker.")
    close_cutoff = cutoff_date(release_timestamp)
    db = connection()
    try:
        compustat_daily_latest = latest_date(db, COMPUSTAT_DAILY_TABLE, "datadate")
        monthly_latest = latest_date(db, MONTHLY_TABLE, "mthcaldt")
        index_latest = latest_date(db, MONTHLY_INDEX_TABLE, "mthcaldt")
        if close_cutoff > compustat_daily_latest and not beta_only:
            raise WRDSMarketError(
                f"Authorized Compustat daily data ends {compustat_daily_latest.isoformat()}, before the required pre-release close on {close_cutoff.isoformat()}. "
                "No price was substituted. Supply an authorized current market-data source."
            )
        identity_cutoff = min(close_cutoff, monthly_latest)
        permno = one_permno(db, ticker, identity_cutoff)
        daily: Any | None = None
        selected: Any | None = None
        selected_day: date | None = None
        dollars: list[float] = []
        if not beta_only:
            # Select the issue with the last usable regular-session observation
            # on or before the release cutoff.  A release can occur on a market
            # holiday or after a missing Compustat session, so requiring an
            # exact calendar-date row would incorrectly reject a valid prior
            # close.  Still refuse several issues on that same latest session.
            issues = db.raw_sql(
                f"""WITH eligible AS (
                        SELECT gvkey, iid, datadate
                        FROM {COMPUSTAT_DAILY_TABLE}
                        WHERE tic = %(ticker)s AND datadate <= %(cutoff)s
                          AND prccd IS NOT NULL AND cshtrd IS NOT NULL
                    ), latest AS (SELECT MAX(datadate) AS datadate FROM eligible)
                    SELECT DISTINCT e.gvkey, e.iid, e.datadate
                    FROM eligible e JOIN latest l ON e.datadate = l.datadate""",
                params={"ticker": ticker, "cutoff": close_cutoff},
            )
            if len(issues) != 1:
                raise WRDSMarketError(f"Compustat returned {len(issues)} eligible issues for {ticker} on {close_cutoff.isoformat()}; no close was selected.")
            issue = issues.iloc[0]
            daily = db.raw_sql(
                f"""SELECT datadate, prccd, cshtrd
                    FROM {COMPUSTAT_DAILY_TABLE}
                    WHERE gvkey = %(gvkey)s AND iid = %(iid)s AND datadate <= %(cutoff)s
                      AND prccd IS NOT NULL AND cshtrd IS NOT NULL
                    ORDER BY datadate DESC LIMIT %(limit)s""",
                params={"gvkey": issue.gvkey, "iid": issue.iid, "cutoff": close_cutoff, "limit": LOOKBACK_SESSIONS},
            )
            if daily.empty or len(daily) < LOOKBACK_SESSIONS:
                raise WRDSMarketError(f"Compustat has fewer than {LOOKBACK_SESSIONS} usable daily closes and volumes for {ticker} before the release.")
            selected = daily.iloc[0]
            selected_day = as_date(selected["datadate"])
            dollars = [abs(float(row.prccd)) * float(row.cshtrd) for row in daily.itertuples(index=False)]
        beta_end = min(last_completed_month(close_cutoff), monthly_latest, index_latest)
        returns = db.raw_sql(
            f"""SELECT s.mthcaldt, s.mthret, i.vwretd
                FROM {MONTHLY_TABLE} s
                JOIN {MONTHLY_INDEX_TABLE} i ON i.mthcaldt = s.mthcaldt
                WHERE s.permno = %(permno)s AND s.mthcaldt <= %(end)s
                  AND s.mthret IS NOT NULL AND i.vwretd IS NOT NULL
                ORDER BY s.mthcaldt DESC LIMIT %(limit)s""",
            params={"permno": permno, "end": beta_end, "limit": LOOKBACK_MONTHS},
        )
        if len(returns) != LOOKBACK_MONTHS:
            raise WRDSMarketError(f"CRSP has {len(returns)} matched monthly total returns for {ticker}; {LOOKBACK_MONTHS} are required for beta.")
        returns = returns.sort_values("mthcaldt")
        beta, r_squared = ols_beta(list(map(float, returns["mthret"])), list(map(float, returns["vwretd"])))
        start, end = returns.iloc[0]["mthcaldt"], returns.iloc[-1]["mthcaldt"]
        historical_beta = {
                     "value": beta, "benchmark": "CRSP value-weighted market index including distributions (vwretd)",
                     "company_return": "CRSP monthly total return (mthret)", "observations": len(returns), "r_squared": r_squared,
                     "start": as_date(start).isoformat(), "end": as_date(end).isoformat(),
                     "stale_at_release": beta_end < last_completed_month(close_cutoff),
                     "method": "OLS slope of matched monthly total returns; covariance(company, benchmark) / variance(benchmark)"}
        current_beta = compustat_price_beta(db, ticker, last_completed_month(close_cutoff))
        result: dict[str, Any] = {
            "provider": "WRDS CRSP",
            "permno": permno,
            "beta": current_beta,
            "historical_crsp_beta": historical_beta,
            "coverage": {"compustat_daily_latest": compustat_daily_latest.isoformat(), "crsp_monthly_latest": monthly_latest.isoformat(), "crsp_index_latest": index_latest.isoformat()},
        }
        if selected is not None and daily is not None and selected_day is not None:
            result["close"] = {"value": float(selected["prccd"]), "date": selected_day.isoformat(),
                               "source": "WRDS Compustat North America daily security data; regular-session close before earnings-release timestamp"}
            result["liquidity"] = {"average_daily_dollar_volume": sum(dollars) / len(dollars), "observations": len(dollars),
                                   "start": as_date(daily.iloc[-1]["datadate"]).isoformat(), "end": selected_day.isoformat(),
                                   "method": "Compustat daily close × daily share volume; mean of the final 20 sessions through the selected close"}
        if include_relative_multiples:
            # A target's own dated multiple history is a useful fallback when
            # the reviewed peer cache has no candidates.  Empty peers do not
            # suppress a valuation or cause a residual-income model to be
            # misapplied to an operating company.
            result["relative_multiples"] = relative_multiples(db, ticker, relative_peers or [], close_cutoff)
        return result
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Derived point-in-time CRSP market-data summary.")
    parser.add_argument("ticker")
    parser.add_argument("--release-timestamp", required=True)
    parser.add_argument("--beta-only", action="store_true", help="Return only the point-in-time beta summary when current daily CRSP coverage is unavailable.")
    parser.add_argument("--relative-peers", help="Comma-separated peer tickers for derived historical multiple cross-checks.")
    parser.add_argument("--include-relative-multiples", action="store_true", help="Derive target historical multiples even if no peers are supplied.")
    args = parser.parse_args()
    try:
        peers = [item.strip().upper() for item in (args.relative_peers or "").split(",") if item.strip()]
        print(json.dumps(fetch(args.ticker, args.release_timestamp, beta_only=args.beta_only, relative_peers=peers,
                               include_relative_multiples=args.include_relative_multiples), default=str))
    except WRDSMarketError as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
