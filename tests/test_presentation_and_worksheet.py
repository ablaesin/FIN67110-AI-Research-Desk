"""Regression tests for presentation evidence and worksheet-only calculations."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lab05_page
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))
import worksheet
import worksheet_hook


def annual(value: float, tag: str) -> dict:
    return {"value": value, "tag": tag, "period_end": "2025-12-31", "form": "10-K", "accession": "0000000000-26-000001"}


class PresentationAndWorksheetTests(unittest.TestCase):

    def test_fractional_weighted_average_shares_are_rendered_and_verified_exactly(self) -> None:
        """A valid XBRL share count must not be rounded into a hook failure."""
        import worksheet
        self.assertEqual(worksheet.shares_text(716.4), "716.4 shares")
    def test_metrics_use_verified_current_evidence_schema(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "ko-test"
            run.mkdir()
            (run / "evidence.json").write_text(json.dumps({
                "ticker": "KO", "price": {"value": 92.70, "date": "2026-10-26"},
                "annual_numbers": {"revenue": annual(47_941_000_000, "Revenues")},
                "ratios_calculated_in_code": {"operating_margin": {"value": 0.287061}},
            }), encoding="utf-8")
            cards = lab05_page.metrics(run)
        self.assertIn("$92.70", cards)
        self.assertIn("2026-10-26", cards)
        self.assertIn("$47.94B", cards)
        self.assertIn("FY ended 2025-12-31", cards)
        self.assertIn("28.71%", cards)

    def test_automatic_timestamp_has_a_distinct_override_flag(self) -> None:
        markup = lab05_page.home()
        self.assertIn('name="sec_acceptance_is_override" value="0"', markup)
        self.assertIn("SEC filing acceptance timestamp; automatically retrieved.", markup)
        self.assertIn("Manual timestamp override; this value will be used for the run.", markup)

    def test_theme_specific_spotify_player_uses_official_sources_and_stays_outside_shell(self) -> None:
        markup = lab05_page.page(lab05_page.home()).decode("utf-8")
        self.assertIn("spotify:album:7EisdwWcodpmHxgpGVE5Pg", markup)
        self.assertIn("spotify:track:5eb1m81iiNRiGP79xYVsno", markup)
        self.assertIn("Nicholas Britell · Succession (Main Title Theme)", markup)
        self.assertIn('id="spotify-toggle"', markup)
        self.assertIn('id="spotify-expand"', markup)
        self.assertIn('id="spotify-player" class="spotify-card" open', markup)
        self.assertIn("player-expanded", markup)
        self.assertIn("panel.classList.toggle('player-expanded')", markup)
        self.assertIn("controller.setVolume(.22)", markup)
        self.assertIn("pause(state.controllers[prior])", markup)
        self.assertIn("if(theme)select(theme.dataset.mode,true)", markup)
        self.assertNotIn("if(theme)setTimeout(()=>select(theme.dataset.mode,true),0)", markup)
        self.assertIn("Press Play to start the selected soundtrack.", markup)
        self.assertNotIn("tryPlay('initial')", markup)
        self.assertIn("Paused by you. Research updates will not restart it.", markup)
        self.assertIn("zheng-alt.jpg", markup)
        self.assertIn("portrait-completion", markup)
        self.assertIn("aside .professor .polaroid img", markup)
        self.assertIn(".photo.professor .portrait-alt", markup)
        self.assertIn("zheng-alt-portrait", markup)
        self.assertGreater(markup.index('id="spotify-player"'), markup.index('</main>'))
        self.assertIn("shell().innerHTML=next.innerHTML", markup)
        self.assertIn("function wireTabs()", markup)

    def test_result_tabs_have_matching_panes_and_rewire_after_a_live_swap(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "test-run"
            run.mkdir()
            (run / "evidence.json").write_text(json.dumps({"ticker": "TEST"}), encoding="utf-8")
            for name in ("final_report.md", "worksheet.md", "nodes/research_analyst.json", "nodes/financial_analyst.json", "nodes/investment_advisor.json", "nodes/strategy_manager.json", "nodes/verifier.json"):
                path = run / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Investment Recommendation\n**Hold**. Evidence supports a measured view.\n" if name.endswith(".md") else "{}", encoding="utf-8")
            markup = lab05_page.runview(run)
        buttons = __import__("re").findall(r'<button(?: class="active")? data-tab="([^"]+)">', markup)
        self.assertEqual(len(buttons), 9)
        for ident in buttons:
            self.assertIn(f'id="{ident}" class="pane', markup)
        page = lab05_page.page(markup).decode("utf-8")
        self.assertIn("function wireTabs()", page)
        self.assertIn("wireTheme();wireTabs();stageJob()", page)

    def test_overview_labels_unavailable_free_cash_flow_as_missing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "test-run"
            run.mkdir()
            (run / "evidence.json").write_text(json.dumps({"ticker": "TEST", "ratios_calculated_in_code": {}}), encoding="utf-8")
            markup = lab05_page.overview(run, None)
        self.assertIn("Free cash flow is unavailable because aligned annual cash from operations and capital expenditures are required.", markup)

    def test_worksheet_hook_accepts_a_negative_computed_owner_cash_flow(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            (run / "evidence.json").write_text(json.dumps({
                "worksheet_calculations": {"owner_cash_flow": -12.5},
            }), encoding="utf-8")
            output = run / "worksheet.md"
            output.write_text(
                "owner cash flow: -$12.50 = $10.00 + $5.00 - $27.50; "
                "[computed: after_tax_operating_income + annual_numbers.depreciation_and_amortization - annual_numbers.capital_expenditures]\n",
                encoding="utf-8",
            )
            worksheet_hook.verify(output)

    def test_report_recommendation_reads_existing_rating_and_rationale(self) -> None:
        report = """# Investment Recommendation
**Recommendation:** Buy
**Investment Thesis:** Growth and margins support the positive rating.

## Worksheet view
"""
        self.assertEqual(lab05_page.report_recommendation(report), {
            "rating": "Buy", "rationale": "Growth and margins support the positive rating.",
        })

    def test_report_recommendation_reads_plain_heading_style_and_never_infers(self) -> None:
        hold = """### Investment Recommendation
**Hold**. The saved report balances margins and valuation.

## Worksheet valuation reconciliation
"""
        self.assertEqual(lab05_page.report_recommendation(hold), {
            "rating": "Hold", "rationale": "The saved report balances margins and valuation.",
        })
        self.assertIsNone(lab05_page.report_recommendation("# Investment Recommendation\nNo rating is stated.\n"))

    def test_report_recommendation_reads_bold_colon_and_bold_dotted_formats(self) -> None:
        bold_colon = "# Investment Recommendation\n**Recommendation: Hold**\n**Rationale:** Cash flow supports the rating, but valuation risk remains.\n"
        dotted = "# Investment Recommendation\n**Hold.** Evidence is insufficient for a Buy or Sell rating.\n"
        self.assertEqual(lab05_page.report_recommendation(bold_colon), {
            "rating": "Hold", "rationale": "Cash flow supports the rating, but valuation risk remains.",
        })
        self.assertEqual(lab05_page.report_recommendation(dotted), {
            "rating": "Hold", "rationale": "Evidence is insufficient for a Buy or Sell rating.",
        })

    def test_overview_uses_neutral_insufficient_evidence_only_when_reported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "test-run"
            run.mkdir()
            (run / "evidence.json").write_text(json.dumps({"ticker": "TEST"}), encoding="utf-8")
            (run / "final_report.md").write_text(
                "# Investment Recommendation\n**Rating:** Insufficient Evidence\n**Rationale:** Required inputs are missing.\n",
                encoding="utf-8",
            )
            markup = lab05_page.overview(run, None)
        self.assertIn('recommendationCard neutral', markup)
        self.assertIn('recommendationBadge">Insufficient Evidence', markup)
        self.assertIn('Required inputs are missing.', markup)

    def test_overview_shows_not_stated_without_defaulting_to_hold(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "test-run"
            run.mkdir()
            (run / "evidence.json").write_text(json.dumps({"ticker": "TEST"}), encoding="utf-8")
            (run / "final_report.md").write_text("# Investment Recommendation\nNo rating is stated.\n", encoding="utf-8")
            markup = lab05_page.overview(run, None)
        self.assertIn("Not stated", markup)
        self.assertIn("No explicit Buy, Hold, Sell, or Insufficient Evidence recommendation", markup)
        self.assertNotIn('recommendationBadge">Hold', markup)

    def test_owner_cash_flow_uses_tax_effected_operating_income_and_shares(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            evidence = {
                "ticker": "ZZZZ", "price": {"value": 10.0, "date": "2026-01-02", "source": "test"},
                "annual_numbers": {
                    "operating_income": annual(1_000, "OperatingIncomeLoss"),
                    "income_tax_expense": annual(200, "IncomeTaxExpenseBenefit"),
                    "income_before_income_taxes": annual(1_000, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"),
                    "depreciation_and_amortization": annual(100, "DepreciationDepletionAndAmortization"),
                    "capital_expenditures": annual(300, "PaymentsToAcquirePropertyPlantAndEquipment"),
                    "diluted_weighted_average_shares": annual(100, "WeightedAverageNumberOfDilutedSharesOutstanding"),
                }, "peers": {}, "earnings_release_timestamp": {},
            }
            (run / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
            output = worksheet.build(run, no_model=True)
            saved = json.loads((run / "evidence.json").read_text(encoding="utf-8"))
            text = output.read_text(encoding="utf-8")
            self.assertEqual(saved["worksheet_calculations"]["after_tax_operating_income"], 800.0)
            self.assertEqual(saved["worksheet_calculations"]["owner_cash_flow"], 600.0)
            self.assertIn("100 shares", text)
            self.assertNotIn("diluted weighted-average shares: $100", text)
            self.assertIn("owner cash flow: $600", text)
            worksheet_hook.verify(output)

    def test_unaligned_tax_facts_do_not_create_owner_cash_flow(self) -> None:
        operating = annual(1_000, "OperatingIncomeLoss")
        tax = annual(200, "IncomeTaxExpenseBenefit")
        pre_tax = annual(1_000, "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest")
        pre_tax["accession"] = "0000000000-25-000001"
        self.assertFalse(worksheet.same_annual_filing(operating, tax, pre_tax))


if __name__ == "__main__":
    unittest.main()
