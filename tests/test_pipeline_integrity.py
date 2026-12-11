"""Regression tests for aligned annual evidence and report safeguards."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent_team
import desk
import one_desk
import peer_selection
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))
import report_hook


def fact(value: float, end: str, filed: str, tag: str) -> dict:
    return {"val": value, "end": end, "filed": filed, "form": "10-K", "fp": "FY", "accn": "0000000000-00-000001", "tag": tag}


class PipelineIntegrityTests(unittest.TestCase):
    def test_ticker_resolution_uses_unique_sec_historical_match_when_current_record_has_no_annual_history(self) -> None:
        current = {"0": {"ticker": "XOM", "cik_str": 2115436, "title": "Successor Holdings"}}
        with patch.object(desk, "get_json", return_value=current), \
             patch.object(desk, "_has_annual_baseline", return_value=False), \
             patch.object(desk, "historical_ticker_candidates", return_value=[("0000034088", "EXXON MOBIL CORP (XOM)")]):
            self.assertEqual(desk.resolve_ticker(object(), "XOM"), ("0000034088", "EXXON MOBIL CORP (XOM)"))

    def test_ticker_resolution_refuses_ambiguous_historical_identity(self) -> None:
        current = {"0": {"ticker": "TEST", "cik_str": 1, "title": "Current Issuer"}}
        with patch.object(desk, "get_json", return_value=current), \
             patch.object(desk, "_has_annual_baseline", return_value=False), \
             patch.object(desk, "historical_ticker_candidates", return_value=[("0000000002", "A (TEST)"), ("0000000003", "B (TEST)")]):
            with self.assertRaisesRegex(SystemExit, "more than one historical issuer"):
                desk.resolve_ticker(object(), "TEST")

    def test_annual_numbers_do_not_mix_fiscal_periods(self) -> None:
        facts = {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [fact(200, "2025-12-31", "2026-02-01", "Revenues")]}},
            "OperatingIncomeLoss": {"units": {"USD": [fact(50, "2024-12-31", "2025-02-01", "OperatingIncomeLoss")]}}},}}
        numbers = desk.annual_numbers(facts, as_of="2026-03-01")
        self.assertEqual(numbers["revenue"]["period_end"], "2025-12-31")
        self.assertNotIn("operating_income", numbers)
        self.assertNotIn("operating_margin", desk.calculated_ratios(numbers))

    def test_standard_productive_asset_capex_supports_aligned_free_cash_flow(self) -> None:
        facts = {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [fact(1_000, "2025-12-31", "2026-02-01", "Revenues")] }},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [fact(200, "2025-12-31", "2026-02-01", "NetCashProvidedByUsedInOperatingActivities")] }},
            "PaymentsToAcquireProductiveAssets": {"units": {"USD": [fact(50, "2025-12-31", "2026-02-01", "PaymentsToAcquireProductiveAssets")] }},
        }}}
        numbers = desk.annual_numbers(facts, as_of="2026-03-01")
        self.assertEqual(numbers["capital_expenditures"]["tag"], "PaymentsToAcquireProductiveAssets")
        ratios = desk.calculated_ratios(numbers)
        self.assertEqual(ratios["free_cash_flow"]["value"], 150.0)
        self.assertEqual(ratios["capital_expenditures_as_percent_of_operating_cash_flow"]["value"], .25)

    def test_as_of_date_excludes_later_annual_filing(self) -> None:
        facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            fact(100, "2025-08-31", "2025-10-01", "Revenues"),
            fact(120, "2026-08-30", "2026-10-07", "Revenues"),
        ]}}}}}
        numbers = desk.annual_numbers(facts, as_of="2026-09-24")
        self.assertEqual(numbers["revenue"]["value"], 100)
        self.assertEqual(numbers["revenue"]["period_end"], "2025-08-31")

    def test_industry_peer_selection_uses_sic_group_not_ticker_exception(self) -> None:
        peers, rationale = peer_selection.select("UNKNOWN", "3523")
        self.assertEqual(peers, ["AGCO", "CAT", "CNH"])
        self.assertIn("industry", rationale["method"])
        self.assertIn("SEC SIC 3523", rationale["industry_evidence"])

    def test_pe_verifier_does_not_parse_an_unrelated_division(self) -> None:
        evidence = {"annual_numbers": {"diluted_eps": {"value": 18.50, "tag": "EarningsPerShareDiluted", "period_end": "2025-11-02"}},
                    "price": {"value": 613.76}, "earnings_release_excerpt": "$20.76 per diluted share",
                    "ratios_calculated_in_code": {"price_to_annual_diluted_eps": {"value": 33.176216}}}
        report = "Peer P/E comparison is not provided. Free cash flow was $6,099 / $5,027. Price-to-annual-diluted-EPS ratio is 33.18x, divided by annual diluted EPS $18.50."
        marks = agent_team.verifier_marks(report, evidence)
        self.assertFalse(any(mark["claim"] == "annual-EPS formula input" and mark["mark"] == "Wrong" for mark in marks))
        self.assertFalse(any(mark["claim"] == "diluted EPS" and mark["mark"] == "Wrong" for mark in marks))

    def test_report_policy_removes_unavailable_peer_median_trigger_and_requires_rating(self) -> None:
        evidence = {"peers": {}}
        report = "# Investment Recommendation\nThe view changes if the P/E falls to the peer median or below."
        result = agent_team.enforce_recommendation_policy(report, evidence)
        self.assertNotIn("peer median", result.lower())
        self.assertIn("**Recommendation:** Insufficient Evidence", result)
        self.assertIn("**Rationale:**", result)

    def test_report_hook_refuses_misaligned_saved_ratio(self) -> None:
        evidence = {"annual_numbers": {"revenue": {"period_end": "2025-12-31"}, "operating_income": {"period_end": "2024-12-31"}},
                    "ratios_calculated_in_code": {"operating_margin": {"value": 0.2}}, "peers": {}}
        with self.assertRaisesRegex(SystemExit, "unaligned annual periods"):
            report_hook.verify_ratio_alignment(evidence)

    def test_report_hook_requires_an_explicit_rating_and_rationale(self) -> None:
        with self.assertRaisesRegex(SystemExit, "explicit Buy"):
            report_hook.verify_recommendation("# Investment Recommendation\nThe evidence is mixed.\n")
        with self.assertRaisesRegex(SystemExit, "supporting rationale"):
            report_hook.verify_recommendation("# Investment Recommendation\n**Hold**\n")
        report_hook.verify_recommendation(
            "# Investment Recommendation\n**Recommendation:** Insufficient Evidence\n"
            "**Rationale:** Annual capital-expenditure evidence is absent, so valuation is incomplete.\n"
        )

    def test_client_report_formatter_puts_decision_first_and_keeps_tags_in_appendix(self) -> None:
        evidence = {
            "annual_numbers": {
                "net_income": {"value": 100.0},
            },
            "ratios_calculated_in_code": {
                "annual_revenue_growth": {"value": .16},
                "operating_margin": {"value": .11},
                "debt_to_equity": {"value": .4},
                "free_cash_flow": {"value": 90.0},
            },
        }
        verified = (
            "TEST — filings: 10-K 0000000000-00-000001\n\n"
            "## Code verifier marks\n| Claim | Mark |\n| --- | --- |\n| revenue | Correct |\n\n"
            "# Overview\nAnnual revenue grew 16% (tag: `Revenues`).\n\n"
            "# Investment Recommendation\n**Recommendation:** Buy\n"
            "**Rationale:** The base value is above market price on saved evidence.\n"
            "**Valuation reconciliation:** completed valuation.\n"
        )
        client, appendix = one_desk._split_client_report(
            verified, evidence, "Worksheet remains a benchmark.", "## Company-specific valuation\nCompleted valuation.")
        self.assertTrue(client.startswith("# Investment Recommendation"))
        self.assertIn("| Criterion | Score | Key financial number | One-line reasoning |", client)
        self.assertIn("| Revenue growth | 5/5 | 16.00%", client)
        self.assertNotIn("tag:", client.lower())
        self.assertIn("## Evidence appendix", appendix)
        self.assertIn("tag: `Revenues`", appendix)

    def test_completed_material_downside_can_support_a_reviewed_sell(self) -> None:
        evidence = {"price": {"value": 100.0}, "worksheet_calculations": {"low_case_per_share": 40.0, "middle_case_per_share": 60.0}}
        report = "## Investment Recommendation\n\n**Recommendation: Hold**\n**Rationale:** Profitability is strong.\n"
        review = ("**Recommendation:** Sell\n**Rationale:** The completed valuation cases are below the saved market price; "
                  "the supplied XBRL financial record supports a completed review.\n"
                  "**Valuation reconciliation:** Market price is $100.00; low-case valuation is $40.00; middle-case valuation is $60.00.")
        result = one_desk.reconcile_recommendation_with_worksheet(report, evidence, review)
        self.assertIn("**Recommendation:** Sell", result)
        self.assertIn("**Model-drafted rating:** Hold", result)
        self.assertNotIn("**Recommendation: Hold**", result)
        self.assertIn("Market price: $100.00. Low-case valuation: $40.00. Middle-case valuation: $60.00.", result)
        self.assertIn("material downside evidence", result)
        report_hook.verify_worksheet_valuation_reconciliation(result, evidence)

    def test_completed_material_upside_does_not_automatically_assign_buy(self) -> None:
        evidence = {"price": {"value": 100.0}, "worksheet_calculations": {"low_case_per_share": 160.0, "middle_case_per_share": 180.0}}
        report = "## Investment Recommendation\n\n**Recommendation: Hold**\n**Rationale:** Profitability is strong.\n"
        review = ("**Recommendation:** Hold\n**Rationale:** Countervailing evidence in the SEC filing supports the stated operating risk.\n"
                  "**Valuation reconciliation:** Market price is $100.00; low-case valuation is $160.00; middle-case valuation is $180.00.")
        result = one_desk.reconcile_recommendation_with_worksheet(report, evidence, review)
        self.assertIn("**Recommendation:** Hold", result)
        self.assertNotIn("**Recommendation:** Buy", result)
        report_hook.verify_worksheet_valuation_reconciliation(result, evidence)

    def test_missing_valuation_is_disclosed_without_replacing_the_rating(self) -> None:
        evidence = {"price": {"value": 100.0}, "worksheet_calculations": {}}
        report = "## Investment Recommendation\n\n**Recommendation: Hold**\n**Rationale:** Filing evidence supports the operating view.\n"
        result = one_desk.reconcile_recommendation_with_worksheet(report, evidence, None)
        self.assertIn("completed low- and middle-case owner-cash-flow valuation is not available", result)
        self.assertNotIn("**Recommendation:** Insufficient Evidence", result)

    def test_report_hook_refuses_insufficient_evidence_when_completed_valuation_exists(self) -> None:
        evidence = {"price": {"value": 100.0}, "worksheet_calculations": {"low_case_per_share": 40.0, "middle_case_per_share": 60.0}}
        report = ("## Investment Recommendation\n**Recommendation:** Insufficient Evidence\n"
                  "**Rationale:** The broader evidence is mixed.\n"
                  "### Worksheet valuation reconciliation\nMarket price: $100.00. Low-case valuation: $40.00. Middle-case valuation: $60.00. "
                  "Both valuation cases are below the market price. The 20% materiality threshold is applied symmetrically to upside and downside.\n")
        with self.assertRaisesRegex(SystemExit, "completed market price"):
            report_hook.verify_worksheet_valuation_reconciliation(report, evidence)

    def test_report_hook_accepts_explicitly_decreased_filing_percentage_as_negative(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            (run / "evidence.json").write_text(json.dumps({
                "earnings_release_excerpt": "Devices and Consumer revenue decreased 3%.",
            }), encoding="utf-8")
            supported = report_hook.support_values(run)
        self.assertTrue(any(abs(value + 0.03) < 0.0001 for value in supported))

    def test_report_hook_reads_a_filing_number_at_sentence_end(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            filings = run / "filings"; filings.mkdir()
            (run / "evidence.json").write_text("{}", encoding="utf-8")
            (filings / "latest_10k.txt").write_text("The issuer was incorporated in 1882.", encoding="utf-8")
            supported = report_hook.support_values(run)
        self.assertIn(1882.0, supported)

    def test_report_number_parser_keeps_a_signed_decimal_before_a_unit_suffix(self) -> None:
        self.assertEqual(report_hook.NUMBER.findall("Net debt was $-16.718B."), ["$-16.718"])


if __name__ == "__main__":
    unittest.main()
