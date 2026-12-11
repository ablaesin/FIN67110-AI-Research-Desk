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


def fetch(ticker: str, release_timestamp: str, *, beta_only: bool = False) -> dict[str, Any]:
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
            # Select the one current Compustat primary issue at the cutoff.
            # Refuse ambiguity rather than combining several listed classes.
            issues = db.raw_sql(
                f"""SELECT DISTINCT gvkey, iid FROM {COMPUSTAT_DAILY_TABLE}
                    WHERE upper(tic) = %(ticker)s AND datadate = %(cutoff)s
                      AND prccd IS NOT NULL AND cshtrd IS NOT NULL""",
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
            if selected_day != close_cutoff:
                raise WRDSMarketError(f"Compustat has no regular-session close for {ticker} on the required cutoff date {close_cutoff.isoformat()}.")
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
        result: dict[str, Any] = {
            "provider": "WRDS CRSP",
            "permno": permno,
            "beta": {"value": beta, "benchmark": "CRSP value-weighted market index including distributions (vwretd)",
                     "company_return": "CRSP monthly total return (mthret)", "observations": len(returns), "r_squared": r_squared,
                     "start": as_date(start).isoformat(), "end": as_date(end).isoformat(),
                     "stale_at_release": beta_end < last_completed_month(close_cutoff),
                     "method": "OLS slope of matched monthly total returns; covariance(company, benchmark) / variance(benchmark)"},
            "coverage": {"compustat_daily_latest": compustat_daily_latest.isoformat(), "crsp_monthly_latest": monthly_latest.isoformat(), "crsp_index_latest": index_latest.isoformat()},
        }
        if selected is not None and daily is not None and selected_day is not None:
            result["close"] = {"value": float(selected["prccd"]), "date": selected_day.isoformat(),
                               "source": "WRDS Compustat North America daily security data; regular-session close before earnings-release timestamp"}
            result["liquidity"] = {"average_daily_dollar_volume": sum(dollars) / len(dollars), "observations": len(dollars),
                                   "start": as_date(daily.iloc[-1]["datadate"]).isoformat(), "end": selected_day.isoformat(),
                                   "method": "Compustat daily close × daily share volume; mean of the final 20 sessions through the selected close"}
        return result
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Derived point-in-time CRSP market-data summary.")
    parser.add_argument("ticker")
    parser.add_argument("--release-timestamp", required=True)
    parser.add_argument("--beta-only", action="store_true", help="Return only the point-in-time beta summary when current daily CRSP coverage is unavailable.")
    args = parser.parse_args()
    try:
        print(json.dumps(fetch(args.ticker, args.release_timestamp, beta_only=args.beta_only), default=str))
    except WRDSMarketError as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
