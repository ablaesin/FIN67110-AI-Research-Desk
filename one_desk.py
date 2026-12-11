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
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

import desk
import company_valuation_service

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


def _relative_range_contains_market(company: dict, price: float) -> tuple[bool, str]:
    """Identify a visible historical-multiple conflict without making it intrinsic value."""
    crosscheck = company.get("relative_valuation_crosscheck", {})
    if not isinstance(crosscheck, dict):
        return False, ""
    # Profitable issuers use the saved earnings cross-check; loss makers use
    # revenue multiples.  The target's own historical range has priority over
    # a broad peer set with different business economics.
    for name in ("earnings", "revenue"):
        item = crosscheck.get(name, {})
        historical = item.get("target_historical_implied_per_share", {}) if isinstance(item, dict) else {}
        if not isinstance(historical, dict):
            continue
        low, high = historical.get("p25"), historical.get("p75")
        if isinstance(low, (int, float)) and isinstance(high, (int, float)) and low > 0 and high > 0:
            if low * .80 <= price <= high * 1.10:
                return True, f"The authorized historical {name} multiple cross-check places the market price within or near the target's own five-year range."
    return False, ""


def recommendation_review(run: Path, report: str, evidence: dict, worksheet: str) -> str | None:
    """Run one bounded, post-worksheet decision review when both cases exist."""
    company = evidence.get("company_valuation") if isinstance(evidence.get("company_valuation"), dict) else {}
    if company.get("status") == "complete":
        cases = company.get("scenarios", {})
        price = float(company.get("market_price"))
        bear, base, bull = (float(cases[name]["equity_value_per_share"]) for name in ("bear", "base", "bull"))
        method = str(company.get("method") or "company-specific valuation")
        decision = company.get("recommendation") if isinstance(company.get("recommendation"), dict) else {}
        rating = str(decision.get("rating") or "Insufficient Evidence")
        conviction = str(decision.get("conviction") or "Low")
        direction = str(decision.get("rationale") or "A complete valuation exists but no deterministic recommendation record was saved.")
        threshold = float(decision.get("threshold", .15))
        consistency = company.get("valuation_consistency_review", {})
        material_crosscheck_gap = bool(isinstance(consistency, dict) and consistency.get("material_discrepancy"))
        return (
            f"**Recommendation:** {rating}\n"
            f"**Rationale:** {direction} The completed company-specific valuation reports ${bear:.2f} bear, ${base:.2f} base, and ${bull:.2f} bull per share versus ${price:.2f}. "
            f"Conviction: {conviction}. Principal risks: discount-rate sensitivity, forecast-growth or profitability sensitivity, and the method-specific financial-input limits. "
            f"The view would change if the dated financial inputs or scenario evidence moves the range materially.\n"
            f"**Valuation reconciliation:** This rating uses the completed {method}. "
            f"The deterministic Buy/Sell threshold is {threshold * 100:.0f}% implied upside or downside to the composite base case. "
            + (f"WACC is {float(company['wacc']) * 100:.2f}%; " if isinstance(company.get("wacc"), (int, float)) else "It is an equity valuation, so it uses CAPM cost of equity rather than an incomplete WACC bridge; ")
            + (f"reverse-DCF five-year FCFF growth is {float(company['reverse_dcf_five_year_fcff_growth']) * 100:.2f}%." if isinstance(company.get("reverse_dcf_five_year_fcff_growth"), (int, float)) else "the stated scenario assumptions are saved with the run.")
            + (" The valuation consistency review found a 30% or greater intrinsic-versus-relative gap; the rating does not blend the methods." if material_crosscheck_gap else "")
        )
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
    company = evidence.get("company_valuation") if isinstance(evidence.get("company_valuation"), dict) else {}
    if company.get("status") == "complete":
        # The deterministic valuation review is the controlling recommendation.
        # Remove the model's earlier rating rather than displaying two ratings.
        if review is None:
            raise RuntimeError("A completed company valuation requires the deterministic recommendation review.")
        # ``start`` is already immediately after the retained heading.
        return report[:start] + "\n\n" + review + "\n" + report[end:]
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


def _score_from_cutoffs(value: float, cutoffs: tuple[tuple[float, int], ...]) -> int:
    """Return a documented 1--5 score without asking a model to recalculate it."""
    for floor, score in cutoffs:
        if value >= floor:
            return score
    return 1


def _criterion_scores_table(evidence: dict) -> str:
    """Render the Financial Analyst's fixed-score criteria for a client report.

    The roles already define these four fixed cutoffs.  This formatter reads
    only aligned annual facts and code-calculated ratios already saved in the
    run.  It intentionally does not write scores back into evidence or affect
    the investment recommendation.
    """
    ratios = evidence.get("ratios_calculated_in_code", {})
    annual = evidence.get("annual_numbers", {})
    if not isinstance(ratios, dict) or not isinstance(annual, dict):
        return "## Criterion scores\n\nNo aligned annual financial criteria are available to score."

    def ratio(name: str) -> float | None:
        item = ratios.get(name, {})
        value = item.get("value") if isinstance(item, dict) else None
        return float(value) if isinstance(value, (int, float)) else None

    def fact(name: str) -> float | None:
        item = annual.get(name, {})
        value = item.get("value") if isinstance(item, dict) else None
        return float(value) if isinstance(value, (int, float)) else None

    rows: list[tuple[str, str, str, str]] = []
    growth = ratio("annual_revenue_growth")
    if growth is None:
        rows.append(("Revenue growth", "Not scored", "Not available", "Aligned annual revenue growth is unavailable."))
    else:
        score = _score_from_cutoffs(growth, ((.15, 5), (.08, 4), (0, 3), (-.10, 2)))
        rows.append(("Revenue growth", f"{score}/5", f"{growth * 100:.2f}%",
                     f"Annual growth meets the {score}/5 fixed cutoff."))

    margin = ratio("operating_margin")
    if margin is None:
        rows.append(("Operating margin", "Not scored", "Not available", "Aligned operating income and revenue are unavailable."))
    else:
        score = _score_from_cutoffs(margin, ((.20, 5), (.10, 4), (.05, 3), (0, 2)))
        rows.append(("Operating margin", f"{score}/5", f"{margin * 100:.2f}%",
                     f"The reported annual margin meets the {score}/5 fixed cutoff."))

    leverage = ratio("debt_to_equity")
    if leverage is None:
        rows.append(("Financial stability", "Not scored", "Not available", "Aligned debt and equity are unavailable."))
    else:
        # Lower debt-to-equity is better under the fixed Financial Analyst rule.
        score = 5 if leverage < .5 else 4 if leverage < 1 else 3 if leverage < 2 else 2 if leverage < 3 else 1
        rows.append(("Financial stability", f"{score}/5", f"{leverage:.2f}x debt-to-equity",
                     f"Leverage falls in the {score}/5 fixed debt-to-equity band."))

    fcf = ratio("free_cash_flow")
    net_income = fact("net_income")
    if fcf is None or net_income is None or net_income <= 0:
        rows.append(("Free-cash-flow conversion", "Not scored", "Not meaningful or unavailable",
                     "Conversion is not scored when annual net income is nonpositive or an aligned cash-flow fact is unavailable."))
    else:
        conversion = fcf / net_income
        score = _score_from_cutoffs(conversion, ((1, 5), (.75, 4), (.50, 3), (0, 2)))
        rows.append(("Free-cash-flow conversion", f"{score}/5", f"{conversion * 100:.2f}%",
                     f"Free cash flow as a share of annual net income meets the {score}/5 fixed cutoff."))

    lines = [
        "## Criterion scores",
        "",
        "| Criterion | Score | Key financial number | One-line reasoning |",
        "| --- | --- | --- | --- |",
    ]
    lines.extend(f"| {criterion} | {score} | {number} | {reasoning} |" for criterion, score, number, reasoning in rows)
    return "\n".join(lines)


def _strip_client_filing_tags(text: str) -> str:
    """Remove technical filing tags from client-facing prose, not the appendix."""
    # These patterns occur in agent prose.  The exact, source-tagged text is
    # retained below in the Evidence appendix for traceability.
    text = re.sub(r"\s*\((?:tag|tags)\s*:\s*[^)]*\)", "", text, flags=re.I)
    text = re.sub(r";\s*(?:source|filing line)\s*:\s*[^)]*", "", text, flags=re.I)
    text = re.sub(r"\s*\((?:source|filing line)\s*:\s*[^)]*\)", "", text, flags=re.I)
    # Agent prose occasionally makes a filing-line citation its own clause.
    # Remove the full clause, including any quoted table line, before it can
    # leave fragments such as ".1)" in the client report.
    text = re.sub(r"(?im)\s*filing line\s*:\s*[^\n]*", "", text)
    text = re.sub(r"\s*\(XBRL\s+[^)]*\)", "", text, flags=re.I)
    text = re.sub(r"`(?:[A-Za-z][A-Za-z0-9_]*|earnings_release_excerpt|business_and_mda_excerpt|latest_10q_excerpt)`", "", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


def _split_client_report(verified: str, evidence: dict, reconciliation: str, company_valuation: str) -> tuple[str, str]:
    """Put the decision first and keep tagged proof in a separate appendix."""
    start = re.search(r"(?im)^#\s+overview\s*$", verified)
    client_body = verified[start.start():] if start else verified
    recommendation = _recommendation_section(verified)
    if recommendation:
        heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", verified)
        assert heading is not None
        client_recommendation = heading.group(0) + verified[recommendation[0]:recommendation[1]]
    else:
        client_recommendation = "# Investment Recommendation\n\nNo explicit rating was generated from the saved evidence."
    # The report's original recommendation is not repeated later in the client
    # narrative.  The report hook reads this first, complete decision section.
    body_recommendation = _recommendation_section(client_body)
    if body_recommendation:
        heading = re.search(r"(?im)^#{1,6}\s+investment recommendation\s*$", client_body)
        assert heading is not None
        client_body = client_body[:heading.start()] + client_body[body_recommendation[1]:]
    client = "\n\n".join((
        _strip_client_filing_tags(client_recommendation).strip(),
        _strip_client_filing_tags(company_valuation).strip(),
        "## Course worksheet benchmark\n" + reconciliation,
        _criterion_scores_table(evidence),
        _strip_client_filing_tags(client_body).strip(),
    )).strip()
    if start:
        appendix = "\n\n".join((
            "## Evidence appendix",
            "### Filing and verification record\n" + verified[:start.start()].strip(),
            "### Source-tagged underlying analysis\n" + verified[start.start():].strip(),
        ))
    else:
        appendix = "\n\n".join((
            "## Evidence appendix",
            "### Filing and verification record\nNo separate verifier record was saved.",
            "### Source-tagged underlying analysis\n" + verified.strip(),
        ))
    return client, appendix


def final_report(run: Path) -> Path:
    evidence = json.loads((run / "evidence.json").read_text(encoding="utf-8"))
    # Recreate deterministic, formula-labelled ratios that may predate a
    # calculation added after an interrupted run.  This uses only saved,
    # aligned annual facts; it never asks a model to repair a numeric claim.
    ratios = evidence.setdefault("ratios_calculated_in_code", {})
    if isinstance(ratios, dict) and isinstance(evidence.get("annual_numbers"), dict):
        for key, value in desk.calculated_ratios(evidence["annual_numbers"]).items():
            ratios.setdefault(key, value)
    # Rebuild only the deterministic valuation from the already saved,
    # point-in-time evidence. This keeps a resumed report aligned with current
    # valuation safeguards without repeating SEC collection or any model role.
    evidence["company_valuation"] = company_valuation_service.build(evidence)
    (run / "evidence.json").write_text(json.dumps(evidence, indent=2, default=str), encoding="utf-8")
    names = []
    for key, source in evidence.get("sources", {}).items():
        if isinstance(source, dict) and source.get("accession"):
            names.append(f"{key} {source['accession']}")
    if (run / "filings" / "form10_information_statement.txt").exists(): names.append("Form 10 information statement saved with run")
    verified = (run / "verified_report.md").read_text(encoding="utf-8")
    verified = re.sub(r"(?i)\btrailing\s+(?:P/?E|price[- ]earnings)\b", "price-to-annual-diluted-EPS", verified)
    verified = re.sub(r"(?i)\btrailing\s+diluted\s+EPS\b", "annual diluted EPS", verified)
    # A percentage "conversion" of negative net income is not economically
    # meaningful.  It also invites a model to state an unsourced percentage
    # rather than the saved cash-flow facts.  Preserve the fact that the
    # issuer has negative income, but remove the invalid ratio generically.
    verified = re.sub(
        r"(?im)(?:the\s+)?free[- ]conversion ratio input is\s+[-+]?\d+(?:\.\d+)?%\s+conversion of negative net income\s*\([^\n]*\)\.?",
        "Free-cash-flow conversion relative to negative net income is not meaningful and is not used as a valuation ratio.",
        verified,
    )
    worksheet = (run / "worksheet.md").read_text(encoding="utf-8")
    source_report = (run / "report.md").read_text(encoding="utf-8")
    try:
        review = recommendation_review(run, source_report, evidence, worksheet)
    except Exception as error:
        details = {"stage": "recommendation_reviewer", "error_type": type(error).__name__,
                   "message": str(error), "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                   "public_message": "The AI provider was temporarily unavailable during the final recommendation review. Saved research remains available for a safe resume."}
        (run / "failure.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
        with (run / "diagnostics.log").open("a", encoding="utf-8") as log:
            log.write(traceback.format_exc())
        raise
    verified = reconcile_recommendation_with_worksheet(verified, evidence, review)
    valuation = evidence.get("company_valuation") if isinstance(evidence.get("company_valuation"), dict) else {}
    calculations = evidence.get("worksheet_calculations", {})
    price = evidence.get("price", {}).get("value")
    middle = calculations.get("middle_case_per_share")
    recommendation_bounds = _recommendation_section(verified)
    stated_rating = _stated_rating(verified[recommendation_bounds[0]:recommendation_bounds[1]]) if recommendation_bounds else None
    if valuation.get("status") == "complete":
        reconciliation = ("Worksheet valuation reconciliation: The original course worksheet remains a historical benchmark. "
                          "The completed company-specific valuation, not this worksheet, controls the rating.")
    elif middle is None or price is None:
        reconciliation = ("Worksheet valuation reconciliation: No completed owner-cash-flow valuation is available. "
                          "The report rating, if present, is not valuation-backed; a valuation-based rating remains insufficiently supported.")
    else:
        relation = "above" if float(price) > float(middle) else "at or below"
        reconciliation = (f"Worksheet valuation reconciliation: The saved price of ${float(price):.2f} is {relation} the "
                          f"middle-case value of ${float(middle):.2f} per share. "
                          "This worksheet result must be considered with the report rating; it does not by itself establish a Buy, Hold, or Sell rating.")
    if not stated_rating:
        reconciliation += " The report does not state a rating because the available evidence is insufficient."
    if valuation.get("status") == "complete":
        cases = valuation.get("scenarios", {})
        stated_cases = "; ".join(
            f"{name}: ${float(value['equity_value_per_share']):.2f} per share"
            for name, value in cases.items() if isinstance(value, dict) and value.get("equity_value_per_share") is not None
        )
        details = str(valuation.get("method") or "company-specific valuation") + ". "
        if isinstance(valuation.get("fcff"), (int, float)):
            details += f"FCFF: ${float(valuation['fcff']) / 1_000_000_000:.3f}B. "
        if isinstance(valuation.get("wacc"), (int, float)):
            details += f"WACC: {float(valuation['wacc']) * 100:.2f}%. "
        elif isinstance(valuation.get("cost_of_equity"), (int, float)):
            details += f"CAPM cost of equity: {float(valuation['cost_of_equity']) * 100:.2f}%. "
        details += f"Scenarios: {stated_cases}. "
        assumptions = valuation.get("assumptions", {})
        if isinstance(assumptions, dict):
            trace = []
            for key, label in (
                ("historical_revenue_cagr", "reported revenue CAGR"),
                ("historical_net_income_cagr", "reported net-income CAGR"),
                ("annual_revenue_guidance_growth", "annual consolidated-revenue guidance"),
                ("selected_forward_growth_anchor", "selected forward-growth anchor"),
            ):
                value = assumptions.get(key)
                if isinstance(value, (int, float)):
                    trace.append(f"{label} {float(value) * 100:.2f}%")
            target = assumptions.get("target_historical_multiples")
            if isinstance(target, dict):
                for metric, label in (("earnings_multiple", "target historical P/E median"),
                                      ("revenue_multiple", "target historical P/S median"),
                                      ("ev_revenue_multiple", "target historical EV/revenue median"),
                                      ("ev_gross_profit_multiple", "target historical EV/gross-profit median")):
                    item = target.get(metric)
                    median = item.get("median") if isinstance(item, dict) else None
                    if isinstance(median, (int, float)):
                        trace.append(f"{label} {float(median):.2f}x")
            bridge = assumptions.get("net_debt_for_ev_bridge")
            if isinstance(bridge, (int, float)):
                trace.append(f"net debt used in EV bridge ${float(bridge) / 1_000_000_000:.3f}B")
            if trace:
                details += "Traceable inputs: " + "; ".join(trace) + ". "
        if isinstance(valuation.get("reverse_dcf_five_year_fcff_growth"), (int, float)):
            details += f"Reverse-DCF five-year FCFF growth implied by the observed price: {float(valuation['reverse_dcf_five_year_fcff_growth']) * 100:.2f}%."
        else:
            details += "The saved scenario assumptions and sensitivity output identify the model limits."
        crosscheck = valuation.get("relative_valuation_crosscheck", {})
        if isinstance(crosscheck, dict):
            lines = []
            for label in ("earnings", "revenue"):
                item = crosscheck.get(label, {})
                implied = item.get("target_historical_implied_per_share", {}) if isinstance(item, dict) else {}
                if isinstance(implied, dict) and isinstance(implied.get("median"), (int, float)):
                    lines.append(f"{label} historical median implies ${float(implied['median']):.2f} per share")
            if lines:
                details += " Relative-valuation cross-check: " + "; ".join(lines) + ". " + str(crosscheck.get("information_limit", ""))
        consistency = valuation.get("valuation_consistency_review", {})
        if isinstance(consistency, dict) and consistency.get("required_review"):
            details += " Valuation consistency review: " + str(consistency["required_review"])
        company_valuation = "## Company-specific valuation\n" + details
    else:
        limits = valuation.get("limitations", []) if isinstance(valuation, dict) else []
        company_valuation = "## Company-specific valuation\nNot completed: " + ("; ".join(map(str, limits)) if limits else "required dated inputs are unavailable.")
    client, appendix = _split_client_report(verified, evidence, reconciliation, company_valuation)
    out = run / "final_report.md"
    out.write_text(
        client + "\n\n" + appendix + "\n\n## Worksheet view\n" + worksheet,
        encoding="utf-8",
    )
    return out


def _record_run_failure(run: Path, stage: str, error: Exception, recovery: str | None = None) -> None:
    """Write a concise, actionable failure record for the web client."""
    message = str(error).strip() or type(error).__name__
    details = {
        "stage": stage,
        "error_type": type(error).__name__,
        "message": message,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "public_message": stage.replace("_", " ").capitalize() + " stopped: " + message + ". Saved evidence and completed work are available for recovery.",
        "recovery": recovery or "Resume Research reuses validated SEC evidence and completed work, then reruns only the stage that needs repair.",
    }
    (run / "failure.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    with (run / "diagnostics.log").open("a", encoding="utf-8") as log:
        log.write(f"\n[{stage}] {message}\n")


def verify_final_report_with_repair(run: Path) -> Path:
    """Run the strict final hook and make one evidence-limited report repair.

    The repair is deliberately bounded to one Strategy Manager regeneration.
    It never changes saved evidence, calculations, or hook rules.
    """
    report = final_report(run)
    command = [sys.executable, str(REPORT_HOOK), str(report)]
    first = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    if first.returncode == 0:
        (run / "failure.json").unlink(missing_ok=True)
        return report
    reason = (first.stderr or first.stdout or "Final-report verification failed.").strip()
    print(reason, flush=True)
    print("final-report hook: regenerating rejected report content from verified evidence", flush=True)
    try:
        import agent_team
        agent_team.repair_report_for_external_hook(run, reason)
        report = final_report(run)
        second = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
        if second.returncode == 0:
            (run / "failure.json").unlink(missing_ok=True)
            return report
        final_reason = (second.stderr or second.stdout or "Final-report verification failed after repair.").strip()
        print(final_reason, flush=True)
        raise RuntimeError(final_reason)
    except Exception as error:
        _record_run_failure(run, "final_report_hook", error,
                            "Resume Research reuses validated SEC evidence and completed agent work, then regenerates only the rejected report content.")
        raise RuntimeError("Final-report verification could not complete after one evidence-limited repair pass.") from error


def replay(source: Path) -> Path:
    if not (source / "verified_report.md").is_file() or not (source / "report.md").is_file():
        raise RuntimeError("Replay requires a completed saved agent report. This run has saved evidence only; resume or start research instead.")
    target = RUNS / f"{source.name}-replay-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    shutil.copytree(source, target)
    if not (target / "worksheet.md").exists():
        subprocess.run([sys.executable, str(WORKSHEET), str(target), "--no-model"], check=True)
    subprocess.run([sys.executable, str(HOOK), str(target / "worksheet.md")], check=True)
    return verify_final_report_with_repair(target)


def resume(source: Path) -> Path:
    """Copy a failed run and continue it only after evidence validation.

    The source remains immutable.  A resumed folder retains the original
    evidence and completed nodes, which makes its provenance reviewable.
    """
    source = source.resolve()
    if not source.is_dir() or source.parent != RUNS.resolve():
        raise RuntimeError("Resume requires a saved run directory under runs/.")
    evidence_path = source / "evidence.json"
    release_path = source / "filings" / "earnings_release.txt"
    if not evidence_path.is_file() or not release_path.is_file():
        raise RuntimeError("Resume refused: saved SEC evidence is incomplete.")
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    ticker = str(evidence.get("ticker", "")).upper()
    if not re.fullmatch(r"[A-Z]{1,6}", ticker):
        raise RuntimeError("Resume refused: saved evidence has no valid ticker.")
    if not desk.is_exhibit_99_1_document(release_path.read_text(encoding="utf-8", errors="replace")):
        raise RuntimeError("Resume refused: the saved earnings-release document is not Exhibit 99.1. Start a fresh run.")
    target = RUNS / f"{source.name}-resumed-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    shutil.copytree(source, target)
    try:
        subprocess.run([sys.executable, str(ROOT / "agent_team.py"), "--resume", str(target)], check=True, cwd=ROOT)
        command = [sys.executable, str(WORKSHEET), str(target)]
        subprocess.run(command, check=True, cwd=ROOT)
    except subprocess.CalledProcessError as error:
        _record_run_failure(target, "resume_agent_or_worksheet", error)
        raise RuntimeError("Resume stopped before worksheet verification. Saved evidence and completed stages remain available.") from error
    try:
        subprocess.run([sys.executable, str(HOOK), str(target / "worksheet.md")], check=True, cwd=ROOT)
    except subprocess.CalledProcessError as error:
        _record_run_failure(target, "worksheet_hook", error,
                            "Resume Research retains the saved evidence and regenerates the worksheet from those facts.")
        raise RuntimeError("Resume stopped at worksheet verification. Saved evidence and completed stages remain available.") from error
    try:
        verify_final_report_with_repair(target)
    except Exception as error:
        raise RuntimeError("Resume stopped at final-report verification. Saved evidence and completed stages remain available.") from error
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
    parser.add_argument("--resume", type=Path, metavar="RUN", help="Resume a saved failed run without repeating SEC collection.")
    parser.add_argument("--offline-worksheet", action="store_true", help="Test-only: do not call the worksheet model.")
    args = parser.parse_args()
    if args.replay:
        start = time.monotonic(); print("order: replay → worksheet hook → final-report hook")
        try:
            print(replay(args.replay.resolve())); elapsed("replay", start); return
        except Exception as error:
            print(f"RESEARCH_FAILED: {error}", flush=True)
            raise SystemExit(1) from None
    if args.resume:
        start = time.monotonic(); print("order: validated resume → worksheet → verification hooks")
        try:
            print(resume(args.resume)); elapsed("resume", start); return
        except Exception as error:
            print(f"RESEARCH_FAILED: {error}", flush=True)
            raise SystemExit(1) from None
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
        # A saved close belongs to its original release-time information set.
        # Never silently reuse it for a new run.  ``desk.py`` retrieves an
        # authorized point-in-time close when neither a file nor a complete
        # manual override is supplied.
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
    try:
        subprocess.run(command, check=True); elapsed("worksheet", start)
    except subprocess.CalledProcessError as error:
        _record_run_failure(run, "worksheet", error)
        raise SystemExit("RESEARCH_FAILED: Worksheet generation failed. Open the saved run or Resume Research.") from None
    try:
        start = time.monotonic(); subprocess.run([sys.executable, str(HOOK), str(run / "worksheet.md")], check=True); elapsed("worksheet hook", start)
    except subprocess.CalledProcessError as error:
        _record_run_failure(run, "worksheet_hook", error,
                            "Resume Research retains the saved evidence and regenerates the worksheet from those facts.")
        raise SystemExit("RESEARCH_FAILED: Worksheet verification failed. Open the saved run or Resume Research.") from None
    try:
        start = time.monotonic(); report = verify_final_report_with_repair(run); elapsed("final-report hook", start)
    except Exception:
        raise SystemExit("RESEARCH_FAILED: Final-report verification failed. Open the saved run or Resume Research.") from None
    print(report)


if __name__ == "__main__":
    main()
