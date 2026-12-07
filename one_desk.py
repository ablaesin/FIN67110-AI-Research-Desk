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

import desk

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))

RUNS = ROOT / "runs"
WORKSHEET = ROOT / "skills" / "spinoff-worksheet" / "worksheet.py"
HOOK = ROOT / "skills" / "spinoff-worksheet" / "worksheet_hook.py"
REPORT_HOOK = ROOT / "skills" / "spinoff-worksheet" / "report_hook.py"
SEEKER = ROOT / "skills" / "spinoff-seeker" / "seeker.py"
VALUATION_MATERIALITY = 0.20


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


def _worksheet_values(evidence: dict) -> tuple[float, float, float] | None:
    calculations = evidence.get("worksheet_calculations", {})
    values = (evidence.get("price", {}).get("value"), calculations.get("low_case_per_share"), calculations.get("middle_case_per_share"))
    if not all(isinstance(value, (int, float)) for value in values):
        return None
    return tuple(map(float, values))


def _valuation_relationship(price: float, low: float, middle: float) -> tuple[str, bool]:
    """Apply the documented symmetric 20% materiality test to both cases."""
    low_gap = (price - low) / price if price else 0.0
    middle_gap = (price - middle) / price if price else 0.0
    if low_gap >= VALUATION_MATERIALITY and middle_gap >= VALUATION_MATERIALITY:
        return "Both valuation cases are below the market price. This is material downside evidence.", True
    if low_gap <= -VALUATION_MATERIALITY and middle_gap <= -VALUATION_MATERIALITY:
        return "Both valuation cases are above the market price. This is material upside evidence.", True
    return "The two valuation cases do not both differ from the market price by the 20% materiality threshold in the same direction.", False


def recommendation_review(run: Path, report: str, evidence: dict, worksheet: str) -> str | None:
    """Run one bounded, post-worksheet decision review when both cases exist."""
    values = _worksheet_values(evidence)
    if values is None:
        return None
    price, low, middle = values
    relationship, material = _valuation_relationship(price, low, middle)
    worksheet_cases = "\n".join(line for line in worksheet.splitlines() if line.lower().startswith(("low case:", "middle case:", "view:")))
    context = {
        "materiality_policy": "A case is material only when it differs from market price by at least 20%. Both cases must point in the same direction. The rule is symmetric for upside and downside.",
        "market_price": evidence.get("price"),
        "worksheet_calculations": evidence.get("worksheet_calculations"),
        "worksheet_cases": worksheet_cases,
        "annual_numbers": evidence.get("annual_numbers"),
        "code_calculated_ratios": evidence.get("ratios_calculated_in_code"),
        "sources": evidence.get("sources"),
        "manager_draft": report,
        "materiality_result": relationship,
    }
    task = (
        "Review the existing manager draft after the completed worksheet. Make one final investment recommendation from the supplied evidence. "
        "A completed worksheet valuation is evidence, not an evidence gap. Do not choose Insufficient Evidence merely because the valuation conflicts with the draft. "
        "Use Insufficient Evidence only when the supplied record cannot support a meaningful rating because an essential input is actually missing or invalid. "
        "Do not mechanically map valuation direction to Buy or Sell: consider the supplied financial evidence as well. "
        "If your rating differs from the valuation direction, state a specific filing-backed countervailing fact, begin that part of the rationale with 'Countervailing evidence:', and explain why it matters. "
        "Do not infer or claim future growth expectations, a market premium, or that anything is priced in. Do not invent estimates, sources, or calculations. Do not state percentage valuation gaps."
    )
    expected = (
        "Exactly three Markdown lines: **Recommendation:** Buy, Hold, Sell, or Insufficient Evidence; "
        "**Rationale:** a concise evidence-bound rationale; and **Valuation reconciliation:** a sentence that names market price, low-case valuation, and middle-case valuation."
    )
    desk.load_env()
    review = desk.model_call(
        desk.gemini_client(), "Post-worksheet Recommendation Reviewer", task, context, expected,
        "You make a final, evidence-bound judgment after the worksheet. A completed valuation gap can support a directional judgment. "
        "Do not default to Insufficient Evidence when the price and both worksheet cases are available."
    ).strip()
    rating = _stated_rating(review)
    if rating not in {"Buy", "Hold", "Sell", "Insufficient Evidence"}:
        raise RuntimeError("Post-worksheet Recommendation Reviewer did not state a valid rating.")
    if not re.search(r"(?im)^\*\*Rationale:\*\*\s*\S+", review):
        raise RuntimeError("Post-worksheet Recommendation Reviewer did not state a rationale.")
    if not re.search(r"(?im)^\*\*Valuation reconciliation:\*\*\s*\S+", review):
        raise RuntimeError("Post-worksheet Recommendation Reviewer did not reconcile the worksheet valuation.")
    if re.search(r"(?i)(future growth expectations|priced\s+in|market premium)", review):
        raise RuntimeError("Post-worksheet Recommendation Reviewer added an unsupported market-expectations claim.")
    save = {"input": context, "output": review, "materiality_threshold": VALUATION_MATERIALITY, "materiality_triggered": material}
    (run / "nodes").mkdir(exist_ok=True)
    (run / "nodes" / "recommendation_reviewer.json").write_text(json.dumps(save, indent=2, default=str), encoding="utf-8")
    return review


def reconcile_recommendation_with_worksheet(report: str, evidence: dict, review: str | None) -> str:
    """Join the bounded review to the report; never assign a rating in code."""
    bounds = _recommendation_section(report)
    if not bounds:
        return report
    start, end = bounds
    section = report[start:end]
    if "Worksheet valuation reconciliation" in section:
        return report
    heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", report)
    subheading = "#" * (len(heading.group(0)) - len(heading.group(0).lstrip("#")) + 1)
    values = _worksheet_values(evidence)
    if values is None:
        reconciliation = (
            f"{subheading} Worksheet valuation reconciliation\n"
            "A completed low- and middle-case owner-cash-flow valuation is not available. "
            "This is a valuation limitation, so the recommendation does not claim worksheet valuation support."
        )
    else:
        price, low, middle = values
        relationship, _ = _valuation_relationship(price, low, middle)
        if review is None:
            raise RuntimeError("A completed worksheet valuation requires a post-worksheet recommendation review.")
        section = _demote_model_rating(section)
        reconciliation = (
            f"{subheading} Worksheet valuation reconciliation\n"
            f"Market price: ${price:.2f}. Low-case valuation: ${low:.2f}. Middle-case valuation: ${middle:.2f}. "
            + relationship + " The 20% materiality threshold is applied symmetrically to upside and downside."
        )
    prefix = ("\n\n" + review + "\n") if review else ""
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
    worksheet = (run / "worksheet.md").read_text(encoding="utf-8")
    source_report = (run / "report.md").read_text(encoding="utf-8")
    review = recommendation_review(run, source_report, evidence, worksheet)
    verified = reconcile_recommendation_with_worksheet(verified, evidence, review)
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
