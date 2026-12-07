#!/usr/bin/env python3
"""Lab 08: fixed-order desk join. Models do not select parts or their order."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))

RUNS = ROOT / "runs"
WORKSHEET = ROOT / "skills" / "spinoff-worksheet" / "worksheet.py"
HOOK = ROOT / "skills" / "spinoff-worksheet" / "worksheet_hook.py"
REPORT_HOOK = ROOT / "skills" / "spinoff-worksheet" / "report_hook.py"
SEEKER = ROOT / "skills" / "spinoff-seeker" / "seeker.py"


def elapsed(name: str, start: float) -> None:
    print(f"{name}: {time.monotonic() - start:.2f} seconds")


def latest_saved(ticker: str) -> Path | None:
    choices = [path for path in RUNS.glob(f"{ticker.lower()}-*") if (path / "evidence.json").exists()]
    return max(choices, default=None, key=lambda path: path.stat().st_mtime)


def screen_record(ticker: str) -> dict | None:
    records = sorted((ROOT / "skills" / "spinoff-seeker" / "output").glob("registry-*.json"), reverse=True)
    for path in records:
        for record in json.loads(path.read_text(encoding="utf-8")):
            if record.get("ticker", "").upper() == ticker.upper() and not record.get("dropped"):
                return record
    return None


def screen_ticker() -> str:
    files = sorted((ROOT / "skills" / "spinoff-seeker" / "output").glob("screen-*.md"), reverse=True)
    if not files: raise RuntimeError("screen failed: no seeker screen exists")
    body = files[0].read_text(encoding="utf-8")
    watch = re.search(r"# Watch list\n(.+?)(?:\n#|\Z)", body, re.S)
    if not watch or "None" in watch.group(1):
        raise RuntimeError("screen failed: the latest seeker screen has no ranked ticker; spinoff parts are not applicable")
    match = re.search(r"\(([A-Z]{1,6})\)|\|\s*([A-Z]{1,6})\s*\|", watch.group(1))
    if not match: raise RuntimeError("screen failed: the top screen name has no ticker")
    return next(value for value in match.groups() if value)


def refresh_screen() -> None:
    """The screen path always refreshes the seeker before the code picks its top ticker."""
    start = time.monotonic()
    subprocess.run([sys.executable, str(SEEKER), date.today().isoformat()], check=True, cwd=ROOT)
    elapsed("seeker", start)


def _recommendation_section(report: str) -> tuple[int, int] | None:
    """Return the body bounds for the first Investment Recommendation section."""
    heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", report)
    if not heading:
        return None
    level = len(heading.group(0)) - len(heading.group(0).lstrip("#"))
    following = re.search(rf"(?m)^#{{1,{level}}}\s+", report[heading.end():])
    end = heading.end() + following.start() if following else len(report)
    return heading.end(), end


def _stated_rating(section: str) -> str | None:
    match = re.search(
        r"(?im)^\s*(?:[-*]\s*)?(?:(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:|"
        r"(?:\*\*)?(?:recommendation|rating)\s*:(?:\*\*)?)?\s*"
        r"(?:\*\*)?(buy|hold|sell|insufficient\s+evidence)\b(?:\.)?(?:\*\*)?",
        section,
    )
    return match.group(1).title() if match else None


def _has_explicit_valuation_explanation(section: str) -> bool:
    """Require the report itself to explain why it departs from both cases.

    A generic statement about profit or cash flow is not a reconciliation.  The
    report must identify the worksheet valuation and a filing-backed reason why
    its result should not control the directional rating.
    """
    mentions_worksheet = bool(re.search(r"(?i)(worksheet valuation|low[- ]case|middle[- ]case)", section))
    explains_limit = bool(re.search(r"(?i)(does not (?:capture|reflect)|conservative assumption|valuation limitation|assumption)", section))
    cites_saved_evidence = bool(re.search(r"(?i)(SEC|XBRL|filing|earnings release|saved evidence)", section))
    return mentions_worksheet and explains_limit and cites_saved_evidence


def _demote_model_rating(section: str) -> str:
    """Keep the drafted view for traceability without presenting two final ratings."""
    patterns = (
        r"(?im)^\s*\*\*Recommendation:\s*(Buy|Hold|Sell|Insufficient\s+Evidence)\*\*\s*$",
        r"(?im)^\s*\*\*Recommendation\*\*:\s*(Buy|Hold|Sell|Insufficient\s+Evidence)\*\*\s*$",
        r"(?im)^\s*\*\*(Buy|Hold|Sell|Insufficient\s+Evidence)\*\*(?:\.)?",
    )
    for pattern in patterns:
        revised, count = re.subn(pattern, r"**Model-drafted rating:** \1", section, count=1)
        if count:
            return revised
    return section


def reconcile_recommendation_with_worksheet(report: str, evidence: dict) -> str:
    """Add a deterministic valuation review without changing valuation inputs.

    The agent team finishes before the worksheet exists.  This final desk join is
    therefore the first point where a recommendation can see both valuation
    cases.  It never turns a valuation gap directly into Buy or Sell.  If a
    directional rating does not explain a material gap with saved evidence, the
    final report states Insufficient Evidence instead.
    """
    bounds = _recommendation_section(report)
    if not bounds:
        return report
    start, end = bounds
    section = report[start:end]
    if "Worksheet valuation reconciliation" in section:
        return report
    heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", report)
    subheading = "#" * (len(heading.group(0)) - len(heading.group(0).lstrip("#")) + 1)
    calculations = evidence.get("worksheet_calculations", {})
    price = evidence.get("price", {}).get("value")
    low = calculations.get("low_case_per_share")
    middle = calculations.get("middle_case_per_share")
    rating = _stated_rating(section)
    prefix = ""
    if not all(isinstance(value, (int, float)) for value in (price, low, middle)):
        reconciliation = (
            f"{subheading} Worksheet valuation reconciliation\n"
            "A completed low- and middle-case owner-cash-flow valuation is not available. "
            "This is a valuation limitation, so the recommendation does not claim worksheet valuation support."
        )
    else:
        price, low, middle = float(price), float(low), float(middle)
        low_gap = (price - low) / price if price else 0.0
        middle_gap = (price - middle) / price if price else 0.0
        materially_below = low_gap >= 0.20 and middle_gap >= 0.20
        materially_above = low_gap <= -0.20 and middle_gap <= -0.20
        if materially_below:
            relationship = (
                "Both valuation cases are below the market price. This is material downside evidence."
            )
            needs_explanation = rating in {"Buy", "Hold"}
        elif materially_above:
            relationship = (
                "Both valuation cases are above the market price. This is material upside evidence."
            )
            needs_explanation = rating in {"Sell", "Hold"}
        else:
            relationship = "The two valuation cases do not both differ materially from the market price in the same direction."
            needs_explanation = False
        if needs_explanation and not _has_explicit_valuation_explanation(section):
            prior = rating or "unstated"
            section = _demote_model_rating(section)
            prefix = (
                "\n\n**Recommendation:** Insufficient Evidence\n"
                "**Rationale:** The model-drafted " + prior +
                " recommendation does not give a filing-backed explanation that reconciles the completed worksheet valuation gap. "
                "This policy result is not a Buy or Sell conclusion.\n"
            )
        reconciliation = (
            f"{subheading} Worksheet valuation reconciliation\n"
            f"Market price: ${price:.2f}. Low-case valuation: ${low:.2f}. Middle-case valuation: ${middle:.2f}. "
            + relationship + " The worksheet informs the recommendation but does not by itself assign Buy, Hold, or Sell."
        )
    insertion = prefix + "\n" + reconciliation + "\n"
    return report[:start] + insertion + section + report[end:]


def final_report(run: Path) -> Path:
    evidence = json.loads((run / "evidence.json").read_text(encoding="utf-8"))
    names = []
    for key, source in evidence.get("sources", {}).items():
        if isinstance(source, dict) and source.get("accession"):
            names.append(f"{key} {source['accession']}")
    if (run / "filings" / "form10_information_statement.txt").exists(): names.append("Form 10 information statement saved with run")
    verified = (run / "verified_report.md").read_text(encoding="utf-8")
    verified = re.sub(r"(?i)\btrailing\s+(?:P/?E|price[- ]earnings)\b", "price-to-annual-diluted-EPS", verified)
    verified = re.sub(r"(?i)\btrailing\s+diluted\s+EPS\b", "annual diluted EPS", verified)
    verified = reconcile_recommendation_with_worksheet(verified, evidence)
    worksheet = (run / "worksheet.md").read_text(encoding="utf-8")
    calculations = evidence.get("worksheet_calculations", {})
    price = evidence.get("price", {}).get("value")
    middle = calculations.get("middle_case_per_share")
    recommendation_bounds = _recommendation_section(verified)
    stated_rating = _stated_rating(verified[recommendation_bounds[0]:recommendation_bounds[1]]) if recommendation_bounds else None
    if middle is None or price is None:
        reconciliation = ("Worksheet valuation reconciliation: No completed owner-cash-flow valuation is available. "
                          "The report rating, if present, is not valuation-backed; a valuation-based rating remains insufficiently supported.")
    else:
        relation = "above" if float(price) > float(middle) else "at or below"
        reconciliation = (f"Worksheet valuation reconciliation: The saved price of ${float(price):.2f} is {relation} the "
                          f"middle-case value of ${float(middle):.2f} per share. "
                          "This worksheet result must be considered with the report rating; it does not by itself establish a Buy, Hold, or Sell rating.")
    if not stated_rating:
        reconciliation += " The report does not state a rating because the available evidence is insufficient."
    out = run / "final_report.md"
    out.write_text("Filings read: " + "; ".join(names) + "\n\n" + verified + "\n\n## Worksheet valuation reconciliation\n" + reconciliation + "\n\n## Worksheet view\n" + worksheet, encoding="utf-8")
    return out


def replay(source: Path) -> Path:
    target = RUNS / f"{source.name}-replay-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    shutil.copytree(source, target)
    if not (target / "worksheet.md").exists():
        subprocess.run([sys.executable, str(WORKSHEET), str(target), "--no-model"], check=True)
    final_report(target)
    subprocess.run([sys.executable, str(HOOK), str(target / "worksheet.md")], check=True)
    subprocess.run([sys.executable, str(REPORT_HOOK), str(target / "final_report.md")], check=True)
    return target / "final_report.md"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ticker", nargs="?", help="Ticker, or screen for the top ranked seeker name")
    parser.add_argument("--peers")
    parser.add_argument("--price", type=float)
    parser.add_argument("--price-date")
    parser.add_argument("--price-source")
    parser.add_argument("--market-file", type=Path, help="Official LSEG close and Daily Value Traded CSV/XLSX for price and liquidity.")
    parser.add_argument("--company-name", help="Optional company-name override supplied for a live presentation")
    parser.add_argument("--earnings-release-url")
    parser.add_argument("--sec-acceptance-time")
    parser.add_argument("--replay", type=Path, metavar="RUN", help="Rebuild saved output without network access.")
    parser.add_argument("--offline-worksheet", action="store_true", help="Test-only: do not call the worksheet model.")
    args = parser.parse_args()
    if args.replay:
        start = time.monotonic(); print("order: replay → worksheet hook → final-report hook")
        print(replay(args.replay.resolve())); elapsed("replay", start); return
    if not args.ticker: raise SystemExit("Provide TICKER or screen.")
    if args.ticker.lower() == "screen":
        try:
            refresh_screen()
            ticker = screen_ticker()
        except subprocess.CalledProcessError as error:
            raise SystemExit(f"seeker failed: {error}")
    else:
        ticker = args.ticker.upper()
    saved = latest_saved(ticker)
    if saved:
        evidence = json.loads((saved / "evidence.json").read_text(encoding="utf-8"))
        args.peers = args.peers or ",".join(evidence.get("peers", {}).keys())
        if not args.market_file:
            args.price = args.price if args.price is not None else evidence["price"]["value"]
            args.price_date = args.price_date or evidence["price"]["date"]
            args.price_source = args.price_source or evidence["price"]["source"]
    if args.market_file and any((args.price is not None, args.price_date, args.price_source)):
        raise SystemExit("Use either --market-file or --price, --price-date, and --price-source; not both.")
    if not args.market_file and any((args.price is not None, args.price_date, args.price_source)) and not all((args.price is not None, args.price_date, args.price_source)):
        raise SystemExit("Enter the manual close, date, and source together.")
    print("order: pick → agent team → worksheet → worksheet hook → final-report hook")
    before = set(RUNS.glob(f"{ticker.lower()}-*")); start = time.monotonic()
    command = [sys.executable, str(ROOT / "agent_team.py"), ticker]
    if args.company_name: command += ["--company-name", args.company_name]
    if args.peers: command += ["--peers", args.peers]
    if args.market_file:
        command += ["--market-file", str(args.market_file)]
    else:
        if args.price is not None: command += ["--price", str(args.price), "--price-date", args.price_date, "--price-source", args.price_source]
    if args.earnings_release_url: command += ["--earnings-release-url", args.earnings_release_url]
    if args.sec_acceptance_time: command += ["--sec-acceptance-time", args.sec_acceptance_time]
    try:
        subprocess.run(command, check=True, cwd=ROOT)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"agent team failed: {error}")
    created = sorted(set(RUNS.glob(f"{ticker.lower()}-*")) - before)
    if len(created) != 1: raise RuntimeError("agent team failed: it did not create exactly one run folder")
    run = created[0]; elapsed("agent team", start)
    start = time.monotonic()
    command = [sys.executable, str(WORKSHEET), str(run)] + (["--no-model"] if args.offline_worksheet else [])
    if args.market_file: command += ["--market-file", str(args.market_file)]
    subprocess.run(command, check=True); elapsed("worksheet", start)
    start = time.monotonic(); subprocess.run([sys.executable, str(HOOK), str(run / "worksheet.md")], check=True); elapsed("worksheet hook", start)
    report = final_report(run)
    start = time.monotonic(); subprocess.run([sys.executable, str(REPORT_HOOK), str(report)], check=True); elapsed("final-report hook", start)
    print(report)


if __name__ == "__main__":
    main()
