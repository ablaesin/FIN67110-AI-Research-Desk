"""Synthetic market-data tests. These files are not actual LSEG market data."""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "spinoff-worksheet"))
import market_data
sys.path.insert(0, str(ROOT))
import desk


class MarketDataTests(unittest.TestCase):
    def csv(self, body: str) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "synthetic.csv"
        path.write_text(body, encoding="utf-8")
        return path

    def test_pre_market_release_uses_prior_close(self) -> None:
        path = self.csv("RIC,Date,Close,Daily Value Traded\nAMPX.O,2026-11-09,8,80000\nAMPX.O,2026-11-10,9,90000\n")
        release = datetime.fromisoformat("2026-11-10T08:00:00-05:00")
        self.assertEqual(market_data.last_close_before(path, "AMPX", release), (datetime(2026, 11, 9).date(), 8.0))

    def test_after_market_release_uses_same_day_close(self) -> None:
        path = self.csv("Ticker,Date,Close,Daily Value Traded\nAMPX,2026-11-09,8,80000\nAMPX,2026-11-10,9,90000\n")
        release = datetime.fromisoformat("2026-11-10T16:05:00-05:00")
        self.assertEqual(market_data.last_close_before(path, "AMPX", release), (datetime(2026, 11, 10).date(), 9.0))

    def test_incorrect_ticker_is_refused(self) -> None:
        path = self.csv("Ticker,Date,Close,Daily Value Traded\nOTHER,2026-11-10,9,90000\n")
        with self.assertRaisesRegex(ValueError, "no rows for AMPX"):
            market_data.daily_data(path, "AMPX")

    def test_ambiguous_matching_series_is_refused(self) -> None:
        path = self.csv("Ticker,Date,Close,Daily Value Traded\nAMPX,2026-11-09,8,80000\nAMPX.O,2026-11-10,9,90000\n")
        with self.assertRaisesRegex(ValueError, "multiple matching identifiers"):
            market_data.daily_data(path, "AMPX")

    def test_average_liquidity_is_disclosed(self) -> None:
        path = self.csv("Ticker,Date,Close,Daily Value Traded\nAMPX,2026-11-09,8,80000\nAMPX,2026-11-10,9,100000\n")
        summary = market_data.average_dollar_volume(path, "AMPX", datetime(2026, 11, 10).date())
        self.assertEqual(summary, {"average": 90000.0, "start": datetime(2026, 11, 9).date(), "end": datetime(2026, 11, 10).date(), "observations": 2})

    def test_explicit_release_time_beats_sec_acceptance_time(self) -> None:
        release_time, source, fallback = desk.earnings_release_time(
            {"acceptanceDateTime": "20261110162859"},
            "This release was issued November 10, 2026 at 8:00 AM ET.",
        )
        self.assertEqual(release_time.hour, 8)
        self.assertIn("explicit", source)
        self.assertFalse(fallback)


if __name__ == "__main__":
    unittest.main()
