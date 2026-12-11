#!/usr/bin/env python3
"""A filing-grounded research desk for FIN 67110.

The program accepts a ticker, retrieves SEC filings and XBRL facts, calculates
ratios in Python, and passes only that saved evidence to four separate model
roles.  It never stores an API key or a company-specific answer in the code.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import random
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import requests
from google import genai
import public_market_inputs
import company_valuation_service


ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))
import market_data  # noqa: E402
import peer_selection  # noqa: E402
RUNS = ROOT / "runs"
WRDS_MARKET_SCRIPT = ROOT / "wrds_market.py"
SEC_DATA = "https://data.sec.gov"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
SEC_EFTS = "https://efts.sec.gov/LATEST/search-index"
GEMINI_TIMEOUT_MS = 45_000
# Gemini 3.5 Flash is visible to this project, but it is deliberately not
# enabled by default.  Models.list does not disclose whether a project is on a
# free or paid quota.  Enable it only after the team confirms that question in
# AI Studio; no code path here enables billing.
GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-flash-lite-latest")
OPTIONAL_GEMINI_FALLBACK = "gemini-3.5-flash"
GEMINI_RETRY_DELAYS = (0.0, 2.0, 6.0)


class ModelServiceError(RuntimeError):
    """A sanitized, structured failure for a model role."""

    def __init__(self, role: str, attempts: list[dict[str, str]], cause: Exception):
        self.role = role
        self.attempts = attempts
        self.cause_type = type(cause).__name__
        self.cause_text = str(cause)
        super().__init__(f"AI service was unavailable while {role} was running.")


class MarketDataServiceError(RuntimeError):
    """An authorized market-data source could not provide a safe point-in-time value."""


def wrds_python() -> Path | None:
    """Find the local, isolated Python environment that contains the WRDS client.

    The desk venv remains independent because current ``wrds`` releases require
    an older pandas range than the application uses.  The separate environment
    and its local credentials are outside this repository.
    """
    configured = os.environ.get("FIN67110_WRDS_PYTHON")
    choices = [Path(configured).expanduser()] if configured else []
    choices.append(Path.home() / ".fin67110-wrds-venv" / "bin" / "python")
    return next((item for item in choices if item.is_file() and os.access(item, os.X_OK)), None)


def automatic_wrds_market_data(ticker: str, release_timestamp: datetime, *, beta_only: bool = False,
                               relative_peers: list[str] | None = None) -> dict[str, Any]:
    """Ask the isolated CRSP helper for derived data only, never raw rows."""
    executable = wrds_python()
    if executable is None:
        raise MarketDataServiceError("WRDS is not installed for this desk. Configure FIN67110_WRDS_PYTHON or the local WRDS environment.")
    command = [str(executable), str(WRDS_MARKET_SCRIPT), ticker.upper(), "--release-timestamp", release_timestamp.isoformat()]
    if beta_only:
        command.append("--beta-only")
    # Always request the target's own point-in-time historical multiples.
    # Reviewed peers add a cross-check when available, but their absence must
    # not erase operating-company valuation coverage.
    command.append("--include-relative-multiples")
    if relative_peers:
        command.extend(["--relative-peers", ",".join(relative_peers)])
    try:
        result = subprocess.run(command, cwd=ROOT, check=False, capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MarketDataServiceError("WRDS market retrieval did not complete. Try again or supply an authorized market-data source.") from error
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    try:
        payload = json.loads(lines[-1]) if lines else {}
    except json.JSONDecodeError as error:
        raise MarketDataServiceError("WRDS returned an unreadable market-data response.") from error
    if result.returncode or payload.get("error"):
        raise MarketDataServiceError(str(payload.get("error") or "WRDS market retrieval failed."))
    close, liquidity, beta = payload.get("close"), payload.get("liquidity"), payload.get("beta")
    required = (beta,) if beta_only else (close, liquidity, beta)
    if not all(isinstance(item, dict) for item in required):
        raise MarketDataServiceError("WRDS returned incomplete derived market data.")
    return payload


def configured_gemini_models() -> tuple[str, ...]:
    """Return only models that the team has explicitly authorized for this desk."""
    models = list(GEMINI_MODELS)
    if os.environ.get("GEMINI_ENABLE_35_FLASH_FALLBACK") == "1":
        models.append(OPTIONAL_GEMINI_FALLBACK)
    return tuple(dict.fromkeys(models))


def transient_model_error(error: Exception) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in ("503", "unavailable", "overload", "high demand", "429", "timeout", "timed out", "deadline exceeded"))


def load_env() -> None:
    """Load simple local KEY=VALUE lines without printing secret values."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        raise SystemExit("Missing .env. Create it from the README instructions.")
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"").strip("'"))


def sec_session() -> requests.Session:
    agent = os.environ.get("SEC_USER_AGENT", "")
    if not agent:
        raise SystemExit("SEC_USER_AGENT is required in .env.")
    session = requests.Session()
    session.headers.update({"User-Agent": agent, "Accept-Encoding": "gzip, deflate"})
    return session


def gemini_client() -> genai.Client:
    """Create a bounded client so a provider issue cannot hold the desk UI forever."""
    # A resumed workflow can start at an agent node in a new process. Load the
    # ignored local configuration only when a real client is required. Tests
    # that replace this factory do not need credentials.
    if not os.environ.get("API_KEY"):
        load_env()
    return genai.Client(api_key=os.environ["API_KEY"], http_options={"timeout": GEMINI_TIMEOUT_MS})


def get_json(session: requests.Session, url: str) -> dict[str, Any]:
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.json()


def get_text(session: requests.Session, url: str) -> str:
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return response.text


def plain_text(markup: str) -> str:
    markup = re.sub(r"<script.*?</script>|<style.*?</style>", " ", markup, flags=re.I | re.S)
    markup = re.sub(r"</(?:p|div|li|tr|h[1-6])\s*>", "\n\n", markup, flags=re.I)
    markup = re.sub(r"<br\s*/?>", "\n", markup, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", markup)
    text = re.sub(r"[^\S\n]+", " ", html.unescape(text))
    return re.sub(r"\n\s*\n(?:\s*\n)+", "\n\n", text).strip()


def first_substantive_paragraph(text: str) -> str:
    """Return the first readable release paragraph, avoiding short exhibit labels."""
    paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()]
    return next((paragraph for paragraph in paragraphs if len(paragraph) >= 120), paragraphs[0] if paragraphs else "")


def _has_annual_baseline(session: requests.Session, cik: str) -> bool:
    """Confirm that an SEC issuer record can support a desk baseline.

    The current ticker file is useful but not a complete historical identity
    source.  A listed symbol may move to a successor issuer while a prior SEC
    registrant still owns the filing history needed for a point-in-time run.
    """
    try:
        submissions = get_json(session, f"{SEC_DATA}/submissions/CIK{cik}.json")
        forms = {str(item.get("form", "")) for item in recent_filings(submissions)}
        if forms.intersection({"10-K", "10", "10-12B", "10-12B/A"}):
            return True
        return any(str(item.get("form", "")) in {"10-K", "10", "10-12B", "10-12B/A"}
                   for item in archived_filings(session, submissions))
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return False


def historical_ticker_candidates(session: requests.Session, ticker: str) -> list[tuple[str, str]]:
    """Return exact historical ticker matches from the SEC full-text index.

    The SEC index display name records the issuer and ticker as filed.  Match
    the parenthesized symbol exactly, then require a usable SEC annual-filing
    history before accepting the candidate.  This avoids a company-specific
    override while handling legitimate ticker succession.
    """
    try:
        response = session.get(SEC_EFTS, params={"q": ticker.upper(), "forms": "10-K", "dateRange": "all"}, timeout=30)
        response.raise_for_status()
        hits = response.json().get("hits", {}).get("hits", [])
    except (requests.RequestException, ValueError, AttributeError):
        return []
    output: list[tuple[str, str]] = []
    seen: set[str] = set()
    exact = re.compile(rf"\({re.escape(ticker.upper())}\)", re.I)
    for hit in hits:
        source = hit.get("_source", {}) if isinstance(hit, dict) else {}
        names = source.get("display_names", []) if isinstance(source, dict) else []
        ciks = source.get("ciks", []) if isinstance(source, dict) else []
        matched_name = next((str(name) for name in names if exact.search(str(name))), None)
        if not matched_name:
            continue
        for raw_cik in ciks:
            cik = str(raw_cik).zfill(10)
            if cik in seen or not _has_annual_baseline(session, cik):
                continue
            seen.add(cik)
            # SEC's own display name is retained for the identity audit trail.
            output.append((cik, matched_name))
    return output


def resolve_ticker(session: requests.Session, ticker: str) -> tuple[str, str]:
    records = get_json(session, "https://www.sec.gov/files/company_tickers.json")
    for record in records.values():
        if record["ticker"].upper() == ticker.upper():
            cik = str(record["cik_str"]).zfill(10)
            if _has_annual_baseline(session, cik):
                return cik, record["title"]
            historical = historical_ticker_candidates(session, ticker)
            if len(historical) == 1:
                return historical[0]
            if not historical:
                raise SystemExit(f"SEC found ticker {ticker.upper()}, but its current issuer record has no usable annual filing history.")
            raise SystemExit(f"SEC found more than one historical issuer for {ticker.upper()}; choose an issuer explicitly rather than risking a wrong-company run.")
    raise SystemExit(f"SEC did not find ticker {ticker.upper()}.")


def recent_filings(submissions: dict[str, Any]) -> list[dict[str, str]]:
    recent = submissions["filings"]["recent"]
    return [dict(zip(recent.keys(), values)) for values in zip(*recent.values())]


def archived_filings(session: requests.Session, submissions: dict[str, Any]) -> list[dict[str, str]]:
    """Read SEC's listed historical submission shards only when needed.

    The SEC's `recent` list can age a large issuer's last 10-K out of the
    current page.  These are the SEC-provided continuation files, not a broad
    archive crawl, and preserve the same filing-date cutoff downstream.
    """
    output: list[dict[str, str]] = []
    for item in submissions.get("filings", {}).get("files", []):
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or not re.fullmatch(r"CIK\d{10}-.+\.json", name):
            continue
        try:
            shard = get_json(session, f"{SEC_DATA}/submissions/{name}")
            output.extend(recent_filings({"filings": {"recent": shard}}))
        except (requests.RequestException, KeyError, TypeError, ValueError):
            continue
    return output


def accession_url(cik: str, filing: dict[str, str]) -> str:
    accession = filing["accessionNumber"].replace("-", "")
    return f"{SEC_ARCHIVES}/{int(cik)}/{accession}/{filing['primaryDocument']}"


def first_filing(filings: list[dict[str, str]], form: str) -> dict[str, str]:
    for filing in filings:
        if filing["form"] == form:
            return filing
    raise SystemExit(f"No {form} filing was found.")


def baseline_filing(filings: list[dict[str, str]], as_of: str | None = None) -> dict[str, str]:
    """Use the first Form 10 when a newly public spinoff has no 10-K yet."""
    if as_of:
        filings = [filing for filing in filings if filing.get("filingDate", "") <= as_of]
    try:
        return first_filing(filings, "10-K")
    except SystemExit:
        for form in ("10-12B/A", "10-12B", "10"):
            try:
                return first_filing(filings, form)
            except SystemExit:
                continue
    raise SystemExit("No 10-K or Form 10 baseline filing was found.")


def filing_directory(cik: str, filing: dict[str, str]) -> str:
    accession = filing["accessionNumber"].replace("-", "")
    return f"{SEC_ARCHIVES}/{int(cik)}/{accession}"


def exhibit_99_1_filename(primary_markup: str, files: list[dict[str, str]]) -> str | None:
    """Find the Exhibit 99.1 link from the filing's exhibit table.

    EDGAR issuers use arbitrary exhibit filenames.  The exhibit number is
    sometimes the link text, and sometimes it is a preceding cell or DIV, so
    do not infer the exhibit from a filename or from a parent 8-K reference.
    """
    link = re.search(r'<a\b[^>]*\bhref=["\']([^"\']+)["\'][^>]*>\s*(?:<[^>]+>\s*)*(?:Exhibit\s*)?99[._ -]?1\b', primary_markup, re.I)
    if link:
        candidate = link.group(1).split("?")[0]
        if re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:htm|html)", candidate):
            return candidate
    file_names = {item.get("name", "") for item in files}
    # In Inline XBRL the number commonly sits immediately before a separate
    # anchor element, for example `99.1* <a href="issuer-q4.htm">...`.
    # Look only at the local display text before each link.  This avoids taking
    # a general Item 2.02 sentence that merely mentions Exhibit 99.1.
    for match in re.finditer(r'<a\b[^>]*\bhref=["\']([^"\']+)["\']', primary_markup, re.I):
        candidate = match.group(1).split("?")[0]
        if candidate not in file_names or not re.fullmatch(r"[A-Za-z0-9_.-]+\.(?:htm|html)", candidate):
            continue
        nearby = plain_text(primary_markup[max(0, match.start() - 800):match.start()]).replace("\n", " ").strip()
        if re.search(r"(?:exhibit\s*)?99\.1\s*\*?\s*$", nearby, re.I):
            return candidate
    names = [item.get("name", "") for item in files]
    return next((name for name in names if re.search(r"(?:ex|exhibit)[_-]?99[._-]?1.*\.htm$", name, re.I)), None)


def is_exhibit_99_1_document(text: str) -> bool:
    """Require an Exhibit 99.1 identifier near the start of its own document."""
    opening = " ".join(text.split()[:220]).lstrip()
    # A parent 8-K commonly says that an exhibit is attached.  Its document
    # body begins with FORM 8-K, whereas the exhibit document begins with its
    # own EX-99.1 / EXHIBIT 99.1 identifier.
    return bool(re.match(r"(?:EXHIBIT\s*99\.1|EX-99\.1)\b", opening, re.I))


def earnings_release(session: requests.Session, cik: str, filings: list[dict[str, str]]) -> tuple[dict[str, str], str, str]:
    """Find the latest Item 2.02 8-K and save its Exhibit 99.1 text."""
    for filing in filings:
        if filing["form"] != "8-K":
            continue
        # SEC submissions identify reported items directly.  Some modern inline
        # XBRL 8-K primary documents do not retain a plain-text "Item 2.02
        # Results of Operations" heading, so a text-only search can skip the
        # current release and select a much older filing.  Retain the text
        # search only when EDGAR has no items metadata for that filing.
        reported_items = {item.strip() for item in str(filing.get("items", "")).split(",") if item.strip()}
        is_item_202 = "2.02" in reported_items
        if reported_items and not is_item_202:
            continue
        primary_markup = get_text(session, accession_url(cik, filing))
        text = plain_text(primary_markup)
        if is_item_202 or re.search(r"Item\s*2\.02.{0,90}Results of Operations", text, flags=re.I):
            index = get_json(session, f"{filing_directory(cik, filing)}/index.json")
            files = index.get("directory", {}).get("item", [])
            exhibit = exhibit_99_1_filename(primary_markup, files)
            if exhibit:
                url = f"{filing_directory(cik, filing)}/{exhibit}"
                exhibit_text = plain_text(get_text(session, url))
                if is_exhibit_99_1_document(exhibit_text):
                    return filing, exhibit_text, url
            # Some issuers file a later Item 2.02 8-K without an earnings
            # exhibit, or label a different attachment 99.1.  Do not accept a
            # parent 8-K or a mislabeled document. Continue to the next dated
            # Item 2.02 filing so a valid earlier Exhibit 99.1 can be used.
            continue
    raise SystemExit("No Item 2.02 earnings-release 8-K with a verified Exhibit 99.1 was found in the SEC filing history.")


def earnings_release_time(filing: dict[str, str], release_text: str) -> tuple[datetime, str, bool]:
    """Use an exhibit time only when it is explicitly labelled; otherwise disclose the SEC fallback."""
    match = re.search(
        r"(?:released|published|issued)(?:\s+at|\s+on|\s*:)?\s*"
        r"([A-Z][a-z]+\s+\d{1,2},\s+\d{4})[^\n]{0,40}?(\d{1,2}:\d{2}\s*[AP]M)\s*(ET|EST|EDT|UTC)?",
        release_text, re.I,
    )
    if match:
        zone = (match.group(3) or "ET").upper()
        tz = timezone.utc if zone == "UTC" else ZoneInfo("America/New_York")
        parsed = datetime.strptime(f"{match.group(1)} {match.group(2)}", "%B %d, %Y %I:%M %p").replace(tzinfo=tz)
        return parsed, "explicit timestamp in earnings-release exhibit", False
    accepted = filing.get("acceptanceDateTime", "")
    try:
        parsed = datetime.strptime(accepted, "%Y%m%d%H%M%S").replace(tzinfo=ZoneInfo("America/New_York"))
    except ValueError:
        try:
            parsed = datetime.fromisoformat(accepted.replace("Z", "+00:00"))
        except ValueError as error:
            raise SystemExit("The earnings release has no usable explicit timestamp or SEC acceptance timestamp.") from error
    return parsed, "SEC filing acceptance timestamp; fallback because the exhibit has no explicit release time", True


ANNUAL_TAGS: dict[str, tuple[str, ...]] = {
    "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"),
    "gross_profit": ("GrossProfit",),
    "operating_income": ("OperatingIncomeLoss",),
    # These two facts support a disclosed effective-tax-rate calculation for
    # after-tax operating income.  They are not substitutes for net income.
    "income_tax_expense": ("IncomeTaxExpenseBenefit",),
    "income_before_income_taxes": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxes",
    ),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "assets": ("Assets",),
    "liabilities": ("Liabilities",),
    "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    "cash_from_operations": ("NetCashProvidedByUsedInOperatingActivities",),
    # SEC filers use several standard XBRL concepts for capital expenditures.
    # These are all cash outflows for productive/property assets, not business
    # acquisitions. Selection still requires the same fiscal period and filing.
    "capital_expenditures": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquirePropertyAndEquipment",
        "PaymentsToAcquireProductiveAssets",
    ),
    "depreciation_and_amortization": ("DepreciationDepletionAndAmortization", "DepreciationDepletionAndAmortizationPropertyPlantAndEquipment"),
    "interest_expense": ("InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense"),
    "diluted_eps": ("EarningsPerShareDiluted",),
    "diluted_weighted_average_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",),
    "current_assets": ("AssetsCurrent",),
    "current_liabilities": ("LiabilitiesCurrent",),
    # Keep current and non-current debt separate for a traceable debt/equity ratio.
    "current_debt": ("LongTermDebtCurrent", "LongTermDebtAndFinanceLeaseObligationsCurrent", "ShortTermBorrowings"),
    "long_term_debt": ("LongTermDebtNoncurrent", "LongTermDebtAndFinanceLeaseObligationsNoncurrent"),
}

# These inputs are collected for a later, company-specific valuation layer.
# They deliberately do not change the course worksheet's annual_numbers schema
# or its calculations.  Flows are selected only from one fiscal-year filing;
# balance-sheet facts are selected at that filing's fiscal year end.
VALUATION_FLOW_TAGS: dict[str, tuple[str, ...]] = {
    "revenue": ANNUAL_TAGS["revenue"],
    "gross_profit": ANNUAL_TAGS["gross_profit"],
    "operating_income": ANNUAL_TAGS["operating_income"],
    "net_income": ANNUAL_TAGS["net_income"],
    "cash_from_operations": ANNUAL_TAGS["cash_from_operations"],
    "depreciation_and_amortization": ANNUAL_TAGS["depreciation_and_amortization"],
    "interest_expense": ANNUAL_TAGS["interest_expense"],
    "capital_expenditures": ANNUAL_TAGS["capital_expenditures"],
}

BALANCE_SHEET_TAGS: dict[str, tuple[str, ...]] = {
    "cash_and_cash_equivalents": ("CashAndCashEquivalentsAtCarryingValue",),
    "short_term_investments": ("ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"),
    "accounts_receivable_current": ("AccountsReceivableNetCurrent", "AccountsNotesAndLoansReceivableNetCurrent"),
    "inventory": ("InventoryNet", "InventoryFinishedGoodsNetOfReserves"),
    "other_current_assets": ("OtherCurrentAssets",),
    "accounts_payable_current": ("AccountsPayableCurrent", "AccountsPayableTradeCurrent", "AccountsPayableAndAccruedLiabilitiesCurrent"),
    "accrued_liabilities_current": ("AccruedLiabilitiesCurrent",),
    "current_debt": ("ShortTermBorrowings", "OtherShortTermBorrowings", "LongTermDebtCurrent", "LongTermDebtAndFinanceLeaseObligationsCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"),
    "long_term_debt": ("LongTermDebtNoncurrent", "LongTermDebtAndFinanceLeaseObligationsNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "ConvertibleDebtNoncurrent"),
    "noncontrolling_interests": ("NoncontrollingInterestInConsolidatedEntity", "MinorityInterest"),
}

EFFECTIVE_TAX_RATE_TAGS = ("EffectiveIncomeTaxRateContinuingOperations",)
CURRENT_SHARES_TAGS = ("EntityCommonStockSharesOutstanding", "EntityCommonSharesOutstanding")


def fact_units(facts: dict[str, Any], tag: str) -> list[dict[str, Any]]:
    item = facts.get("facts", {}).get("us-gaap", {}).get(tag, {})
    units = item.get("units", {})
    return [fact for series in units.values() for fact in series]


def namespace_fact_units(facts: dict[str, Any], namespace: str, tag: str) -> list[dict[str, Any]]:
    """Return facts from a named SEC taxonomy without silently crossing namespaces."""
    item = facts.get("facts", {}).get(namespace, {}).get(tag, {})
    units = item.get("units", {})
    return [fact for series in units.values() for fact in series]


def record_from_fact(label: str, fact: dict[str, Any], *, source_type: str = "reported") -> dict[str, Any]:
    """Keep every saved valuation input traceable to one SEC XBRL fact."""
    return {
        "label": label,
        "value": fact["val"],
        "unit": fact.get("unit", ""),
        "tag": fact["tag"],
        "period_end": fact.get("end"),
        "filed": fact.get("filed"),
        "accession": fact.get("accn"),
        "form": fact.get("form"),
        "source_type": source_type,
    }


def pick_annual_fact(facts: dict[str, Any], tags: tuple[str, ...], as_of: str | None = None,
                     period_end: str | None = None) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for tag in tags:
        for fact in fact_units(facts, tag):
            if (fact.get("form") in {"10-K", "10-12B", "10-12B/A", "10"} and fact.get("fp") == "FY"
                    and (not as_of or fact.get("filed", "") <= as_of)
                    and (not period_end or fact.get("end") == period_end)):
                candidates.append({**fact, "tag": tag})
    if not candidates:
        # A new spinoff can have a Form 10 and its first 10-Q before its first 10-K.
        # Use the latest, longest reported 10-Q period; do not call it an annual fact.
        for tag in tags:
            for fact in fact_units(facts, tag):
                if (fact.get("form") == "10-Q" and (not as_of or fact.get("filed", "") <= as_of)
                        and (not period_end or fact.get("end") == period_end)):
                    candidates.append({**fact, "tag": tag})
        if not candidates: return None
        def reported_period(item: dict[str, Any]) -> int:
            try: return (datetime.fromisoformat(item["end"]) - datetime.fromisoformat(item["start"])).days
            except (KeyError, ValueError): return 0
        return sorted(candidates, key=lambda item: (item.get("end", ""), reported_period(item), item.get("filed", "")), reverse=True)[0]
    return sorted(candidates, key=lambda item: (item.get("end", ""), item.get("filed", "")), reverse=True)[0]


def number_record(facts: dict[str, Any], label: str, tags: tuple[str, ...], as_of: str | None = None,
                  period_end: str | None = None) -> dict[str, Any] | None:
    fact = pick_annual_fact(facts, tags, as_of=as_of, period_end=period_end)
    if not fact:
        return None
    return record_from_fact(label, fact)


def pick_instant_fact(facts: dict[str, Any], tags: tuple[str, ...], *, as_of: str | None = None,
                      period_end: str | None = None, namespace: str = "us-gaap") -> dict[str, Any] | None:
    """Pick an instant fact reported in the selected annual filing period.

    Unlike an income-statement or cash-flow fact, a balance-sheet fact has no
    start date.  It must still be from an annual SEC filing available by the
    release cutoff and, when supplied, from the same fiscal year end.
    """
    candidates: list[dict[str, Any]] = []
    for tag in tags:
        for fact in namespace_fact_units(facts, namespace, tag):
            if (fact.get("form") in {"10-K", "10-12B", "10-12B/A", "10"}
                    and fact.get("fp") == "FY"
                    and not fact.get("start")
                    and (not as_of or fact.get("filed", "") <= as_of)
                    and (not period_end or fact.get("end") == period_end)):
                candidates.append({**fact, "tag": tag})
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: (item.get("end", ""), item.get("filed", "")), reverse=True)[0]


def instant_record(facts: dict[str, Any], label: str, tags: tuple[str, ...], *, as_of: str | None = None,
                   period_end: str | None = None, namespace: str = "us-gaap") -> dict[str, Any] | None:
    fact = pick_instant_fact(facts, tags, as_of=as_of, period_end=period_end, namespace=namespace)
    return record_from_fact(label, fact) if fact else None


def annual_numbers(facts: dict[str, Any], as_of: str | None = None) -> dict[str, dict[str, Any]]:
    """Return one aligned annual period, available no later than the release date."""
    anchor = pick_annual_fact(facts, ANNUAL_TAGS["revenue"], as_of=as_of)
    if not anchor:
        return {}
    results = {}
    for label, tags in ANNUAL_TAGS.items():
        record = number_record(facts, label, tags, as_of=as_of, period_end=anchor.get("end"))
        if record:
            results[label] = record
    return results


def prior_annual_record(facts: dict[str, Any], label: str, tags: tuple[str, ...], as_of: str | None = None,
                        current_period_end: str | None = None) -> dict[str, Any] | None:
    """Return the annual fact immediately before the selected current annual fact."""
    current = pick_annual_fact(facts, tags, as_of=as_of, period_end=current_period_end)
    if not current:
        return None
    candidates = []
    for tag in tags:
        for fact in fact_units(facts, tag):
            if (fact.get("form") in {"10-K", "10-12B", "10-12B/A", "10"} and fact.get("fp") == "FY"
                    and fact.get("end", "") < current.get("end", "") and (not as_of or fact.get("filed", "") <= as_of)):
                candidates.append({**fact, "tag": tag})
    if not candidates:
        return None
    fact = sorted(candidates, key=lambda item: (item.get("end", ""), item.get("filed", "")), reverse=True)[0]
    return {"label": label, "value": fact["val"], "unit": fact.get("unit", ""), "tag": fact["tag"],
            "period_end": fact.get("end"), "filed": fact.get("filed"), "accession": fact.get("accn"), "form": fact.get("form")}


def add_prior_year_equity(facts: dict[str, Any], numbers: dict[str, dict[str, Any]], as_of: str | None = None) -> None:
    record = prior_annual_record(facts, "prior-year equity", ANNUAL_TAGS["equity"], as_of=as_of,
                                 current_period_end=numbers.get("equity", {}).get("period_end"))
    if record:
        numbers["prior_year_equity"] = record


def divide(numerator: float, denominator: float) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def calculated_ratios(numbers: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    value = {key: float(item["value"]) for key, item in numbers.items()}
    def aligned(*keys: str) -> bool:
        items = [numbers.get(key) for key in keys]
        return all(items) and len({item.get("period_end") for item in items if item}) == 1
    formulas: dict[str, tuple[str, float | None]] = {}
    if aligned("operating_income", "revenue"):
        formulas["operating_margin"] = ("operating_income / revenue", divide(value["operating_income"], value["revenue"]))
    if aligned("net_income", "revenue"):
        formulas["net_margin"] = ("net_income / revenue", divide(value["net_income"], value["revenue"]))
    if aligned("net_income", "assets"):
        formulas["return_on_assets"] = ("net_income / assets", divide(value["net_income"], value["assets"]))
    if aligned("net_income", "equity", "prior_year_equity"):
        formulas["return_on_average_equity"] = ("net_income / average(equity, prior_year_equity)", divide(value["net_income"], (value["equity"] + value["prior_year_equity"]) / 2))
    if aligned("current_debt", "long_term_debt", "equity"):
        formulas["debt_to_equity"] = ("(current_debt + long_term_debt) / equity", divide(value["current_debt"] + value["long_term_debt"], value["equity"]))
    if aligned("current_assets", "current_liabilities"):
        formulas["current_ratio"] = ("current_assets / current_liabilities", divide(value["current_assets"], value["current_liabilities"]))
    if aligned("cash_from_operations", "capital_expenditures"):
        formulas["free_cash_flow"] = ("cash_from_operations - capital_expenditures", value["cash_from_operations"] - value["capital_expenditures"])
        # This is informative only when both cash-flow facts are aligned.  It
        # is deliberately not called a return or a conversion measure when
        # net income is negative.
        formulas["capital_expenditures_as_percent_of_operating_cash_flow"] = (
            "capital_expenditures / cash_from_operations",
            divide(value["capital_expenditures"], value["cash_from_operations"]),
        )
    return {name: {"formula": formula, "value": ratio} for name, (formula, ratio) in formulas.items() if ratio is not None}


def business_and_mda_excerpt(ten_k_text: str, limit: int = 40_000) -> str:
    """Start at narrative 10-K sections, not inline-XBRL header metadata."""
    business = re.search(r"\bITEM\s+1\.?\s+BUSINESS\b", ten_k_text, re.I)
    mda = re.search(r"\bITEM\s+7\.?\s+MANAGEMENT.{0,140}DISCUSSION", ten_k_text, re.I)
    starts = [match.start() for match in (business, mda) if match]
    return ten_k_text[min(starts) if starts else 0:(min(starts) if starts else 0) + limit]


def release_diluted_eps(release_text: str) -> float | None:
    """Extract a plainly labelled diluted per-share amount when the release states one."""
    matches = re.findall(r"\$([0-9]+(?:\.[0-9]{1,2})?)\s+per diluted share", release_text, re.I)
    return max(map(float, matches)) if matches else None


def annual_duration(fact: dict[str, Any]) -> bool:
    """Reject Q4 and stub contexts that SEC companyfacts can label ``FY``.

    Some companyfacts records use ``fp=FY`` for a fourth-quarter context.  A
    valuation growth series must contain annual flows, not a mix of annual and
    quarterly values.  This check is deliberately duration-based so it works
    across issuers with non-calendar fiscal years.
    """
    try:
        start = date.fromisoformat(str(fact.get("start") or ""))
        end = date.fromisoformat(str(fact.get("end") or ""))
    except (TypeError, ValueError):
        return False
    return 300 <= (end - start).days <= 400


def annual_revenue_history(facts: dict[str, Any], as_of: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for tag in ANNUAL_TAGS["revenue"]:
        for fact in fact_units(facts, tag):
            if (fact.get("form") in {"10-K", "10-12B", "10-12B/A", "10"} and fact.get("fp") == "FY"
                    and annual_duration(fact) and (not as_of or fact.get("filed", "") <= as_of)):
                rows.append({**fact, "tag": tag})
    unique = {(row.get("end"), row.get("val")): row for row in rows}
    return sorted(unique.values(), key=lambda row: row.get("end", ""), reverse=True)[:2]


def annual_metric_history(facts: dict[str, Any], label: str, tags: tuple[str, ...], *, as_of: str | None = None,
                          limit: int = 3) -> list[dict[str, Any]]:
    """Return up to three reported annual observations without mixing fiscal years."""
    rows: list[dict[str, Any]] = []
    for tag in tags:
        for fact in fact_units(facts, tag):
            if (fact.get("form") in {"10-K", "10-12B", "10-12B/A", "10"}
                    and fact.get("fp") == "FY" and annual_duration(fact)
                    and (not as_of or fact.get("filed", "") <= as_of)):
                rows.append({**fact, "tag": tag})
    # Amendments and duplicate contexts can repeat an annual observation. Keep
    # the latest filing for each fiscal-year value, then retain the latest years.
    unique = {(row.get("end"), row.get("val")): row for row in rows}
    ordered = sorted(unique.values(), key=lambda row: (row.get("end", ""), row.get("filed", "")), reverse=True)
    return [record_from_fact(label, row) for row in ordered[:limit]]


def valuation_tax_inputs(numbers: dict[str, dict[str, Any]], facts: dict[str, Any], *, as_of: str | None = None,
                         period_end: str | None = None) -> dict[str, Any]:
    """Describe usable tax evidence without inventing a rate for a loss company.

    Some issuers, including TOL, report a consolidated effective tax rate but
    omit the consolidated pre-tax total from SEC companyfacts.  The reported
    rate is still a sourceable financial input for a later NOPAT calculation.
    It is never used here to alter the course worksheet.
    """
    operating = numbers.get("operating_income")
    tax = numbers.get("income_tax_expense")
    pre_tax = numbers.get("income_before_income_taxes")
    result: dict[str, Any] = {
        "operating_income": operating,
        "income_tax_expense": tax,
        "income_before_income_taxes": pre_tax,
        "tax_treatment": "not_available",
        "effective_tax_rate": None,
        "effective_tax_rate_source": None,
    }
    if not operating:
        return result
    if float(operating["value"]) <= 0:
        result["tax_treatment"] = "loss_making_no_normalized_tax_rate"
        result["limitation"] = "Operating income is non-positive. A reported effective tax rate is not treated as a normal NOPAT tax rate."
        return result
    aligned = all((tax, pre_tax)) and len({item.get("period_end") for item in (operating, tax, pre_tax)}) == 1 and len({item.get("accession") for item in (operating, tax, pre_tax)}) == 1
    if aligned and float(pre_tax["value"]) > 0 and 0 <= float(tax["value"]) <= float(pre_tax["value"]):
        rate = float(tax["value"]) / float(pre_tax["value"])
        result.update({
            "tax_treatment": "profitable_calculated_effective_tax_rate",
            "effective_tax_rate": rate,
            "effective_tax_rate_source": "income_tax_expense / income_before_income_taxes",
        })
        return result
    reported_rate = number_record(facts, "effective_tax_rate", EFFECTIVE_TAX_RATE_TAGS, as_of=as_of,
                                  period_end=period_end)
    if reported_rate and 0 <= float(reported_rate["value"]) <= 1:
        result.update({
            "tax_treatment": "profitable_reported_effective_tax_rate",
            "effective_tax_rate": float(reported_rate["value"]),
            "effective_tax_rate_source": "reported EffectiveIncomeTaxRateContinuingOperations",
            "reported_effective_tax_rate": reported_rate,
            "limitation": "A consolidated pre-tax income fact was not available in SEC companyfacts; the reported annual effective tax rate is retained instead.",
        })
        return result
    result["tax_treatment"] = "profitable_tax_rate_not_available"
    result["limitation"] = "No aligned calculated or reported annual effective tax rate is available."
    return result


def valuation_inputs(facts: dict[str, Any], numbers: dict[str, dict[str, Any]], *, as_of: str | None,
                     release: dict[str, Any]) -> dict[str, Any]:
    """Collect traceable, non-model valuation inputs for a later phase.

    This function is evidence collection only. It does not calculate a value,
    select a discount rate, or change the existing course worksheet.
    """
    period_end = numbers.get("revenue", {}).get("period_end")
    annual_history = {
        label: annual_metric_history(facts, label, tags, as_of=as_of)
        for label, tags in VALUATION_FLOW_TAGS.items()
    }
    balance_sheet = {
        label: instant_record(facts, label, tags, as_of=as_of, period_end=period_end)
        for label, tags in BALANCE_SHEET_TAGS.items()
    }
    prior_balance_sheet = {
        label: prior_annual_record(facts, f"prior_{label}", tags, as_of=as_of, current_period_end=period_end)
        for label, tags in BALANCE_SHEET_TAGS.items()
    }
    # A current outstanding-share fact is an instant DEI fact. It is distinct
    # from the weighted-average diluted EPS denominator retained in annual_numbers.
    current_shares = instant_record(facts, "current_common_shares_outstanding", CURRENT_SHARES_TAGS,
                                    as_of=as_of, namespace="dei")
    working_capital = {
        "definition": "Reported components only; no operating-working-capital proxy is calculated in Phase 1.",
        "current_operating_assets": {key: balance_sheet[key] for key in (
            "accounts_receivable_current", "inventory", "other_current_assets") if balance_sheet.get(key)},
        "current_operating_liabilities": {key: balance_sheet[key] for key in (
            "accounts_payable_current", "accrued_liabilities_current") if balance_sheet.get(key)},
        "cash_excluded_from_operating_working_capital": balance_sheet.get("cash_and_cash_equivalents"),
        "current_debt_excluded_from_operating_working_capital": balance_sheet.get("current_debt"),
    }
    current_interest = next(iter(annual_history.get("interest_expense", ())), None)
    current_debt = balance_sheet.get("current_debt")
    current_long_term_debt = balance_sheet.get("long_term_debt")
    prior_debt = prior_balance_sheet.get("current_debt")
    prior_long_term_debt = prior_balance_sheet.get("long_term_debt")
    cost_of_debt: dict[str, Any] = {"value": None, "method": "not_available"}
    if all((current_interest, current_debt, current_long_term_debt, prior_debt, prior_long_term_debt)):
        average_debt = (float(current_debt["value"]) + float(current_long_term_debt["value"]) + float(prior_debt["value"]) + float(prior_long_term_debt["value"])) / 2
        if average_debt > 0 and float(current_interest["value"]) >= 0:
            cost_of_debt = {
                "value": float(current_interest["value"]) / average_debt,
                "as_of": current_interest.get("period_end"),
                "method": "annual interest expense / average reported beginning and ending debt; accounting proxy, not a quoted borrowing rate",
                "interest_expense": current_interest,
                "current_debt": current_debt,
                "current_long_term_debt": current_long_term_debt,
                "prior_debt": prior_debt,
                "prior_long_term_debt": prior_long_term_debt,
            }
    return {
        "version": 1,
        "information_cutoff": {
            "release_filing_date": as_of,
            "release_acceptance_timestamp": release.get("acceptanceDateTime"),
            "precision_limit": "SEC companyfacts provides filing dates. Same-day filing-time ordering requires accession-level review before a future valuation uses it.",
        },
        "fiscal_period_end": period_end,
        "annual_history": annual_history,
        "balance_sheet": balance_sheet,
        "prior_balance_sheet": prior_balance_sheet,
        "working_capital": working_capital,
        "current_common_shares_outstanding": current_shares,
        "tax": valuation_tax_inputs(numbers, facts, as_of=as_of, period_end=period_end),
        "pre_tax_cost_of_debt": cost_of_debt,
    }


def apply_filing_valuation_normalizations(inputs: dict[str, Any], facts: dict[str, Any], ten_k_text: str,
                                          *, as_of: str | None) -> None:
    """Add only explicit, filing-supported valuation normalizations.

    A contingent acquisition payment is neither operating working capital nor a
    recurring cash-flow item.  The adjustment is accepted only when the annual
    filing both identifies a paid contingent-consideration liability and gives
    its amount.  Other issuers remain unadjusted rather than receiving a
    ticker-specific proxy.
    """
    period_end = inputs.get("fiscal_period_end")
    current = instant_record(facts, "accounts_payable_current", ("AccountsPayableAndAccruedLiabilitiesCurrent",),
                             as_of=as_of, period_end=period_end)
    prior = prior_annual_record(facts, "prior_accounts_payable_current", ("AccountsPayableAndAccruedLiabilitiesCurrent",),
                                as_of=as_of, current_period_end=period_end)
    if current:
        inputs["balance_sheet"]["accounts_payable_current"] = current
    if prior:
        inputs["prior_balance_sheet"]["accounts_payable_current"] = prior
    paid = re.search(r"contingent consideration.{0,220}?total liability to\s*\$?\s*([0-9,]+)\s*million.{0,160}?paid", ten_k_text, re.I | re.S)
    if paid and prior:
        amount = float(paid.group(1).replace(",", "")) * 1_000_000
        if 0 < amount < float(prior["value"]):
            inputs["working_capital_normalization"] = {
                "period": "prior operating working capital",
                "liability_reduction": {
                    "value": amount, "period_end": prior["period_end"], "form": "10-K", "accession": prior["accession"],
                    "tag": "filing narrative contingent-consideration liability", "source": "annual filing narrative: paid contingent consideration is acquisition-related, not operating working capital",
                },
            }
    # Noncontrolling interests are a real equity-bridge claim when reported.
    # A zero is allowed only after both the selected-period standard XBRL tags
    # and the annual-filing narrative are reviewed.  If the text mentions NCI,
    # retain the blocker rather than guessing its amount.
    nci_tags = BALANCE_SHEET_TAGS["noncontrolling_interests"]
    reported_nci = pick_instant_fact(facts, nci_tags, as_of=as_of, period_end=period_end)
    narrative_mentions_nci = bool(re.search(r"\b(?:noncontrolling|minority)\s+interests?\b", ten_k_text, re.I))
    if reported_nci is None and not narrative_mentions_nci:
        inputs["balance_sheet"]["noncontrolling_interests"] = {
            "value": 0.0, "period_end": period_end, "form": "10-K",
            "accession": inputs["annual_history"]["revenue"][0].get("accession"),
            "tag": "bridge review",
            "source": "selected annual XBRL facts and filing narrative: no separately reported noncontrolling-interest claim; zero is a disclosed bridge conclusion",
        }
    # This is not a missing-tag default.  The collector names the review and
    # lets the valuation service use zero only after a scan finds no preferred
    # stock or redeemable noncontrolling-interest fact in the selected filing.
    blocking_claim_tags = ("TemporaryEquityCarryingAmount", "RedeemableNoncontrollingInterestEquityCarryingAmount", "PreferredStocksIncludingAdditionalPaidInCapital")
    if not any(pick_instant_fact(facts, (tag,), as_of=as_of, period_end=period_end) for tag in blocking_claim_tags):
        inputs["other_material_claims"] = {
            "value": 0.0, "period_end": period_end, "form": "10-K", "accession": inputs["annual_history"]["revenue"][0].get("accession"),
            "tag": "bridge review", "source": "selected annual XBRL facts: no separately reported preferred, redeemable-NCI, or other senior equity claim; zero is a disclosed bridge conclusion",
        }


def model_call(client: genai.Client, role: str, task: str, context: dict[str, Any], expected_output: str, role_instructions: str = "") -> str:
    payload = {"task": task, "context": context, "expected_output": expected_output}
    instruction = (
        f"You are the {role}. Use only the supplied JSON. Do not invent facts, numbers, "
        "filing lines, sources, or calculations. If evidence is absent, write 'not provided'. "
        "Return Markdown only.\n\n" + role_instructions + "\n\n" + json.dumps(payload, default=str)
    )
    last_error: Exception | None = None
    attempts: list[dict[str, str]] = []
    response = None
    models = configured_gemini_models()
    for attempt, delay in enumerate(GEMINI_RETRY_DELAYS, start=1):
        if delay:
            # A small jitter prevents identical live desks from retrying at the
            # same instant.  The total planned wait remains bounded.
            time.sleep(delay + random.uniform(0, 0.35))
        for model in models:
            try:
                print(f"{role}: Gemini attempt {attempt}/{len(GEMINI_RETRY_DELAYS)} with {model}", flush=True)
                response = client.models.generate_content(model=model, contents=instruction)
                break
            except Exception as error:
                last_error = error
                attempts.append({"model": model, "error_type": type(error).__name__, "transient": str(transient_model_error(error)).lower()})
                if not transient_model_error(error):
                    raise ModelServiceError(role, attempts, error) from error
        if response is not None:
            break
    if response is None:
        assert last_error is not None
        raise ModelServiceError(role, attempts, last_error) from last_error
    result = (response.text or "").strip()
    if not result:
        raise RuntimeError(f"{role} returned no text. Save the run and retry this role.")
    return result


def fallback_report(ticker: str, numbers: dict[str, dict[str, Any]], ratios: dict[str, dict[str, Any]], price: float, price_date: str, sources: dict[str, Any], peer_summary: dict[str, Any]) -> str:
    """Course-approved outage fallback: facts only, with no invented narrative."""
    def money(label: str) -> str:
        item = numbers.get(label)
        return f"${item['value'] / 1_000_000_000:.2f} billion" if item else "not provided"

    def pct(label: str) -> str:
        item = ratios.get(label)
        return f"{item['value'] * 100:.2f}% ({item['formula']})" if item else "not provided"

    peer_margins = []
    for peer, item in peer_summary.items():
        margin = item.get("ratios", {}).get("operating_margin", {}).get("value")
        peer_margins.append(f"{peer}: {margin * 100:.2f}%" if margin is not None else f"{peer}: not provided")
    eps = numbers.get("diluted_eps", {}).get("value")
    pe = price / eps if eps else None
    return f"""## Overview

This is a **fallback** report because the model provider was unavailable during the run. The desk read the latest 10-K, the latest Item 2.02 earnings release, and SEC company facts. The report makes no claim beyond that evidence.

## Market Positioning and Growth Outlook

The business-model and competitive-position narrative requires a later human review of the 10-K business and MD&A sections. The current evidence file preserves those source texts. The latest Item 2.02 release is: {sources['earnings_release']['url']}.

## Valuation Insights

For the fiscal year ending {numbers.get('revenue', {}).get('period_end', 'not provided')}, revenue was {money('revenue')}, operating income was {money('operating_income')}, and net income was {money('net_income')}. Operating margin was {pct('operating_margin')}; net margin was {pct('net_margin')}; and free cash flow, calculated as cash from operations minus capital expenditures, was {money('cash_from_operations')} minus {money('capital_expenditures')}. The supplied close was ${price:.2f} on {price_date}. Using diluted EPS of {eps if eps is not None else 'not provided'} from the same annual filing, the simple price/EPS calculation is {f'{pe:.2f}' if pe is not None else 'not provided'}.

Peer operating margins use each peer's latest annual SEC facts and the same formula: {'; '.join(peer_margins)}.

## Future Developments and Strategic Recommendations

The next review should compare the quarterly earnings-release figures and outlook with the annual facts before making a forward-looking claim. This fallback does not treat management statements as verified forecasts.

## Investment Recommendation

**Hold, provisional.** The filing evidence supports a source-backed financial snapshot, but this fallback does not contain a completed qualitative review or an audited valuation range. The deciding number for the next review is the operating margin: {pct('operating_margin')}.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the FIN 67110 filing-grounded research desk.")
    parser.add_argument("ticker", help="A U.S.-listed ticker")
    parser.add_argument("--peers", help="Comma-separated peer tickers; optional override")
    parser.add_argument("--price", type=float, help="Last close before the earnings release")
    parser.add_argument("--price-date", help="Date of that close, YYYY-MM-DD")
    parser.add_argument("--price-source", help="Declared source for the official close, for example LSEG Workspace export")
    parser.add_argument("--market-file", type=Path, help="Official LSEG CSV/XLSX with one ticker or RIC series, Close, and Daily Value Traded.")
    parser.add_argument("--company-name", help="Optional company-name override supplied for a live presentation")
    parser.add_argument("--earnings-release-url", help="Optional SEC Exhibit 99.1 URL supplied for a live presentation")
    parser.add_argument("--sec-acceptance-time", help="Optional EDGAR Accepted timestamp supplied for a live presentation")
    output_mode = parser.add_mutually_exclusive_group()
    output_mode.add_argument("--fallback", action="store_true", help="Write the course-approved outage fallback report without model calls")
    output_mode.add_argument("--evidence-only", action="store_true", help="Save filing evidence only; do not create a report.")
    args = parser.parse_args()

    load_env()
    if not os.environ.get("API_KEY"):
        raise SystemExit("API_KEY is required in .env.")
    session = sec_session()
    ticker = args.ticker.upper()
    peers = [item.strip().upper() for item in (args.peers or "").split(",") if item.strip()]
    manual_price = (args.price, args.price_date, args.price_source)
    if args.market_file and any(item is not None for item in manual_price):
        raise SystemExit("Use either --market-file or --price, --price-date, and --price-source; not both.")
    if not args.market_file and any(manual_price) and (args.price is None or not args.price_date or not args.price_source):
        raise SystemExit("Provide --price, --price-date, and --price-source together.")

    run_dir = RUNS / f"{ticker.lower()}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_dir.mkdir(parents=True)
    print("Step 1/7: resolve ticker")
    cik, name = resolve_ticker(session, ticker)
    if args.company_name:
        name = args.company_name.strip()
    print("Step 2/7: retrieve filing list")
    submissions = get_json(session, f"{SEC_DATA}/submissions/CIK{cik}.json")
    filings = recent_filings(submissions)
    # Select historical annual facts and filings as they were available when the
    # earnings release was filed. Later 10-Ks must not leak into release-date work.
    print("Step 3/7: find latest earnings release")
    release, release_text, release_url = earnings_release(session, cik, filings)
    if args.earnings_release_url:
        supplied = args.earnings_release_url
        expected = f"/Archives/edgar/data/{int(cik)}/"
        if not supplied.startswith("https://www.sec.gov/") or expected not in supplied:
            raise SystemExit("Supplied earnings-release URL must be an SEC Archives URL for the selected ticker.")
        release_url, release_text = supplied, plain_text(get_text(session, supplied))
        if not is_exhibit_99_1_document(release_text):
            raise SystemExit("Supplied earnings-release URL must identify an Exhibit 99.1 document for the selected ticker.")
    historical_as_of = release.get("filingDate")
    try:
        latest_10k = baseline_filing(filings, as_of=historical_as_of)
        latest_10q = first_filing([filing for filing in filings if filing.get("filingDate", "") <= historical_as_of], "10-Q")
    except SystemExit:
        filings = filings + archived_filings(session, submissions)
        latest_10k = baseline_filing(filings, as_of=historical_as_of)
        latest_10q = first_filing([filing for filing in filings if filing.get("filingDate", "") <= historical_as_of], "10-Q")
    print(f"Step 4/7: download baseline {latest_10k['form']}")
    ten_k_text = plain_text(get_text(session, accession_url(cik, latest_10k)))
    ten_q_text = plain_text(get_text(session, accession_url(cik, latest_10q)))
    print("Step 5/7: retrieve XBRL facts")
    facts = get_json(session, f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json")
    numbers = annual_numbers(facts, as_of=historical_as_of)
    add_prior_year_equity(facts, numbers, as_of=historical_as_of)
    financial_inputs = valuation_inputs(facts, numbers, as_of=historical_as_of, release=release)
    apply_filing_valuation_normalizations(financial_inputs, facts, ten_k_text, as_of=historical_as_of)
    if args.sec_acceptance_time:
        release["acceptanceDateTime"] = args.sec_acceptance_time
    release_time, release_time_source, release_time_fallback = earnings_release_time(release, release_text)
    if args.sec_acceptance_time:
        release_time_source = "user-supplied EDGAR Accepted timestamp; presentation override"
        release_time_fallback = True
    if not peers:
        peers, peer_rationale = peer_selection.select(ticker, submissions.get("sic"))
    else:
        peer_rationale = {"method": "user-supplied override", "target_sic": str(submissions.get("sic", "not available")), "candidates": peers}
    automatic_market: dict[str, Any] | None = None
    wrds_beta: dict[str, Any] | None = None
    if args.market_file:
        try:
            selected = market_data.last_close_before(args.market_file, ticker, release_time)
        except ValueError as error:
            raise SystemExit(f"Market-data file refused: {error}") from error
        if not selected:
            raise SystemExit("Market-data file has no official close before the earnings-release timestamp. Do not substitute a price.")
        args.price_date, args.price = selected[0].isoformat(), selected[1]
        args.price_source = f"LSEG Workspace export: {args.market_file.name}; selected from the last regular-session close before the earnings-release timestamp"
        try:
            wrds_beta = automatic_wrds_market_data(ticker, release_time, beta_only=True)
        except MarketDataServiceError as error:
            # An LSEG price remains valid without beta.  Preserve the precise
            # limit for the separate company valuation layer instead of
            # changing the source-selected close.
            wrds_beta = {"error": str(error)}
    elif args.price is None:
        print("Step 5/7: retrieve point-in-time WRDS CRSP market data")
        try:
            automatic_market = automatic_wrds_market_data(ticker, release_time, relative_peers=peers)
        except MarketDataServiceError as error:
            raise SystemExit(f"Authorized market data unavailable: {error}") from error
        args.price = float(automatic_market["close"]["value"])
        args.price_date = str(automatic_market["close"]["date"])
        args.price_source = str(automatic_market["close"]["source"])
    else:
        try:
            wrds_beta = automatic_wrds_market_data(ticker, release_time, beta_only=True)
        except MarketDataServiceError as error:
            wrds_beta = {"error": str(error)}
    print("Step 6/7: calculate ratios in code")
    ratios = calculated_ratios(numbers)
    diluted_eps = float(numbers.get("diluted_eps", {}).get("value", 0))
    if diluted_eps > 0 and args.price is not None:
        ratios["price_to_annual_diluted_eps"] = {
            "formula": "supplied_price / annual_diluted_eps",
            "value": round(args.price / diluted_eps, 6),
            "price_date": args.price_date,
            "eps_period_end": numbers["diluted_eps"].get("period_end"),
        }
    revenue_history = annual_revenue_history(facts, as_of=historical_as_of)
    if len(revenue_history) >= 2 and float(revenue_history[1].get("val", 0)):
        ratios["annual_revenue_growth"] = {
            "formula": "(current_annual_revenue - prior_annual_revenue) / prior_annual_revenue",
            "value": round(float(revenue_history[0]["val"]) / float(revenue_history[1]["val"]) - 1, 6),
            "current_period_end": revenue_history[0].get("end"),
            "prior_period_end": revenue_history[1].get("end"),
        }
    print("Step 7/7: retrieve peer facts")
    peer_summary: dict[str, Any] = {}
    for peer in peers:
        try:
            peer_cik, _ = resolve_ticker(session, peer)
            peer_facts = get_json(session, f"{SEC_DATA}/api/xbrl/companyfacts/CIK{peer_cik}.json")
            peer_numbers = annual_numbers(peer_facts, as_of=historical_as_of)
            peer_summary[peer] = {"numbers": peer_numbers, "ratios": calculated_ratios(peer_numbers)}
        except Exception as error:  # retain a visible limitation rather than substitute another company
            peer_summary[peer] = {"error": str(error)}

    sources = {
        "latest_10k": {"form": latest_10k["form"], "accession": latest_10k["accessionNumber"], "filed": latest_10k.get("filingDate"), "url": accession_url(cik, latest_10k)},
        "latest_10q": {"accession": latest_10q["accessionNumber"], "filed": latest_10q.get("filingDate"), "url": accession_url(cik, latest_10q)},
        "earnings_release": {"accession": release["accessionNumber"], "filed": release.get("filingDate"), "acceptance_timestamp": release.get("acceptanceDateTime"), "url": release_url},
        "company_facts": f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json",
    }
    evidence = {
        "ticker": ticker,
        "company": name,
        "sources": sources,
        "annual_numbers": numbers,
        "financial_inputs": financial_inputs,
        "ratios_calculated_in_code": ratios,
        "revenue_history": revenue_history,
        "price": {"value": args.price, "date": args.price_date, "source": args.price_source,
                  "definition": "last official regular-session close before the earnings-release timestamp"},
        "release_date": release.get("filingDate"),
        "historical_facts_as_of": historical_as_of,
        "earnings_release_timestamp": {"value": release_time.isoformat(), "source": release_time_source,
                                        "fallback": release_time_fallback},
        "earnings_release_diluted_eps": release_diluted_eps(release_text),
        "earnings_release_first_paragraph": first_substantive_paragraph(release_text),
        "peers": peer_summary,
        "peer_selection": {**peer_rationale, **peer_selection.cache_note()},
        "business_and_mda_excerpt": business_and_mda_excerpt(ten_k_text),
        "latest_10q_excerpt": ten_q_text[:12000],
        "earnings_release_excerpt": release_text[:24000],
    }
    if automatic_market:
        # Retain only derived observations and methodology.  Raw licensed CRSP
        # rows remain in WRDS and are never written to the run or repository.
        evidence["market_data"] = {
            **automatic_market["liquidity"],
            "source": "WRDS Compustat authorized retrieval (CRSP retained separately for historical-beta comparison)",
            "beta": automatic_market["beta"],
            "coverage": automatic_market["coverage"],
            "permno": automatic_market["permno"],
        }
        if isinstance(automatic_market.get("relative_multiples"), dict):
            evidence["relative_valuation"] = automatic_market["relative_multiples"]
    elif wrds_beta:
        evidence["market_beta"] = wrds_beta
    beta_summary = automatic_market.get("beta") if automatic_market else (wrds_beta.get("beta") if wrds_beta else None)
    if isinstance(beta_summary, dict):
        try:
            evidence["valuation_market_inputs"] = {
                "beta": beta_summary,
                **public_market_inputs.market_assumptions(release_time.date().isoformat()),
            }
        except public_market_inputs.PublicMarketInputError as error:
            evidence["valuation_market_inputs"] = {"beta": beta_summary, "error": str(error)}
    evidence["company_valuation"] = company_valuation_service.build(evidence)
    filings_dir = run_dir / "filings"
    filings_dir.mkdir(exist_ok=True)
    (filings_dir / "latest_10k.txt").write_text(ten_k_text, encoding="utf-8")
    (filings_dir / "latest_10q.txt").write_text(ten_q_text, encoding="utf-8")
    (filings_dir / "earnings_release.txt").write_text(release_text, encoding="utf-8")
    (run_dir / "evidence.json").write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")

    # The agent-team workflow uses this path to collect the same saved SEC evidence
    # before it starts its research roles.  Do not create an outage fallback here:
    # a fallback report is a user-facing terminal result, not an intermediate stage.
    if args.evidence_only:
        print(f"Saved evidence: {run_dir / 'evidence.json'}")
        return

    # Keep each role's prompt small. Full filing evidence remains in evidence.json for audit.
    research_context = {
        "ticker": ticker,
        "company": name,
        "sources": sources,
        "business_and_mda_excerpt": business_and_mda_excerpt(ten_k_text, 12_000),
        "earnings_release_excerpt": release_text[:9000],
    }
    financial_context = {
        "ticker": ticker,
        "sources": sources,
        "annual_numbers": numbers,
        "ratios_calculated_in_code": ratios,
        "revenue_history": revenue_history,
        "price": evidence["price"],
        "peers": peer_summary,
        "earnings_release_excerpt": release_text[:9_000],
    }
    if args.fallback:
        print("Fallback report")
        report = fallback_report(ticker, numbers, ratios, args.price, args.price_date, sources, peer_summary)
    else:
        client = gemini_client()
        print("Research Analyst")
        research = model_call(client, "Research Analyst", "Describe the business model, competitive position, catalysts, and recent developments. Quote evidence supplied in the excerpts.", research_context, "A sourced Markdown research section.")
        print("Financial Analyst")
        financial = model_call(client, "Financial Analyst", "Analyze the supplied facts and code-calculated ratios. State each definition and show only the arithmetic provided. Do not calculate in the model.", financial_context, "A sourced Markdown financial-analysis section.")
        print("Investment Advisor")
        advisor_context = {"research": research, "financial": financial, "price": evidence["price"]}
        advisor = model_call(client, "Investment Advisor", "Write a thesis and Buy, Hold, or Sell using only the two role outputs. Name the one number that most affects the view.", advisor_context, "A Markdown investment view with limitations.")
        print("Strategy Manager")
        manager_context = {"research": research, "financial": financial, "advisor": advisor, "sources": sources}
        report = model_call(client, "Strategy Manager", "Check the inputs, then compile exactly five sections: Overview; Market Positioning and Growth Outlook; Valuation Insights; Future Developments and Strategic Recommendations; Investment Recommendation. Mark absent evidence as not provided.", manager_context, "A complete five-part Markdown report.")

    filing_line = f"{ticker} — filings: {latest_10k['form']} {latest_10k['accessionNumber']}; 10-Q {latest_10q['accessionNumber']}; earnings release 8-K {release['accessionNumber']}"
    if args.fallback:
        header = f"{filing_line}\nfallback\n\n# {ticker} Research Desk Report\n\nRun time (UTC): {datetime.now(timezone.utc).isoformat()}\n\n"
    else:
        header = f"# {ticker} Research Desk Report\n\n{filing_line}\n\nRun time (UTC): {datetime.now(timezone.utc).isoformat()}\n\n"
    footer = "\n\n---\n\nThis is a learning exercise, not financial advice.\n\nAI assistance: Google Gemini. Review the listed filing and price sources before relying on this report.\n\nAny remaining errors are our own.\n"
    report_path = run_dir / "report.md"
    report_path.write_text(header + report + footer, encoding="utf-8")
    print(f"Saved evidence: {run_dir / 'evidence.json'}")
    print(f"Saved report: {report_path}")


if __name__ == "__main__":
    main()
