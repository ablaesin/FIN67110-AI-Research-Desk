#!/usr/bin/env python3
"""FIN 67110 agent team: a fixed LangGraph workflow with an always-on verifier."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

from google import genai
from langgraph.graph import END, START, StateGraph

import desk

ROOT = Path(__file__).parent
RUNS = ROOT / "runs"
ROLES = ROOT / "roles"
SECTION_NAMES = ["Overview", "Market Positioning and Growth Outlook", "Valuation Insights", "Future Developments and Strategic Recommendations", "Investment Recommendation"]


class TeamState(TypedDict, total=False):
    run_dir: str
    ticker: str
    evidence: dict[str, Any]
    research: str
    financial: str
    advisor: str
    report: str
    verified_report: str
    retry_role: str
    retry_section: str


def save_node(run_dir: Path, name: str, payload: dict[str, Any]) -> None:
    (run_dir / "nodes").mkdir(exist_ok=True)
    (run_dir / "nodes" / f"{name}.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def record_failure(run_dir: Path, stage: str, error: Exception) -> dict[str, Any]:
    """Persist diagnostics locally while keeping the website error safe to show."""
    details = {
        "stage": stage,
        "error_type": type(error).__name__,
        "message": str(error),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    if isinstance(error, desk.ModelServiceError):
        details["attempts"] = error.attempts
        public = f"The AI provider was temporarily unavailable during {stage.replace('_', ' ')}."
    else:
        public = f"Research stopped during {stage.replace('_', ' ')}."
    details["public_message"] = public + " Saved evidence and completed stages are available for a safe resume."
    (run_dir / "nodes").mkdir(exist_ok=True)
    (run_dir / "failure.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    with (run_dir / "diagnostics.log").open("a", encoding="utf-8") as log:
        log.write(f"\n[{details['timestamp_utc']}] {stage}: {type(error).__name__}: {error}\n")
        log.write(traceback.format_exc())
    return details


def saved_evidence_for_resume(run_dir: Path) -> dict[str, Any]:
    """Reject incomplete or parent-8-K evidence before any saved output is reused."""
    path = run_dir / "evidence.json"
    if not path.is_file():
        raise SystemExit("Resume refused: saved evidence.json is missing.")
    try:
        evidence = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SystemExit("Resume refused: saved evidence.json is not valid JSON.") from error
    ticker = str(evidence.get("ticker", "")).upper()
    if not re.fullmatch(r"[A-Z]{1,6}", ticker):
        raise SystemExit("Resume refused: saved evidence has no valid ticker.")
    release = evidence.get("sources", {}).get("earnings_release", {})
    url = release.get("url", "") if isinstance(release, dict) else ""
    text_path = run_dir / "filings" / "earnings_release.txt"
    if not isinstance(url, str) or "/Archives/edgar/data/" not in url or not text_path.is_file():
        raise SystemExit("Resume refused: saved Exhibit 99.1 source is incomplete.")
    text = text_path.read_text(encoding="utf-8", errors="replace")
    if not desk.is_exhibit_99_1_document(text):
        raise SystemExit("Resume refused: saved earnings-release evidence is not an Exhibit 99.1 document. Start a fresh run.")
    if not isinstance(evidence.get("price"), dict) or evidence["price"].get("value") is None:
        raise SystemExit("Resume refused: saved market-price evidence is incomplete.")
    return evidence


def reusable_node(run_dir: Path, name: str, evidence: dict[str, Any]) -> str | None:
    """Return a validated completed role output, otherwise require that role again."""
    path = run_dir / "nodes" / f"{name}.json"
    if not path.is_file():
        return None
    try:
        node = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    output = node.get("output")
    if not isinstance(output, str) or len(output.strip()) < 40:
        return None
    context = node.get("input", {}).get("context", {})
    if name in {"research_analyst", "financial_analyst"}:
        saved_sources = context.get("evidence", {}).get("sources") if isinstance(context, dict) else None
        if saved_sources != evidence.get("sources"):
            return None
    return output


def role_text(name: str) -> str:
    path = ROLES / f"{name}.md"
    if not path.exists():
        raise SystemExit(f"Missing {path}. Write this persona yourself before a full team run.")
    return path.read_text(encoding="utf-8")


def required_insight(role: str, evidence: dict[str, Any]) -> str:
    """Create a filing-grounded fallback insight; never substitute an invented claim."""
    numbers = evidence.get("annual_numbers", {})
    if role == "research_analyst":
        history = evidence.get("revenue_history", [])
        if len(history) >= 2 and float(history[1].get("val", 0)):
            growth = (float(history[0]["val"]) / float(history[1]["val"]) - 1) * 100
            return f"Insight: Annual revenue grew {growth:.2f}% from {history[1]['end']} to {history[0]['end']} (XBRL `{history[0]['tag']}`)."
    if role == "financial_analyst":
        fcf = evidence.get("ratios_calculated_in_code", {}).get("free_cash_flow", {}).get("value")
        net_income = numbers.get("net_income", {}).get("value")
        if fcf is not None and net_income:
            return f"Insight: Free cash flow was {float(fcf) / float(net_income) * 100:.2f}% of net income, using XBRL `NetCashProvidedByUsedInOperatingActivities`, `PaymentsToAcquirePropertyPlantAndEquipment`, and `NetIncomeLoss`."
    pe = evidence.get("ratios_calculated_in_code", {}).get("price_to_annual_diluted_eps", {}).get("value")
    if pe is not None:
        return f"Insight: Price divided by annual diluted EPS was {float(pe):.2f}x, calculated as the supplied price divided by XBRL `EarningsPerShareDiluted`; peer P/E comparison is not provided."
    return "Insight: No additional filing-grounded insight is available."


def ensure_substantive_insight(output: str, role: str, evidence: dict[str, Any]) -> str:
    insight = required_insight(role, evidence)
    if re.search(r"(?mi)^Insight:\s*(?:not provided|no additional filing-grounded insight is available)\s*$", output):
        return re.sub(r"(?mi)^Insight:\s*(?:not provided|no additional filing-grounded insight is available)\s*$", insight, output)
    if not re.search(r"(?mi)^Insight:\s*.+$", output):
        return output.rstrip() + "\n\n" + insight
    return output


def node_steps(state: TeamState) -> dict[str, Any]:
    print("steps")
    run_dir = Path(state["run_dir"])
    evidence = state["evidence"]
    save_node(run_dir, "steps", {"input": {"ticker": state["ticker"]}, "output": evidence})
    return {}


def call_node(name: str, output_key: str, task: str, context_keys: list[str], expected: str, save_name: str | None = None):
    def run(state: TeamState) -> dict[str, Any]:
        print(name.replace("_", " "), flush=True)
        run_dir = Path(state["run_dir"])
        context = {key: state[key] for key in context_keys}
        if name in {"research_analyst", "financial_analyst"}:
            evidence = state["evidence"]
            if name == "research_analyst":
                context["evidence"] = {"sources": evidence["sources"], "business_and_mda_excerpt": evidence["business_and_mda_excerpt"][:4000],
                                       "latest_10q_excerpt": evidence["latest_10q_excerpt"][:4000], "earnings_release_excerpt": evidence["earnings_release_excerpt"][:4000],
                                       "annual_numbers": evidence["annual_numbers"], "ratios_calculated_in_code": evidence["ratios_calculated_in_code"]}
            else:
                context["evidence"] = {"sources": evidence["sources"], "annual_numbers": evidence["annual_numbers"],
                                       "ratios_calculated_in_code": evidence["ratios_calculated_in_code"], "revenue_history": evidence["revenue_history"],
                                       "price": evidence["price"], "peers": evidence["peers"],
                                       "earnings_release_excerpt": evidence["earnings_release_excerpt"][:4_000]}
        elif name == "investment_advisor":
            context["price"] = state["evidence"]["price"]
            context["peer_comparison"] = state["evidence"]["peers"]
        elif name == "strategy_manager":
            context["sources"] = state["evidence"]["sources"]
            context["earnings_release_first_paragraph"] = state["evidence"].get("earnings_release_first_paragraph", "")
        payload = {"task": task, "context": context, "expected_output": expected}
        client = desk.gemini_client()
        try:
            output = desk.model_call(client, name.replace("_", " ").title(), task, context, expected, role_text(name))
        except Exception as error:
            record_failure(run_dir, name, error)
            raise
        if name in {"research_analyst", "financial_analyst", "investment_advisor"}:
            output = ensure_substantive_insight(output, name, state["evidence"])
        if output_key == "report":
            sources = state["evidence"]["sources"]
            output = (f"{state['ticker']} — filings: {sources['latest_10k'].get('form', '10-K')} {sources['latest_10k']['accession']}; "
                      f"10-Q {sources['latest_10q']['accession']}; earnings release 8-K "
                      f"{sources['earnings_release']['accession']}\n\n" + output)
        save_node(run_dir, save_name or name, {"input": payload, "output": output})
        return {output_key: output}
    return run


def missing_sections(report: str) -> list[str]:
    """Return required report sections that the Manager did not compile."""
    lower = report.lower()
    return [section for section in SECTION_NAMES if section.lower() not in lower]


def manager_requirements_missing(report: str) -> list[str]:
    """Requirements the Strategy Manager must repair once before verification."""
    missing = missing_sections(report)
    insights = [item.strip().lower() for item in re.findall(r"(?mi)^Insight:\s*(.+)$", report)]
    if len({item for item in insights if item not in {"not provided", "no additional filing-grounded insight is available"}}) < 3:
        missing.append("three Insight lines")
    recommendation = re.search(r"(?ims)^#+ Investment Recommendation\s*$(.*?)(?=^#+\s|\Z)", report)
    body = recommendation.group(1) if recommendation else ""
    if not re.search(r"(?im)^\s*(?:(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:|(?:\*\*)?(?:recommendation|rating)\s*:(?:\*\*)?)\s*(?:\*\*)?(?:buy|hold|sell|insufficient evidence)\b|^\s*\*\*(?:buy|hold|sell|insufficient evidence)\.?\*\*", body):
        missing.append("explicit recommendation rating")
    if len(re.findall(r"[A-Za-z]{2,}", re.sub(r"(?im)^\s*(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:\s*(?:\*\*)?(?:buy|hold|sell|insufficient evidence)\.?\*\*?\s*$", "", body))) < 5:
        missing.append("recommendation rationale")
    return missing


def node_manager(state: TeamState) -> dict[str, Any]:
    """Compile once, then request at most one scoped analyst repair through the graph."""
    result = call_node(
        "strategy_manager", "report",
        "Compile exactly these five sections: " + "; ".join(SECTION_NAMES) +
        ". Preserve one distinct 'Insight:' line from each analyst role. Test each Insight against the supplied first earnings-release paragraph: omit it if it merely repeats that paragraph. Do not express cash flow as a percentage of negative net income; state that this conversion is not meaningful. In Investment Recommendation, begin with **Recommendation: Buy, Hold, Sell, or Insufficient Evidence** and then state an evidence-supported rationale. Use Insufficient Evidence when the record cannot support a directional rating. State a measurable valuation trigger only when the evidence supports one.",
        ["research", "financial", "advisor"], "A five-part report.",
    )(state)
    missing = manager_requirements_missing(result["report"])
    if not missing:
        return result
    section = missing[0]
    owner = {
        "Overview": "research_analyst",
        "Market Positioning and Growth Outlook": "research_analyst",
        "Valuation Insights": "financial_analyst",
        "Future Developments and Strategic Recommendations": "investment_advisor",
        "Investment Recommendation": "investment_advisor",
    }.get(section, "investment_advisor")
    result.update({"retry_role": owner, "retry_section": section})
    return result


def route_after_manager(state: TeamState) -> str:
    """The code, not a model, chooses the one permitted retry edge."""
    return state.get("retry_role", "verifier")


def peer_operating_margin_comparison(report: str, evidence: dict[str, Any]) -> str:
    """Add the saved, code-calculated margin comparison without model invention."""
    target = evidence.get("ratios_calculated_in_code", {}).get("operating_margin", {})
    target_period = evidence.get("annual_numbers", {}).get("revenue", {}).get("period_end")
    rows = []
    if target.get("value") is not None:
        rows.append(f"{evidence.get('ticker', 'Company').upper()}: {float(target['value']) * 100:.2f}% (FY ended {target_period}; operating income / revenue).")
    for ticker, peer in sorted(evidence.get("peers", {}).items()):
        ratio = peer.get("ratios", {}).get("operating_margin", {}) if isinstance(peer, dict) else {}
        period = peer.get("numbers", {}).get("revenue", {}).get("period_end") if isinstance(peer, dict) else None
        if ratio.get("value") is not None and period:
            rows.append(f"{ticker}: {float(ratio['value']) * 100:.2f}% (FY ended {period}; operating income / revenue).")
    if not rows:
        return report
    block = "### Verified peer operating-margin comparison\n" + "\n".join(f"- {row}" for row in rows)
    marker = re.search(r"(?m)^#+ Future Developments and Strategic Recommendations\s*$", report)
    if marker:
        return report[:marker.start()].rstrip() + "\n\n" + block + "\n\n" + report[marker.start():]
    return report.rstrip() + "\n\n" + block + "\n"


def node_peer_comparison(state: TeamState) -> dict[str, Any]:
    return {"report": peer_operating_margin_comparison(state["report"], state["evidence"])}


def enforce_recommendation_policy(report: str, evidence: dict[str, Any]) -> str:
    """Remove unavailable peer-P/E triggers and require a clear rating outcome."""
    peer_pe_available = any(
        isinstance(peer, dict) and peer.get("ratios", {}).get("price_to_annual_diluted_eps", {}).get("value") is not None
        for peer in evidence.get("peers", {}).values()
    )
    if not peer_pe_available:
        report = re.sub(r"(?im)[^\n.]*peer median[^\n.]*\.?", "", report)
    # Historical founding and incorporation years are not investment inputs. If
    # the saved SEC excerpts do not carry them, omit the phrase rather than
    # retaining an otherwise unverifiable narrative date.
    report = re.sub(r"\s+since\s+(?:18|19)\d{2}", "", report, flags=re.I)
    report = re.sub(r"\s+and\s+(?:was\s+)?incorporated[^.]{0,80}?(?:18|19)\d{2}", "", report, flags=re.I)
    # This desk uses a fiscal-year diluted-EPS denominator.  It is not a
    # trailing-twelve-month measure unless separate TTM evidence is saved.
    report = re.sub(r"(?i)\btrailing\s+(?:P/?E|price[- ]earnings)\b", "price-to-annual-diluted-EPS", report)
    report = re.sub(r"(?i)\btrailing\s+diluted\s+EPS\b", "annual diluted EPS", report)
    header = re.search(r"(?m)^#+ Investment Recommendation\s*$", report)
    if header:
        section = report[header.end():]
        explicit = re.search(r"(?im)^\s*(?:(?:\*\*)?(?:recommendation|rating)(?:\*\*)?\s*:|(?:\*\*)?(?:recommendation|rating)\s*:(?:\*\*)?)\s*(?:\*\*)?(?:Buy|Hold|Sell|Insufficient Evidence)\b|^\s*\*\*(?:Buy|Hold|Sell|Insufficient Evidence)\.?\*\*", section)
        if not explicit:
            report = report[:header.end()] + "\n\n**Recommendation:** Insufficient Evidence\n**Rationale:** The saved evidence does not support a complete valuation basis for a Buy, Hold, or Sell rating.\n" + section
    return report


def node_report_policy(state: TeamState) -> dict[str, Any]:
    return {"report": enforce_recommendation_policy(state["report"], state["evidence"])}


def retry_task(role: str, output_key: str):
    def run(state: TeamState) -> dict[str, Any]:
        section = state["retry_section"]
        return call_node(
            role, output_key,
            f"The Manager found the required '{section}' section missing. Return only evidence-supported material that lets the Manager add that section. Do not invent facts.",
            ["research", "financial"] if role == "investment_advisor" else [],
            f"A concise, sourced repair for '{section}'.",
            save_name=f"retry_{role}",
        )(state)
    return run


def number_forms(value: Any) -> set[str]:
    value = float(value)
    forms = {str(value), f"{value:.2f}", f"${value:.2f}", f"${value / 1_000_000_000:.3f} billion", f"${value / 1_000_000_000:.2f} billion"}
    if value < 0:
        absolute = abs(value)
        forms.update({f"-${absolute:.2f}", f"-${absolute:,.0f}", f"-${absolute / 1_000_000_000:.3f} billion", f"-${absolute / 1_000_000_000:.2f} billion"})
    if value.is_integer():
        forms.update({f"{value:,.0f}", f"${value:,.0f}"})
    return forms


def verifier_marks(report: str, evidence: dict[str, Any]) -> list[dict[str, str]]:
    marks: list[dict[str, str]] = []
    labels = {"diluted_eps": ("diluted EPS", "diluted earnings per share"), "revenue": ("revenue", "net sales"),
              "operating_income": ("operating income was", "operating income of"), "net_income": ("net income",)}
    lower = report.lower()
    for key, aliases in labels.items():
        item = evidence.get("annual_numbers", {}).get(key)
        if not item or not any(alias.lower() in lower for alias in aliases):
            continue
        forms = number_forms(item["value"])
        positions = [match.start() for alias in aliases for match in re.finditer(re.escape(alias.lower()), lower)]
        claim_patterns = [
            re.compile(re.escape(alias.lower()) + r"\s*(?:was|is|of|:|=|at|for)?\s*\$?\d[\d,]*(?:\.\d+)?")
            for alias in aliases
        ]
        claimed_positions = [match.start() for pattern in claim_patterns for match in pattern.finditer(lower)]
        # Do not treat a general mention, such as “future net income and cash flow,”
        # as a stated financial claim. A numerical value must follow the claim label.
        if not claimed_positions:
            continue
        windows = [lower[max(0, position - 80):position + 220] for position in claimed_positions]
        correct = any(form.lower() in window for window in windows for form in forms)
        source = f"XBRL `{item['tag']}`, period {item['period_end']}"
        marks.append({"claim": aliases[0], "mark": "Correct" if correct else "Wrong", "correction": "" if correct else f"{item['value']} ({source})"})
    for stated, current, prior in re.findall(r"Revenue growth was ([0-9]+(?:\.[0-9]+)?)%, using revenue of \$([0-9,]+) and \$([0-9,]+)", report, re.I):
        computed = (float(current.replace(",", "")) / float(prior.replace(",", "")) - 1) * 100
        if abs(float(stated) - computed) > 0.05:
            marks.append({"claim": "revenue-growth ratio", "mark": "Wrong", "correction": f"{computed:.2f}% from the quoted inputs"})
    annual_eps = evidence.get("annual_numbers", {}).get("diluted_eps", {}).get("value")
    price = evidence.get("price", {}).get("value")
    if annual_eps and price:
        expected_pe = float(price) / float(annual_eps)
        for claimed in re.findall(r"price[- ]to[- ]annual(?:[- ]diluted)?[- ]eps(?:\s+ratio)?\s*(?:was|is|of|:|=|at)?\s*([0-9]+(?:\.[0-9]+)?)\s*x?", report, re.I):
            mark = "Correct" if abs(float(claimed) - expected_pe) <= 0.05 else "Wrong"
            marks.append({"claim": "price-to-annual-EPS ratio", "mark": mark, "correction": f"{expected_pe:.2f}x = ${float(price):.2f} / ${float(annual_eps):.2f}; saved annual diluted-EPS evidence"})
        for divisor in re.findall(r"price[- ]to[- ]annual(?:[- ]diluted)?[- ]eps.{0,180}?(?:divided by|/)\s*(?:annual\s+(?:diluted\s+)?eps\s*(?:of|\()?\s*)?\$?([0-9]+(?:\.[0-9]+)?)", report, re.I):
            if abs(float(divisor) - float(annual_eps)) > 0.005:
                marks.append({"claim": "annual-EPS formula input", "mark": "Wrong", "correction": f"Use ${float(annual_eps):.2f}; saved annual diluted-EPS evidence"})
    if "operating_margin" not in evidence.get("ratios_calculated_in_code", {}) and re.search(r"operating margin[^\n]{0,80}\d+(?:\.\d+)?%", report, re.I):
        marks.append({"claim": "operating margin", "mark": "Wrong", "correction": "Not available: aligned annual operating income and revenue were not both saved."})
    if not marks:
        marks.append({"claim": "sourced numbers", "mark": "Unsupported", "correction": "No recognizable sourced number was found."})
    return marks


def node_verifier(state: TeamState) -> dict[str, Any]:
    print("verifier")
    run_dir, report, evidence = Path(state["run_dir"]), state["report"], state["evidence"]
    marks = verifier_marks(report, evidence)
    desk.load_env()
    filing_texts = {}
    for path in (run_dir / "filings").glob("*.txt"):
        text = path.read_text(encoding="utf-8")
        # Full filings stay in the run folder for audit. The semantic verifier gets a
        # bounded excerpt so one large filing cannot exhaust the model input quota.
        if len(text) > 4_000:
            excerpt = text[:2_000] + "\n\n[... middle of saved filing omitted for model context ...]\n\n" + text[-2_000:]
        else:
            excerpt = text
        filing_texts[path.name] = excerpt
    client = desk.gemini_client()
    try:
        semantic_check = desk.model_call(
            client, "Verifier",
            "Check cited factual claims only. Do not assess the Investment Recommendation thesis. "
            "Treat a number as Correct when it agrees after ordinary display rounding (for example, 10.1% versus 10.128%, or 3.85% versus 3.8545%). "
            "A price claim is supported when it matches saved_facts.price value and date, and its source is saved_facts.price source; a price is not expected to appear in an SEC filing. "
            "Do not invent a different number or source; quote the supplied source when marking Wrong or Unsupported.",
            {"compiled_report": report, "saved_facts": evidence, "saved_filing_texts": filing_texts},
            "A Markdown table that marks every sourced numeric claim Correct, Wrong, or Unsupported, with a correction and source for each Wrong or Unsupported claim.", role_text("verifier"))
    except Exception as error:
        record_failure(run_dir, "verifier", error)
        raise
    rows = "\n".join(f"| {m['claim']} | {m['mark']} | {m['correction'] or '—'} |" for m in marks)
    first, *rest = report.splitlines()
    verified = "\n".join([first, "", "## Code verifier marks", "| Claim | Mark | Correction and source |", "|---|---|---|", rows, "", "## Model semantic marks", semantic_check, "", *rest])
    (run_dir / "verified_report.md").write_text(verified, encoding="utf-8")
    save_node(run_dir, "verifier", {"input": {"report": report, "facts": evidence.get("annual_numbers", {})}, "output": {"code_marks": marks, "semantic_check": semantic_check}})
    return {"verified_report": verified}


def build_graph():
    graph = StateGraph(TeamState)
    graph.add_node("steps", node_steps)
    graph.add_node("research_analyst", call_node("research_analyst", "research", "Write the research section from supplied filing evidence.", [], "A sourced Markdown research section."))
    graph.add_node("financial_analyst", call_node("financial_analyst", "financial", "Analyze supplied facts and code ratios only.", [], "A sourced Markdown financial section."))
    graph.add_node("investment_advisor", call_node("investment_advisor", "advisor", "Write the thesis using the two analyst outputs only.", ["research", "financial"], "A Markdown investment view."))
    graph.add_node("strategy_manager", node_manager)
    graph.add_node("retry_research", retry_task("research_analyst", "research"))
    graph.add_node("retry_financial", retry_task("financial_analyst", "financial"))
    graph.add_node("retry_advisor", retry_task("investment_advisor", "advisor"))
    graph.add_node("strategy_manager_retry", call_node("strategy_manager", "report", "Compile exactly these five sections: " + "; ".join(SECTION_NAMES) + ". This is the one allowed repair pass. Preserve three distinct Insight: lines, each tested against the supplied first earnings-release paragraph, and state a measurable valuation trigger in the recommendation. Do not request another retry.", ["research", "financial", "advisor"], "A complete five-part report.", save_name="strategy_manager_retry"))
    graph.add_node("peer_comparison", node_peer_comparison)
    graph.add_node("report_policy", node_report_policy)
    graph.add_node("verifier", node_verifier)
    graph.add_edge(START, "steps"); graph.add_edge("steps", "research_analyst"); graph.add_edge("research_analyst", "financial_analyst")
    graph.add_edge("financial_analyst", "investment_advisor"); graph.add_edge("investment_advisor", "strategy_manager")
    graph.add_conditional_edges("strategy_manager", route_after_manager, {"research_analyst": "retry_research", "financial_analyst": "retry_financial", "investment_advisor": "retry_advisor", "verifier": "peer_comparison"})
    graph.add_edge("retry_research", "strategy_manager_retry"); graph.add_edge("retry_financial", "strategy_manager_retry"); graph.add_edge("retry_advisor", "strategy_manager_retry")
    graph.add_edge("strategy_manager_retry", "peer_comparison"); graph.add_edge("peer_comparison", "report_policy"); graph.add_edge("report_policy", "verifier"); graph.add_edge("verifier", END)
    return graph.compile()


def resume_workflow(run_dir: Path) -> Path:
    """Continue only the missing agent stages from validated saved evidence."""
    evidence = saved_evidence_for_resume(run_dir)
    ticker = evidence["ticker"].upper()
    state: TeamState = {"run_dir": str(run_dir), "ticker": ticker, "evidence": evidence}
    print(f"Resume validated evidence for {ticker}.", flush=True)

    for name, key, task, context_keys, expected in (
        ("research_analyst", "research", "Write the research section from supplied filing evidence.", [], "A sourced Markdown research section."),
        ("financial_analyst", "financial", "Analyze supplied facts and code ratios only.", [], "A sourced Markdown financial section."),
    ):
        cached = reusable_node(run_dir, name, evidence)
        if cached is not None:
            print(f"Resume: reusing validated {name.replace('_', ' ')} output.", flush=True)
            state[key] = cached
        else:
            state.update(call_node(name, key, task, context_keys, expected)(state))

    cached_advisor = reusable_node(run_dir, "investment_advisor", evidence)
    if cached_advisor is not None:
        advisor_node = json.loads((run_dir / "nodes" / "investment_advisor.json").read_text(encoding="utf-8"))
        context = advisor_node.get("input", {}).get("context", {})
        if context.get("research") == state["research"] and context.get("financial") == state["financial"]:
            print("Resume: reusing validated investment advisor output.", flush=True)
            state["advisor"] = cached_advisor
    if "advisor" not in state:
        state.update(call_node("investment_advisor", "advisor", "Write the thesis using the two analyst outputs only.", ["research", "financial"], "A Markdown investment view.")(state))

    report_path = run_dir / "report.md"
    if report_path.is_file() and reusable_node(run_dir, "strategy_manager", evidence) is not None:
        state["report"] = report_path.read_text(encoding="utf-8")
        print("Resume: reusing saved manager report; re-running verification.", flush=True)
    else:
        state.update(node_manager(state))
        if state.get("retry_role"):
            retry_role = state["retry_role"]
            output_key = {"research_analyst": "research", "financial_analyst": "financial", "investment_advisor": "advisor"}[retry_role]
            state.update(retry_task(retry_role, output_key)(state))
            state.update(call_node(
                "strategy_manager", "report", "Compile exactly these five sections: " + "; ".join(SECTION_NAMES) +
                ". This is the one allowed repair pass. Preserve three distinct Insight: lines, each tested against the supplied first earnings-release paragraph, and state a measurable valuation trigger in the recommendation. Do not request another retry.",
                ["research", "financial", "advisor"], "A complete five-part report.", save_name="strategy_manager_retry")(state))
        state.update(node_peer_comparison(state))
        state.update(node_report_policy(state))
        report_path.write_text(state["report"], encoding="utf-8")

    # A resume always re-runs the semantic verifier.  It never treats a saved
    # partial report as verified merely because upstream node files exist.
    state.update(node_verifier(state))
    report_path.write_text(state["report"], encoding="utf-8")
    (run_dir / "failure.json").unlink(missing_ok=True)
    print(run_dir / "verified_report.md")
    return run_dir / "verified_report.md"


def repair_report_for_external_hook(run_dir: Path, hook_error: str) -> Path:
    """Regenerate a rejected manager report from saved evidence once.

    The final-report hook is intentionally stricter than the semantic model
    verifier.  A failed hook must therefore lead to a bounded, source-limited
    repair, not to a weaker hook or to an edited numeric claim.  This function
    is used only after the normal report has already been generated.
    """
    evidence = saved_evidence_for_resume(run_dir)
    report_path = run_dir / "report.md"
    if not report_path.is_file():
        raise RuntimeError("Final-report repair requires the saved manager report.")
    original = report_path.read_text(encoding="utf-8")
    allowed = {
        "sources": evidence.get("sources", {}),
        "annual_numbers": evidence.get("annual_numbers", {}),
        "ratios_calculated_in_code": evidence.get("ratios_calculated_in_code", {}),
        "price": evidence.get("price", {}),
        "earnings_release_excerpt": str(evidence.get("earnings_release_excerpt", ""))[:6_000],
        "business_and_mda_excerpt": str(evidence.get("business_and_mda_excerpt", ""))[:3_000],
    }
    task = (
        "Regenerate the complete five-section manager report after a strict numeric-evidence hook rejected it. "
        "Use only the supplied saved evidence. Do not retain a number merely because it appears in the prior report. "
        "For a derived amount, either show its explicit arithmetic using supported inputs or omit the derived total. "
        "Do not change the deterministic valuation decision; do not invent facts, guidance, peer data, or a rating. "
        "Return exactly these five sections: " + "; ".join(SECTION_NAMES) + "."
    )
    context = {
        "strict_hook_failure": hook_error,
        "prior_manager_report": original,
        "verified_evidence": allowed,
    }
    try:
        repaired = desk.model_call(
            desk.gemini_client(), "Strategy Manager Hook Repair", task, context,
            "A complete five-section Markdown report containing only supported claims.", role_text("strategy_manager"),
        )
    except Exception as error:
        record_failure(run_dir, "final_report_hook_repair", error)
        raise
    missing = manager_requirements_missing(repaired)
    if missing:
        raise RuntimeError("Final-report repair omitted required content: " + ", ".join(missing))
    sources = evidence["sources"]
    repaired = (
        f"{evidence['ticker'].upper()} — filings: {sources['latest_10k'].get('form', '10-K')} {sources['latest_10k']['accession']}; "
        f"10-Q {sources['latest_10q']['accession']}; earnings release 8-K {sources['earnings_release']['accession']}\n\n"
        + repaired
    )
    repaired = peer_operating_margin_comparison(repaired, evidence)
    repaired = enforce_recommendation_policy(repaired, evidence)
    verified = node_verifier({"run_dir": str(run_dir), "report": repaired, "evidence": evidence})["verified_report"]
    report_path.write_text(repaired, encoding="utf-8")
    (run_dir / "verified_report.md").write_text(verified, encoding="utf-8")
    save_node(run_dir, "strategy_manager_hook_repair", {
        "input": {"hook_error": hook_error, "task": task},
        "output": repaired,
    })
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ticker", nargs="?")
    parser.add_argument("--peers")
    parser.add_argument("--price", type=float)
    parser.add_argument("--price-date")
    parser.add_argument("--price-source")
    parser.add_argument("--market-file", type=Path)
    parser.add_argument("--company-name")
    parser.add_argument("--earnings-release-url")
    parser.add_argument("--sec-acceptance-time")
    parser.add_argument("--resume", type=Path, metavar="RUN", help="Resume a validated saved run without repeating SEC collection.")
    parser.add_argument("--verify-only", type=Path)
    parser.add_argument("--seed-eps-error", type=Path, metavar="RUN", help="Copy RUN, raise diluted EPS by $1, then verify the copy.")
    parser.add_argument("--invented-growth-error", type=Path, metavar="RUN", help="Copy RUN, add a growth claim four points too high, then verify the copy.")
    args = parser.parse_args()
    if args.resume:
        try:
            resume_workflow(args.resume.resolve())
        except Exception as error:
            run_dir = args.resume.resolve()
            if run_dir.is_dir():
                record_failure(run_dir, "resume", error)
            print(f"RESEARCH_FAILED: {str(error)}", flush=True)
            raise SystemExit(1) from None
        return
    if args.verify_only:
        folder = args.verify_only
        report = (folder / "report.md").read_text(encoding="utf-8")
        evidence = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
        node_verifier({"run_dir": str(folder), "report": report, "evidence": evidence})
        print(folder / "verified_report.md")
        return
    if args.seed_eps_error:
        original = args.seed_eps_error
        evidence = json.loads((original / "evidence.json").read_text(encoding="utf-8"))
        report = (original / "report.md").read_text(encoding="utf-8")
        matches = re.findall(r"\$([0-9]+(?:\.[0-9]{2})?)\s+per diluted share", evidence.get("earnings_release_excerpt", ""), re.I)
        eps = max(map(float, matches)) if matches else evidence.get("annual_numbers", {}).get("diluted_eps", {}).get("value")
        if eps is None:
            raise RuntimeError("Saved evidence did not contain a diluted-EPS figure to seed.")
        eps = float(eps)
        seeded = original.parent / f"{original.name}-seeded-eps-error-{datetime.now(timezone.utc).strftime('%H%M%S')}"
        if seeded.exists():
            raise SystemExit(f"Seeded run already exists: {seeded}")
        shutil.copytree(original, seeded, ignore=shutil.ignore_patterns("verified_report.md"))
        report_path = seeded / "report.md"
        changed = report.replace(f"${eps:.2f}", f"${eps + 1:.2f}")
        changed = changed.replace(f"/ {eps:.2f}", f"/ {eps + 1:.2f}")
        if changed == report:
            raise RuntimeError("The report did not contain the current diluted-EPS figure to seed.")
        report_path.write_text(changed, encoding="utf-8")
        node_verifier({"run_dir": str(seeded), "report": changed, "evidence": evidence})
        print(seeded / "verified_report.md")
        return
    if args.invented_growth_error:
        original = args.invented_growth_error
        evidence = json.loads((original / "evidence.json").read_text(encoding="utf-8"))
        revenue = float(evidence["annual_numbers"]["revenue"]["value"])
        prior = float(evidence["revenue_history"][1]["val"])
        true_growth = (revenue / prior - 1) * 100
        seeded = original.parent / f"{original.name}-invented-growth-error-{datetime.now(timezone.utc).strftime('%H%M%S')}"
        shutil.copytree(original, seeded, ignore=shutil.ignore_patterns("verified_report.md"))
        report_path = seeded / "report.md"
        report = report_path.read_text(encoding="utf-8")
        report += f"\n\nInvented test claim: Revenue growth was {true_growth + 4:.2f}%, using revenue of ${revenue:,.0f} and ${prior:,.0f}.\n"
        report_path.write_text(report, encoding="utf-8")
        node_verifier({"run_dir": str(seeded), "report": report, "evidence": evidence})
        print(seeded / "verified_report.md")
        return
    if not args.ticker:
        raise SystemExit("Provide a ticker.")
    if not args.market_file and any((args.price is not None, args.price_date, args.price_source)) and (args.price is None or not args.price_date or not args.price_source):
        raise SystemExit("Provide --price, --price-date, and --price-source together.")
    # Reuse the audited seven code steps to collect and save SEC evidence.  This is
    # evidence collection, not an outage fallback: the LangGraph below is the only
    # workflow that creates the research report.
    desk.load_env()
    before = set(RUNS.glob(f"{args.ticker.lower()}-*"))
    command = [sys.executable, str(ROOT / "desk.py"), args.ticker, "--evidence-only"]
    if args.company_name: command += ["--company-name", args.company_name]
    if args.peers: command += ["--peers", args.peers]
    if args.market_file:
        command += ["--market-file", str(args.market_file)]
    else:
        if args.price is not None: command += ["--price", str(args.price), "--price-date", args.price_date, "--price-source", args.price_source]
    if args.earnings_release_url: command += ["--earnings-release-url", args.earnings_release_url]
    if args.sec_acceptance_time: command += ["--sec-acceptance-time", args.sec_acceptance_time]
    subprocess.run(command,
                   check=True, cwd=ROOT)
    created = sorted(set(RUNS.glob(f"{args.ticker.lower()}-*")) - before)
    if len(created) != 1:
        raise RuntimeError("The evidence steps did not create exactly one run folder.")
    run_dir = created[0]
    evidence = json.loads((run_dir / "evidence.json").read_text(encoding="utf-8"))
    try:
        result = build_graph().invoke({"run_dir": str(run_dir), "ticker": args.ticker.upper(), "evidence": evidence})
        (run_dir / "report.md").write_text(result["report"], encoding="utf-8")
        print(run_dir / "verified_report.md")
    except Exception as error:
        # Individual model nodes have already logged the stage.  This catch
        # prevents a raw Python traceback from reaching the live website.
        if not (run_dir / "failure.json").exists():
            record_failure(run_dir, "agent_team", error)
        print(f"RESEARCH_FAILED: {str(error)}", flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
