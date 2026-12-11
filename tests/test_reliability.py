"""Reliability regression tests.  They never call a live model provider."""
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
import lab05_page
import one_desk


def evidence() -> dict:
    return {
        "ticker": "TEST",
        "price": {"value": 10.0, "date": "2026-12-01", "source": "Synthetic LSEG fixture"},
        "sources": {
            "latest_10k": {"accession": "0000000000-26-000001"},
            "latest_10q": {"accession": "0000000000-26-000002"},
            "earnings_release": {"accession": "0000000000-26-000003", "url": "https://www.sec.gov/Archives/edgar/data/1/3/ex99.htm"},
        },
        "annual_numbers": {}, "ratios_calculated_in_code": {}, "revenue_history": [], "peers": {},
        "business_and_mda_excerpt": "synthetic", "latest_10q_excerpt": "synthetic", "earnings_release_excerpt": "EXHIBIT 99.1 synthetic release",
    }


class _Response:
    text = "Synthetic completion"


class ReliabilityTests(unittest.TestCase):
    def test_transient_model_failure_retries_with_bounded_schedule(self) -> None:
        class Models:
            calls = 0
            def generate_content(self, **_kwargs):
                self.calls += 1
                if self.calls < 3:
                    raise RuntimeError("503 UNAVAILABLE high demand")
                return _Response()
        client = type("Client", (), {"models": Models()})()
        with patch.object(desk, "configured_gemini_models", return_value=("test-model",)), patch.object(desk.time, "sleep"), patch.object(desk.random, "uniform", return_value=0):
            result = desk.model_call(client, "Test role", "task", {}, "output")
        self.assertEqual(result, "Synthetic completion")
        self.assertEqual(client.models.calls, 3)

    def test_simulated_provider_failure_writes_safe_resume_record(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            state = {"run_dir": str(run), "ticker": "TEST", "evidence": evidence()}
            failure = desk.ModelServiceError("Research Analyst", [{"model": "test", "error_type": "ServerError", "transient": "true"}], RuntimeError("503 UNAVAILABLE"))
            with patch.object(desk, "gemini_client", return_value=object()), patch.object(desk, "model_call", side_effect=failure):
                with self.assertRaises(desk.ModelServiceError):
                    agent_team.call_node("research_analyst", "research", "task", [], "output")(state)
            saved = json.loads((run / "failure.json").read_text())
            self.assertEqual(saved["stage"], "research_analyst")
            self.assertIn("temporarily unavailable", saved["public_message"])
            self.assertTrue((run / "diagnostics.log").is_file())

    def test_resume_rejects_parent_8k_and_accepts_exhibit_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            (run / "filings").mkdir()
            (run / "evidence.json").write_text(json.dumps(evidence()), encoding="utf-8")
            release = run / "filings" / "earnings_release.txt"
            release.write_text("FORM 8-K. Exhibit 99.1 is attached.", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "not an Exhibit 99.1"):
                agent_team.saved_evidence_for_resume(run)
            release.write_text("EXHIBIT 99.1\nFOR IMMEDIATE RELEASE", encoding="utf-8")
            self.assertEqual(agent_team.saved_evidence_for_resume(run)["ticker"], "TEST")

    def test_resume_reuses_valid_nodes_and_runs_only_missing_stage(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            (run / "filings").mkdir(); (run / "nodes").mkdir()
            facts = evidence()
            (run / "evidence.json").write_text(json.dumps(facts), encoding="utf-8")
            (run / "filings" / "earnings_release.txt").write_text("EXHIBIT 99.1\nSynthetic", encoding="utf-8")
            for name, output in (("research_analyst", "Research output that is long enough to be reusable."), ("financial_analyst", "Financial output that is long enough to be reusable.")):
                (run / "nodes" / f"{name}.json").write_text(json.dumps({"input": {"context": {"evidence": {"sources": facts["sources"]}}}, "output": output}), encoding="utf-8")
            calls: list[str] = []
            def fake_call(name, key, *_args, **_kwargs):
                def invoke(_state):
                    calls.append(name)
                    return {key: "Advisor output that is long enough to be reusable."}
                return invoke
            report = "# Overview\nA\n# Market Positioning and Growth Outlook\nB\n# Valuation Insights\nC\n# Future Developments and Strategic Recommendations\nD\n# Investment Recommendation\n**Recommendation:** Hold\n**Rationale:** Synthetic evidence supports a measured view."
            with patch.object(agent_team, "call_node", side_effect=fake_call), patch.object(agent_team, "node_manager", return_value={"report": report}), patch.object(agent_team, "node_peer_comparison", side_effect=lambda state: {"report": state["report"]}), patch.object(agent_team, "node_report_policy", side_effect=lambda state: {"report": state["report"]}), patch.object(agent_team, "node_verifier", return_value={"verified_report": "verified"}):
                agent_team.resume_workflow(run)
            self.assertEqual(calls, ["investment_advisor"])
            self.assertTrue((run / "report.md").is_file())

    def test_failed_run_view_has_resume_button(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder) / "test-run"; run.mkdir()
            (run / "evidence.json").write_text(json.dumps(evidence()), encoding="utf-8")
            (run / "failure.json").write_text(json.dumps({"stage": "final_report_hook", "message": "refused: saved claim is unsupported", "recovery": "Resume will repair the rejected report content."}), encoding="utf-8")
            markup = lab05_page.runview(run)
        self.assertIn('name="resume_run"', markup)
        self.assertIn("Resume Research", markup)
        self.assertIn("final report hook", markup)
        self.assertIn("saved claim is unsupported", markup)

    def test_final_report_hook_gets_one_evidence_limited_repair_pass(self) -> None:
        """A rejected generated claim triggers repair; the strict hook still reruns."""
        from subprocess import CompletedProcess
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            report = run / "final_report.md"
            report.write_text("synthetic", encoding="utf-8")
            calls = []
            def fake_hook(*_args, **_kwargs):
                calls.append(1)
                return CompletedProcess([], 1, "", "refused: unsupported synthetic claim") if len(calls) == 1 else CompletedProcess([], 0, "", "")
            with patch.object(one_desk, "final_report", return_value=report), \
                 patch.object(one_desk.subprocess, "run", side_effect=fake_hook), \
                 patch.object(agent_team, "repair_report_for_external_hook") as repair:
                self.assertEqual(one_desk.verify_final_report_with_repair(run), report)
            repair.assert_called_once()
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
