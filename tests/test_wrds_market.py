"""Unit checks for the CRSP bridge that do not require a WRDS connection."""
from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import desk
import wrds_market


class WRDSMarketTests(unittest.TestCase):
    def test_pre_market_release_uses_prior_session_cutoff(self) -> None:
        self.assertEqual(wrds_market.cutoff_date("2025-10-29T08:00:00-04:00"), date(2025, 10, 28))

    def test_after_market_release_uses_same_session_cutoff(self) -> None:
        self.assertEqual(wrds_market.cutoff_date("2025-10-29T16:01:00-04:00"), date(2025, 10, 29))

    def test_beta_is_ols_slope_with_reported_r_squared(self) -> None:
        beta, r_squared = wrds_market.ols_beta([.01, .02, -.01] * 12, [.01, .02, -.01] * 12)
        self.assertAlmostEqual(beta, 1.0)
        self.assertAlmostEqual(r_squared, 1.0)

    def test_beta_refuses_too_few_months(self) -> None:
        with self.assertRaisesRegex(wrds_market.WRDSMarketError, "fewer than 36"):
            wrds_market.ols_beta([.01] * 35, [.01] * 35)

    def test_desk_reads_derived_json_without_storing_rows(self) -> None:
        payload = {"close": {"value": 70.0, "date": "2025-10-28"}, "liquidity": {"average_daily_dollar_volume": 1.0},
                   "beta": {"value": .8}, "coverage": {}}
        completed = type("Completed", (), {"stdout": json.dumps(payload), "returncode": 0})()
        with patch.object(desk, "wrds_python", return_value=Path("/private/wrds-python")), patch("subprocess.run", return_value=completed) as run:
            result = desk.automatic_wrds_market_data("KO", __import__("datetime").datetime.fromisoformat("2025-10-29T12:00:00-04:00"))
        self.assertEqual(result, payload)
        command = run.call_args.args[0]
        self.assertIn("--release-timestamp", command)
        self.assertNotIn("password", " ".join(command).lower())

    def test_desk_surfaces_coverage_error(self) -> None:
        completed = type("Completed", (), {"stdout": json.dumps({"error": "data ends"}), "returncode": 2})()
        with patch.object(desk, "wrds_python", return_value=Path("/private/wrds-python")), patch("subprocess.run", return_value=completed):
            with self.assertRaisesRegex(desk.MarketDataServiceError, "data ends"):
                desk.automatic_wrds_market_data("KO", __import__("datetime").datetime.fromisoformat("2026-10-27T10:00:00-04:00"))


if __name__ == "__main__":
    unittest.main()
