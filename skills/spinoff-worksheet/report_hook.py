#!/usr/bin/env python3
"""Refuse a final report when a numeric claim is absent from saved evidence or filings."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import worksheet_hook  # noqa: E402


NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:-?\d+(?:\.\d+)?%|(?:\$-?|-?\$|-)?\d[\d,]*(?:\.\d+)?)(?:(?=[BbMmKk](?![A-Za-z0-9]))|(?![A-Za-z0-9]|\.\d))")
VALUATION_MATERIALITY = 0.20


def numeric_forms(value: object) -> set[float]:
    try:
        raw = float(value)
    except (TypeError, ValueError):
        return set()
    return {raw, raw / 1_000, raw / 1_000_000, raw / 1_000_000_000, round(raw / 1_000_000_000, 1), raw * 100,
            raw * 1_000, raw * 1_000_000, raw * 1_000_000_000}


def parsed(token: str) -> float:
    percent = token.endswith("%")
    value = float(token.rstrip("%").replace("$", "").replace(",", ""))
    return value / 100 if percent else value


def support_values(run: Path) -> set[float]:
    evidence = json.loads((run / "evidence.json").read_text(encoding="utf-8"))
    supported: set[float] = set()

    def collect(value: object) -> None:
        if isinstance(value, dict):
            for child in value.values(): collect(child)
        elif isinstance(value, list):
            for child in value: collect(child)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            supported.update(numeric_forms(value))

    # This includes the subject's figures, code-calculated ratios, and peer figures.
    # All three are saved in evidence.json before any report is generated.
    collect(evidence)
    # Narrative facts may be valid SEC filing facts (for example, a founding
    # year) even though they are stored in a saved text excerpt rather than an
    # XBRL number. Limit this to SEC text retained with the evidence.
    for key in ("business_and_mda_excerpt", "latest_10q_excerpt", "earnings_release_excerpt"):
        excerpt = str(evidence.get(key, ""))
        for token in NUMBER.findall(excerpt):
            supported.update(numeric_forms(parsed(token)))
        # A filing can say "revenue decreased 3%" while the report expresses
        # that same directionally supported result as -3%.  Add only this
        # explicit negative form; do not treat every filing percentage as a
        # valid signed percentage.
        for token in re.findall(r"\b(?:decreased|declined|fell|down)\s+(?:by\s+)?(\d+(?:\.\d+)?%)", excerpt, re.I):
            supported.update(numeric_forms(-parsed(token)))

    def collect_calculations(value: object) -> None:
        """Add only saved, formula-labelled code calculations.

        Ratios are stored as decimal values (for example, -0.05570347) but
        reports display them as percentages (for example, -5.57%).  Treating
        every evidence number as a percentage would accept unsupported claims,
        so this conversion is limited to saved formula results.
        """
        if isinstance(value, dict):
            formula, result = value.get("formula"), value.get("value")
            if isinstance(formula, str) and isinstance(result, (int, float)) and not isinstance(result, bool):
                supported.update(numeric_forms(result))
                if "/" in formula:
                    supported.update(numeric_forms(float(result) * 100))
            for child in value.values():
                collect_calculations(child)
        elif isinstance(value, list):
            for child in value:
                collect_calculations(child)

    collect_calculations(evidence.get("ratios_calculated_in_code", {}))
    for peer in evidence.get("peers", {}).values():
        if isinstance(peer, dict):
            collect_calculations(peer.get("ratios", {}))
    annual = evidence.get("annual_numbers", {})
    if evidence.get("price", {}).get("value") is not None:
        price = evidence["price"]["value"]
        supported.update(numeric_forms(price))
        eps = annual.get("diluted_eps", {}).get("value")
        if isinstance(eps, (int, float)) and eps:
            supported.update(numeric_forms(price / eps))
    for filing in (run / "filings").glob("*.txt"):
        for token in NUMBER.findall(filing.read_text(encoding="utf-8")):
            supported.update(numeric_forms(parsed(token)))
    return supported


def identifier(line: str, token: str) -> bool:
    start = line.find(token); before = line[max(0, start - 24):start].lower()
    accession_parts = {part for accession in re.findall(r"\d{10}-\d{2}-\d{6}", line) for part in accession.split("-")}
    return bool("run time" in line.lower() or "timestamp" in line.lower() or token.lstrip("-") in accession_parts or re.fullmatch(r"20\d{2}", token)
                or re.fullmatch(r"\d{10}-\d{2}-\d{6}", token) or re.fullmatch(r"\d{18}", token)
                or any(word in before for word in ("accession", "form ", "item ", "q3", "fy", "line ", "run:", "run time")))


def close_enough(value: float, candidates: set[float]) -> bool:
    return any(abs(value - candidate) <= max(0.005, abs(candidate) * 0.0005) for candidate in candidates)


def verify_ratio_alignment(evidence: dict) -> None:
    """Refuse a saved ratio whose source facts come from different periods."""
    requirements = {
        "operating_margin": ("operating_income", "revenue"),
        "net_margin": ("net_income", "revenue"),
        "return_on_assets": ("net_income", "assets"),
        "return_on_average_equity": ("net_income", "equity", "prior_year_equity"),
        "debt_to_equity": ("current_debt", "long_term_debt", "equity"),
        "current_ratio": ("current_assets", "current_liabilities"),
        "free_cash_flow": ("cash_from_operations", "capital_expenditures"),
    }
    groups = [("subject", evidence.get("annual_numbers", {}), evidence.get("ratios_calculated_in_code", {}))]
    groups.extend((ticker, peer.get("numbers", {}), peer.get("ratios", {})) for ticker, peer in evidence.get("peers", {}).items() if isinstance(peer, dict))
    for name, numbers, ratios in groups:
        for ratio, keys in requirements.items():
            if ratio not in ratios:
                continue
            items = [numbers.get(key) for key in keys]
            periods = {item.get("period_end") for item in items if item}
            if not all(items) or len(periods) != 1:
                raise SystemExit(f"refused: {name} {ratio} uses unaligned annual periods")


def verify_recommendation(text: str) -> None:
    """Require a stated rating and a stated reason, without inventing either."""
    heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", text)
    if not heading:
        raise SystemExit("refused: final report has no Investment Recommendation section")
    level = len(heading.group(0)) - len(heading.group(0).lstrip("#"))
    section = text[heading.end():]
    following = re.search(rf"(?m)^#{{1,{level}}}\s+", section)
    if following:
        section = section[:following.start()]
    rating = re.search(
        r"(?im)^\s*(?:[-*]\s*)?(?:(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:|(?:\*\*)?(?:recommendation|rating)\s*:(?:\*\*)?)?\s*"
        r"(?:\*\*)?(buy|hold|sell|insufficient\s+evidence)\b(?:\.)?(?:\*\*)?",
        section,
    )
    if not rating:
        raise SystemExit("refused: final report recommendation has no explicit Buy, Hold, Sell, or Insufficient Evidence rating")
    # Retain the actual wording while removing only the rating line. A short
    # label alone is not a reason for an investment judgment.
    remainder = section[:rating.start()] + section[rating.end():]
    rationale = re.sub(r"(?im)^\s*(?:\*\*)?(?:recommendation|rating|rationale|investment thesis)(?:\*\*)?\s*:\s*", "", remainder)
    words = re.findall(r"[A-Za-z]{2,}", rationale)
    if len(words) < 5:
        raise SystemExit("refused: final report recommendation has no supporting rationale")


def verify_worksheet_valuation_reconciliation(text: str, evidence: dict) -> None:
    """Require a completed valuation to appear in the actual recommendation.

    A worksheet result cannot force Buy or Sell. It must be visible in the
    recommendation. A rating that opposes two material cases needs a
    filing-backed explanation; Insufficient Evidence is not a substitute when
    a completed price-and-valuation record can support a judgment.
    """
    company = evidence.get("company_valuation") if isinstance(evidence.get("company_valuation"), dict) else {}
    if company.get("status") == "complete":
        # A completed, traceable company valuation supersedes the historical
        # teaching worksheet for the rating decision.  The worksheet remains
        # in the report as a benchmark, but cannot control the recommendation.
        cases = company.get("scenarios", {})
        section = re.search(r"(?ims)^#{1,6}\s+investment recommendation\s*$(.*?)(?=^#{1,6}\s|\Z)", text)
        body = section.group(1).lower() if section else ""
        if "company-specific valuation" not in body or "valuation reconciliation" not in body:
            raise SystemExit("refused: final report recommendation does not reconcile the completed company-specific valuation")
        for name in ("bear", "base", "bull"):
            value = cases.get(name, {}).get("equity_value_per_share") if isinstance(cases.get(name), dict) else None
            if value is None or f"${float(value):.2f}" not in text:
                raise SystemExit(f"refused: final report does not state the company-specific {name} valuation")
        decision = company.get("recommendation") if isinstance(company.get("recommendation"), dict) else {}
        expected_rating = str(decision.get("rating") or "")
        stated = re.search(r"(?im)^\s*\*\*Recommendation:\*\*\s*(Buy|Hold|Sell|Insufficient Evidence)\b", body)
        if expected_rating and (not stated or stated.group(1).lower() != expected_rating.lower()):
            raise SystemExit("refused: final report recommendation does not match the saved deterministic valuation decision")
        if expected_rating and f"{float(decision.get('threshold', .15)) * 100:.0f}% implied upside or downside" not in body:
            raise SystemExit("refused: final report does not state the deterministic valuation recommendation threshold")
        return
    calculations = evidence.get("worksheet_calculations", {})
    values = (evidence.get("price", {}).get("value"), calculations.get("low_case_per_share"), calculations.get("middle_case_per_share"))
    if not all(isinstance(value, (int, float)) for value in values):
        return
    heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", text)
    if not heading:
        return
    level = len(heading.group(0)) - len(heading.group(0).lstrip("#"))
    section = text[heading.end():]
    following = re.search(rf"(?m)^#{{1,{level}}}\s+", section)
    if following:
        section = section[:following.start()]
    lower = section.lower()
    if "worksheet valuation reconciliation" not in lower:
        raise SystemExit("refused: final report recommendation does not address the completed worksheet valuation")
    if "20% materiality threshold" not in lower:
        raise SystemExit("refused: final report recommendation does not document the symmetric 20% valuation materiality threshold")
    price, low, middle = map(float, values)
    for value, label in ((price, "market price"), (low, "low-case valuation"), (middle, "middle-case valuation")):
        if f"${value:.2f}" not in section:
            raise SystemExit(f"refused: final report recommendation does not state the {label}")
    rating = re.search(
        r"(?im)^\s*(?:(?:\*\*)?(?:recommendation|rating):(?:\*\*)?\s*|"
        r"(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:\s*)(?:\*\*)?"
        r"(buy|hold|sell|insufficient\s+evidence)\b",
        section,
    )
    if not rating:
        return
    outcome = rating.group(1).replace("  ", " ").title()
    low_gap = (price - low) / price if price else 0.0
    middle_gap = (price - middle) / price if price else 0.0
    materially_below = low_gap >= 0.20 and middle_gap >= 0.20
    materially_above = low_gap <= -0.20 and middle_gap <= -0.20
    if outcome == "Insufficient Evidence":
        raise SystemExit("refused: completed market price and both worksheet valuation cases can support a directional recommendation; Insufficient Evidence is not justified by a valuation conflict alone")
    conflicts = (materially_below and outcome in {"Buy", "Hold"}) or (materially_above and outcome in {"Sell", "Hold"})
    if conflicts:
        explanation = bool(re.search(r"(?i)(countervailing evidence|does not (?:capture|reflect)|conservative assumption|valuation limitation|assumption)", section))
        source = bool(re.search(r"(?i)(SEC|XBRL|filing|earnings release|saved evidence)", section))
        if not (explanation and source):
            raise SystemExit("refused: recommendation does not give a filing-backed explanation for its material worksheet valuation conflict")


def verify(report: Path) -> None:
    text = report.read_text(encoding="utf-8")
    marker = "## Worksheet view\n"
    if marker not in text:
        raise SystemExit("refused: final report has no worksheet view")
    temporary = report.parent / ".hook-worksheet.md"
    temporary.write_text(text.split(marker, 1)[1], encoding="utf-8")
    try:
        worksheet_hook.verify(temporary)
    finally:
        temporary.unlink(missing_ok=True)
    supported = support_values(report.parent)
    evidence = json.loads((report.parent / "evidence.json").read_text(encoding="utf-8"))
    verify_ratio_alignment(evidence)
    verify_recommendation(text)
    verify_worksheet_valuation_reconciliation(text, evidence)
    for line_no, line in enumerate(text.splitlines(), 1):
        # A source path can contain dates or export sequence numbers. They identify the
        # external file; they are not numeric claims in the report.
        claim_line = re.sub(r"\S+\.(?:csv|xlsx)\b", "", line, flags=re.I)
        for token in NUMBER.findall(claim_line):
            threshold = re.search(r"(?:exceeding|more than|over|at least)\s+\$?" + re.escape(token), line, re.I)
            if threshold and any(candidate >= parsed(token) for candidate in supported):
                continue
            if not identifier(line, token) and not close_enough(parsed(token), supported):
                raise SystemExit(f"refused: line {line_no}, {token} is not in saved evidence, a saved filing, or a printed calculation")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    verify(args.report.resolve())


if __name__ == "__main__":
    main()
