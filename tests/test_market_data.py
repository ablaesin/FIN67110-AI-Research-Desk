"""Synthetic market-data tests. These files are not actual LSEG market data."""
from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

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

    def xlsx(self, identifier: str, traded: str = "1.25\u202fM") -> Path:
        """Create the two-header-row structure exported by LSEG Workspace."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "lseg-export.xlsx"
        sheet = f'''<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
<row r="1"><c r="A1" t="str"><v>Date</v></c><c r="B1" t="str"><v>{identifier} (TRDPRC_1)</v></c><c r="C1" t="str"><v>{identifier} (Fundamental)</v></c></row>
<row r="2"><c r="A2" t="str"><v></v></c><c r="B2" t="str"><v>Close</v></c><c r="C2" t="str"><v>Daily Value Traded · NYS</v></c></row>
<row r="3"><c r="A3" t="d"><v>2026-11-09T00:00:00.000Z</v></c><c r="B3"><v>50</v></c><c r="C3" t="str"><v>{traded}</v></c></row>
</sheetData></worksheet>'''
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("xl/worksheets/sheet1.xml", sheet)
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

    def test_nyse_lseg_xlsx_ric_is_accepted(self) -> None:
        path = self.xlsx("KO.N")
        self.assertEqual(market_data.daily_data(path, "KO"), [(datetime(2026, 11, 9).date(), 50.0, 1_250_000.0)])

    def test_bare_ticker_two_row_lseg_xlsx_is_accepted(self) -> None:
        path = self.xlsx("KO", "1.25\u00a0M")
        self.assertEqual(market_data.daily_data(path, "KO"), [(datetime(2026, 11, 9).date(), 50.0, 1_250_000.0)])

    def test_nasdaq_lseg_xlsx_ric_is_accepted(self) -> None:
        path = self.xlsx("AAPL.O")
        self.assertEqual(market_data.daily_data(path, "AAPL"), [(datetime(2026, 11, 9).date(), 50.0, 1_250_000.0)])

    def test_similar_but_wrong_ric_base_is_refused(self) -> None:
        path = self.xlsx("KOO.N")
        with self.assertRaisesRegex(ValueError, "no rows for KO"):
            market_data.daily_data(path, "KO")

    def test_average_liquidity_is_disclosed(self) -> None:
        path = self.csv("Ticker,Date,Close,Daily Value Traded\nAMPX,2026-11-09,8,80000\nAMPX,2026-11-10,9,100000\n")
        summary = market_data.average_dollar_volume(path, "AMPX", datetime(2026, 11, 10).date())
        self.assertEqual(summary, {"average": 90000.0, "start": datetime(2026, 11, 9).date(), "end": datetime(2026, 11, 10).date(), "observations": 2})

    def test_close_times_volume_remains_the_liquidity_fallback(self) -> None:
        path = self.csv("RIC,Date,Close,Volume\nKO.N,2026-11-10,50,20000\n")
        self.assertEqual(market_data.daily_data(path, "KO"), [(datetime(2026, 11, 10).date(), 50.0, 1_000_000.0)])
        self.assertEqual(market_data.dollar_volume_method(path), "calculated close × daily share volume fallback")

    def test_explicit_release_time_beats_sec_acceptance_time(self) -> None:
        release_time, source, fallback = desk.earnings_release_time(
            {"acceptanceDateTime": "20261110162859"},
            "This release was issued November 10, 2026 at 8:00 AM ET.",
        )
        self.assertEqual(release_time.hour, 8)
        self.assertIn("explicit", source)
        self.assertFalse(fallback)

    def test_exhibit_99_1_link_beats_parent_8k_filename(self) -> None:
        markup = '<a href="a2026q3earningsreleaseex-9.htm">Exhibit 99.1</a>'
        files = [{"name": "ko-20261027.htm"}, {"name": "a2026q3earningsreleaseex-9.htm"}]
        self.assertEqual(desk.exhibit_99_1_filename(markup, files), "a2026q3earningsreleaseex-9.htm")

    def test_exhibit_table_accepts_toll_brothers_style_number_and_unrelated_filename(self) -> None:
        markup = '<div>99.1* </div><a href="tol-10312026x8kexh991.htm">Press release</a>'
        files = [{"name": "tol-20261207.htm"}, {"name": "tol-10312026x8kexh991.htm"}]
        self.assertEqual(desk.exhibit_99_1_filename(markup, files), "tol-10312026x8kexh991.htm")

    def test_exhibit_table_accepts_snowflake_style_number_and_unrelated_filename(self) -> None:
        markup = '<td><a href="fy2027q3earnings.htm">99.1</a></td><td>Press release</td>'
        files = [{"name": "snow-20261202.htm"}, {"name": "fy2027q3earnings.htm"}]
        self.assertEqual(desk.exhibit_99_1_filename(markup, files), "fy2027q3earnings.htm")

    def test_parent_8k_text_is_not_accepted_as_an_exhibit(self) -> None:
        self.assertFalse(desk.is_exhibit_99_1_document("FORM 8-K Item 2.02. A copy is attached as Exhibit 99.1."))
        self.assertTrue(desk.is_exhibit_99_1_document("EXHIBIT 99.1 FOR IMMEDIATE RELEASE"))

    def test_sec_item_metadata_beats_an_old_text_only_8k(self) -> None:
        latest = {"form": "8-K", "items": "2.02,9.01", "accessionNumber": "0000000000-26-000001", "primaryDocument": "latest.htm"}
        old = {"form": "8-K", "items": "", "accessionNumber": "0000000000-23-000001", "primaryDocument": "old.htm"}

        def text(_session: object, url: str) -> str:
            if url.endswith("latest.htm"):
                return '<a href="latest-ex99.htm">Exhibit 99.1</a>'
            if url.endswith("latest-ex99.htm"):
                return "EXHIBIT 99.1 Latest earnings release"
            return "Item 2.02 Results of Operations old release"

        with patch.object(desk, "get_text", side_effect=text), patch.object(
            desk, "get_json", return_value={"directory": {"item": [{"name": "latest-ex99.htm"}]}}
        ):
            filing, release_text, url = desk.earnings_release(object(), "0000000001", [latest, old])
        self.assertEqual(filing["accessionNumber"], latest["accessionNumber"])
        self.assertEqual(release_text, "EXHIBIT 99.1 Latest earnings release")
        self.assertTrue(url.endswith("latest-ex99.htm"))


if __name__ == "__main__":
    unittest.main()
