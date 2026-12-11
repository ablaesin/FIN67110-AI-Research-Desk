#!/usr/bin/env python3
"""Create the Lab 07 worksheet. Calculations are code only; one model call writes judgment."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import desk  # noqa: E402
from google import genai  # noqa: E402
sys.path.insert(0, str(Path(__file__).parent))
import market_data  # noqa: E402

METHOD = ROOT / "lab06" / "worksheet-method.md"
REGISTRY = ROOT / "skills" / "spinoff-seeker" / "output"
PERSONA = ROOT / "roles" / "worksheet_investor.md"


def money(value: float) -> str:
    return f"-${abs(value):,.0f}" if value < 0 else f"${value:,.0f}"


def shares_text(value: float) -> str:
    """Render a share count as shares, never as a currency amount."""
    # XBRL weighted-average shares can contain a decimal (for example,
    # 716.4 million).  Rounding it in the rendered claim makes the strict
    # worksheet hook reject an otherwise valid saved fact.
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return f"{text} shares"


def same_annual_filing(*items: dict | None) -> bool:
    """Use a tax rate only when all reported annual facts come from one filing."""
    if not all(items):
        return False
    keys = ("period_end", "form", "accession")
    return all(len({item.get(key) for item in items if item}) == 1 for key in keys)


def registry_item(ticker: str) -> dict | None:
    for path in sorted(REGISTRY.glob("registry-*.json"), reverse=True):
        for item in json.loads(path.read_text(encoding="utf-8")):
            if item.get("ticker", "").upper() == ticker.upper() and not item.get("dropped"):
                return item
    return None


def valuation(owner_cash_flow: float | None, shares: float | None) -> dict[str, float] | None:
    if owner_cash_flow is None or owner_cash_flow <= 0 or not shares:
        return None
    low = owner_cash_flow / 0.10 / shares
    # Five years at 3%, then 2% perpetuity, discounted at 9%.
    present = sum(owner_cash_flow * 1.03**year / 1.09**year for year in range(1, 6))
    terminal = owner_cash_flow * 1.03**5 * 1.02 / (0.09 - 0.02)
    mid = (present + terminal / 1.09**5) / shares
    return {"low": low, "middle": mid}


def source_line(item: dict) -> str:
    return f"{item.get('form', '10-K')} {item['accession']}; XBRL {item['tag']}, period {item['period_end']}"


def peer_lines(peers: dict) -> list[str]:
    """Render saved SEC peer facts deterministically; a model does not format these ratios."""
    lines = []
    for ticker, peer in sorted(peers.items()):
        if not isinstance(peer, dict) or peer.get("error"):
            lines.append(f"{ticker}: not known; {peer.get('error', 'peer facts were not saved') if isinstance(peer, dict) else 'peer facts were not saved'}")
            continue
        numbers, ratios = peer.get("numbers", {}), peer.get("ratios", {})
        revenue, operating = numbers.get("revenue"), numbers.get("operating_income")
        margin = ratios.get("operating_margin")
        parts = []
        if revenue: parts.append(f"revenue {money(float(revenue['value']))}; {source_line(revenue)}")
        else: parts.append("revenue not known")
        if operating: parts.append(f"operating income {money(float(operating['value']))}; {source_line(operating)}")
        else: parts.append("operating income not known")
        if margin:
            parts.append(f"operating margin {float(margin['value']) * 100:.2f}%; calculated as {margin['formula']}")
        else: parts.append("operating margin not computed")
        lines.append(f"{ticker}: " + "; ".join(parts))
    return lines or ["not known; no peer facts were saved"]


def information_statement_facts(text: str) -> dict[str, str]:
    """Extract only explicitly stated financing facts from a saved Form 10 exhibit."""
    debt = re.search(r"aggregate principal amount of \$(\d+(?:\.\d+)?) billion", text, re.I)
    cash = re.search(r"used \$(\d+(?:\.\d+)?) billion of the net proceeds.*?cash distribution to", text, re.I | re.S)
    exchange = re.search(r"distributed \$(\d+(?:\.\d+)?) billion of Exchange Notes", text, re.I)
    cash_flow = re.search(
        r"CASH FLOWS FROM OPERATING ACTIVITIES:.*?Net income\s*\$?\s*([\d,]+).*?Depreciation\s+([\d,]+).*?Amortization\s+([\d,]+).*?Capital expenditures\s*\(?([\d,]+)\)?",
        text, re.I | re.S,
    )
    shares = re.search(r"issuance of approximately\s*([\d,]+)\s*shares", text, re.I)
    return {
        "debt": f"${debt.group(1)} billion senior unsecured notes" if debt else "not known",
        "cash_to_parent": f"${cash.group(1)} billion cash distribution to the parent" if cash else "not known",
        "exchange_notes": f"${exchange.group(1)} billion exchange notes to the parent" if exchange else "not known",
        "restriction": ("intellectual-property and trademark license agreements with the parent limit product and service development and commercialization"
                        if "Restrictions under our intellectual property license and trademark license agreements" in text else "not known"),
        "historic_net_income": float(cash_flow.group(1).replace(",", "")) * 1_000_000 if cash_flow else None,
        "historic_depreciation": float(cash_flow.group(2).replace(",", "")) * 1_000_000 if cash_flow else None,
        "historic_amortization": float(cash_flow.group(3).replace(",", "")) * 1_000_000 if cash_flow else None,
        "historic_capex": float(cash_flow.group(4).replace(",", "")) * 1_000_000 if cash_flow else None,
        "historic_shares": float(shares.group(1).replace(",", "")) if shares else None,
    }


def form4_purchases(cik: str, after: date, filings_dir: Path) -> list[str]:
    """Save and read post-distribution Form 4s; keep only open-market code P trades."""
    session = desk.sec_session()
    data = desk.get_json(session, f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")["filings"]["recent"]
    purchases = []
    for index, form in enumerate(data["form"]):
        if form != "4" or date.fromisoformat(data["filingDate"][index]) < after:
            continue
        accession = data["accessionNumber"][index]
        name = data["primaryDocument"][index].split("/")[-1]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{name}"
        try:
            raw = desk.get_text(session, url)
            (filings_dir / f"form4-{accession}.xml").write_text(raw, encoding="utf-8")
            root = ET.fromstring(raw)
        except (OSError, ET.ParseError):
            continue
        owner = root.findtext(".//reportingOwnerId/rptOwnerName", default="unnamed owner")
        for item in root.findall(".//nonDerivativeTransaction"):
            if item.findtext(".//transactionCode") != "P":
                continue
            trade_date = item.findtext(".//transactionDate/value", default="not known")
            shares = item.findtext(".//transactionShares/value", default="not known")
            price = item.findtext(".//transactionPricePerShare/value", default="not known")
            purchases.append(f"{owner}: {shares} shares at ${price} on {trade_date}; Form 4 {accession}")
    return purchases


def build(run_dir: Path, no_model: bool, market_file: Path | None = None) -> Path:
    evidence = json.loads((run_dir / "evidence.json").read_text(encoding="utf-8"))
    ticker = evidence["ticker"].upper()
    numbers = evidence.get("annual_numbers", {})
    price = evidence.get("price", {})
    price_available = price.get("value") is not None and price.get("date") and price.get("source")
    reg = registry_item(ticker)
    spinoff = "not applicable" if not reg else "reported"
    run_filings = run_dir / "filings"
    run_filings.mkdir(exist_ok=True)
    if reg and reg.get("filing_url"):
        desk.load_env()
        target = run_filings / "form10_information_statement.txt"
        if not target.exists():
            target.write_text(desk.plain_text(desk.get_text(desk.sec_session(), reg["filing_url"])), encoding="utf-8")
    info_text = (run_filings / "form10_information_statement.txt").read_text(encoding="utf-8", errors="ignore") if (run_filings / "form10_information_statement.txt").exists() else ""
    info = information_statement_facts(info_text) if reg else {}
    purchases = []
    if reg and reg.get("cik") and reg.get("distribution_date"):
        try:
            purchases = form4_purchases(reg["cik"], datetime.strptime(reg["distribution_date"], "%B %d, %Y").date(), run_filings)
        except SystemExit:
            purchases = []

    def claim(key: str, label: str) -> str:
        item = numbers.get(key)
        if not item:
            return f"{label}: not known"
        label_type = "historic" if item.get("form") in {"10-K", "10-12B", "10-12B/A", "10"} else "reported after spin"
        value = shares_text(float(item["value"])) if key == "diluted_weighted_average_shares" else money(float(item["value"]))
        return f"{label}: {value}; {label_type}; {source_line(item)} [claim: annual_numbers.{key}]"

    capex = numbers.get("capital_expenditures")
    depreciation_item = numbers.get("depreciation_and_amortization")
    depreciation = float(depreciation_item["value"]) if depreciation_item else None
    operating_income = numbers.get("operating_income")
    tax_expense = numbers.get("income_tax_expense")
    pre_tax_income = numbers.get("income_before_income_taxes")
    # The project method requires after-tax operating income.  Use the reported
    # annual effective tax rate only when its inputs and operating income align.
    # Net income is deliberately never used as a substitute.
    effective_tax_rate = None
    after_tax_operating_income = None
    owner_cash_flow = None
    if (same_annual_filing(operating_income, tax_expense, pre_tax_income)
            and float(pre_tax_income["value"]) > 0
            and 0 <= float(tax_expense["value"]) <= float(pre_tax_income["value"])):
        effective_tax_rate = float(tax_expense["value"]) / float(pre_tax_income["value"])
        after_tax_operating_income = float(operating_income["value"]) * (1 - effective_tax_rate)
    if after_tax_operating_income is not None and depreciation is not None and capex:
        owner_cash_flow = after_tax_operating_income + depreciation - float(capex["value"])
    shares_item = numbers.get("diluted_weighted_average_shares")
    shares = float(shares_item["value"]) if shares_item and float(shares_item["value"]) > 0 else None
    historic_owner_cash_flow = None
    annual_owner_cash_flow = owner_cash_flow
    annual_shares = shares
    values = valuation(annual_owner_cash_flow, annual_shares)
    price_line = "price: not computed; no authorized market close was available" if not price_available else (
        f"price: ${float(price['value']):.2f} on {price['date']}; {price['source']} [price]"
    )
    release_timestamp = evidence.get("earnings_release_timestamp", {})
    release_timestamp_line = (f"earnings-release timestamp: {release_timestamp.get('value')}; source: "
                              f"{release_timestamp.get('source', 'not known')}"
                              if release_timestamp else "earnings-release timestamp: not known")
    if owner_cash_flow is None:
        ocf_line = ("owner cash flow: not computed; the method requires aligned after-tax operating income, "
                    "depreciation and amortization, and capital expenditures. Net income is not substituted.")
        after_tax_line = "after-tax operating income: not computed; aligned annual operating income, income tax, and pre-tax income are required."
    else:
        after_tax_line = (
            f"after-tax operating income: {money(after_tax_operating_income)} = {money(float(operating_income['value']))} × "
            f"(1 - {money(float(tax_expense['value']))} / {money(float(pre_tax_income['value']))}); "
            f"effective tax rate {effective_tax_rate * 100:.2f}%; [computed: annual_numbers.operating_income * "
            "(1 - annual_numbers.income_tax_expense / annual_numbers.income_before_income_taxes)]"
        )
        ocf_line = (
            f"owner cash flow: {money(owner_cash_flow)} = {money(after_tax_operating_income)} + {money(depreciation)} - "
            f"{money(float(capex['value']))}; [computed: after_tax_operating_income + "
            "annual_numbers.depreciation_and_amortization - annual_numbers.capital_expenditures]"
        )
    if values is None:
        value_lines = ["low case: not computed", "middle case: not computed", "price against low case: not computed"]
    else:
        value_lines = [
            f"low case: ${values['low']:.2f} per share; 0% growth; 10% required return; 0% terminal growth [method: low_return=10%]",
            f"middle case: ${values['middle']:.2f} per share; 3% growth for five years; 9% required return; 2% terminal growth [method: middle_return=9%]",
            f"price against low case: {(float(price['value']) / values['low'] - 1) * 100:.2f}%" if price_available else "price against low case: not computed",
        ]
    if info:
        evidence["information_statement"] = info
    evidence["worksheet_calculations"] = {
        "historic_owner_cash_flow": historic_owner_cash_flow,
        "effective_tax_rate": effective_tax_rate,
        "after_tax_operating_income": after_tax_operating_income,
        "owner_cash_flow": owner_cash_flow,
        "low_case_per_share": values["low"] if values else None,
        "middle_case_per_share": values["middle"] if values else None,
        "price_against_low_case": (float(price["value"]) / values["low"] - 1) if values and price_available else None,
    }
    # A local LSEG file remains accepted.  A point-in-time WRDS summary may
    # also be present in evidence when the authorized source covered the
    # release date.  Both paths retain the method and observation count; no
    # raw vendor rows are written to the run.
    liquidity_summary = market_data.average_dollar_volume(market_file, ticker, date.fromisoformat(price["date"])) if market_file and price_available else None
    saved_market = evidence.get("market_data") if isinstance(evidence.get("market_data"), dict) else {}
    if liquidity_summary:
        liquidity_source = market_file.name
        liquidity_method = f"{market_data.dollar_volume_method(market_file)}; average through selected pre-release close"
    elif price_available and isinstance(saved_market.get("average_daily_dollar_volume"), (int, float)):
        liquidity_summary = {
            "average": float(saved_market["average_daily_dollar_volume"]),
            "start": date.fromisoformat(str(saved_market["start"])),
            "end": date.fromisoformat(str(saved_market["end"])),
            "observations": int(saved_market.get("observations", 0)),
        }
        liquidity_source = str(saved_market.get("source", "authorized saved market-data summary"))
        liquidity_method = str(saved_market.get("method", "authorized market-data method"))
    else:
        liquidity_source = ""
        liquidity_method = ""
    liquidity = (float(liquidity_summary["average"]), liquidity_source) if liquidity_summary else None
    if liquidity:
        evidence["market_data"] = {
            **saved_market,
            "average_daily_dollar_volume": liquidity[0],
            "source": liquidity_source,
            "method": liquidity_method,
            "start": liquidity_summary["start"].isoformat(), "end": liquidity_summary["end"].isoformat(),
            "observations": liquidity_summary["observations"],
        }
    (run_dir / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    facts = {
        "ticker": ticker, "spinoff": spinoff, "parent": reg.get("parent") if reg else "not applicable",
        "ratio": reg.get("distribution_ratio") if reg else "not applicable", "price": price,
        "owner_cash_flow": owner_cash_flow, "values": values, "liquidity": liquidity[0] if liquidity else None,
    }
    if no_model:
        judgment = "Offline test: no model call. Filing facts do not support a judgment."
    else:
        desk.load_env()
        judgment = desk.model_call(
            genai.Client(api_key=__import__("os").environ["API_KEY"]),
            "Worksheet Investor", "Write the worksheet judgment from these facts only.", facts,
            "A short judgment that ends with what in the next filing would change the view.",
            PERSONA.read_text(encoding="utf-8"),
        )
    conviction = "Low / no action" if not values or not price_available else "Medium"
    release_view = "view: not computed; an annual owner-cash-flow value is not available."
    if values and price_available:
        direction = "more than price" if values["middle"] > float(price["value"]) else "less than price"
        valuation_source = source_line(operating_income) if operating_income else "saved aligned annual filing facts"
        release_view = (f"view: {direction}; middle case ${values['middle']:.2f} against price ${float(price['value']):.2f}; "
                        f"annual owner-cash-flow inputs from {valuation_source}")
    lines = [
        f"# {ticker} worksheet", "", f"Run: {run_dir.name}", f"Method: {METHOD.relative_to(ROOT)}", "",
        "## Spinoff facts", f"parent: {facts['parent']}; {spinoff}", f"distribution ratio: {facts['ratio']}; {spinoff}",
        "distribution dates: not applicable" if not reg else f"distribution dates: {reg.get('record_date', 'not known')}; {reg.get('distribution_date', 'not known')}",
        "debt raised and cash to parent: not applicable" if not reg else f"debt raised: {info['debt']}; cash to parent: {info['cash_to_parent']}; exchange notes: {info['exchange_notes']}; Form 10 information statement, Description of Material Indebtedness",
        "parent liabilities and restrictions: not applicable" if not reg else f"parent restrictions: {info['restriction']}; Form 10 information statement, Risk Factors",
        "Form 4 purchases, code P only: not applicable" if not reg else ("Form 4 purchases, code P only: " + "; ".join(purchases) if purchases else "Form 4 purchases, code P only: not known"), "",
        "## Filing facts", claim("operating_income", "operating income"), claim("income_tax_expense", "income tax expense"),
        claim("income_before_income_taxes", "income before income taxes"), claim("capital_expenditures", "capital expenditures"),
        claim("liabilities", "liabilities"), claim("cash_from_operations", "cash from operations"),
        claim("depreciation_and_amortization", "depreciation and amortization"), claim("diluted_weighted_average_shares", "diluted weighted-average shares"), "",
        "## Owner cash flow and value", after_tax_line, ocf_line,
        (f"historical owner cash flow: {money(historic_owner_cash_flow)} = {money(info['historic_net_income'])} + {money(info['historic_depreciation'] + info['historic_amortization'])} - {money(info['historic_capex'])}; historic; Form 10 information statement, Combined Statements of Cash Flows" if historic_owner_cash_flow is not None else "historical owner cash flow: not known"),
        *value_lines, price_line, release_timestamp_line, "",
        "## Peer comparison", *peer_lines(evidence.get("peers", {})), "",
        "## Liquidity",
        (f"average daily dollar volume: {money(liquidity[0])}; source: {liquidity[1]}; {liquidity_method}; {liquidity_summary['observations']} observations from {liquidity_summary['start']} through {liquidity_summary['end']} [liquidity: average daily dollar volume]\n"
         f"purchase size: {'allowed' if 10000 <= liquidity[0] * 0.10 else 'not determined'}; $10,000 project limit against 10% of average daily dollar volume"
         if liquidity else "average daily dollar volume: not known; purchase size: not determined; provide an authorized market-data source."), "",
        "## Judgment", judgment, "", "## Release view", release_view,
        f"conviction: {conviction}; worksheet-method conviction rule.", "", "## Not known",
        *( ["- after-tax operating income"] if after_tax_operating_income is None else []),
        *( ["- depreciation and amortization"] if depreciation is None else []),
        *( ["- reliable share count for valuation"] if shares is None else []),
        *( ["- average daily dollar volume"] if liquidity is None else []),
        *( ["- Form 4 open-market purchases"] if reg and not purchases else []), "",
    ]
    output = run_dir / "worksheet.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    dated = run_dir / "worksheets"
    dated.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    shutil.copy2(output, dated / f"worksheet-{stamp}.md")
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--no-model", action="store_true")
    parser.add_argument("--market-file", type=Path, help="Official LSEG CSV or XLSX with Date, Close, and Daily Value Traded; kept outside the repository.")
    args = parser.parse_args()
    print(build(args.run.resolve(), args.no_model, args.market_file))


if __name__ == "__main__":
    main()
