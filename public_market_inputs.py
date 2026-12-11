"""Dated public market-assumption inputs for the separate FCFF valuation layer.

This module records the selected observation and source URL.  It does not set
an assumption when a dated observation cannot be obtained.
"""
from __future__ import annotations

import csv
import html
import io
import zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree as ET

import requests


FRED_DGS10_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"
DAMODARAN_ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
DAMODARAN_HISTORICAL_ERP_URL = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histimpl.html"
NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class PublicMarketInputError(RuntimeError):
    pass


def risk_free_rate(cutoff: date) -> dict[str, object]:
    """Use the last published 10-year constant-maturity Treasury yield by cutoff."""
    try:
        response = requests.get(FRED_DGS10_URL, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        raise PublicMarketInputError("FRED 10-year Treasury data could not be retrieved.") from error
    selected: tuple[date, float] | None = None
    for row in csv.DictReader(io.StringIO(response.text)):
        try:
            observed, raw = date.fromisoformat(row["observation_date"]), row["DGS10"]
            if observed <= cutoff and raw not in {"", "."}:
                selected = observed, float(raw) / 100
        except (KeyError, ValueError):
            continue
    if selected is None:
        raise PublicMarketInputError("FRED has no published 10-year Treasury yield on or before the valuation cutoff.")
    return {"value": selected[1], "as_of": selected[0].isoformat(), "source": "FRED DGS10 10-Year Treasury Constant Maturity Rate", "url": FRED_DGS10_URL}


def _xlsx_rows(content: bytes) -> list[list[str]]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            shared = []
            if "xl/sharedStrings.xml" in archive.namelist():
                root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = ["".join(item.text or "" for item in node.findall(".//x:t", NS)) for node in root.findall("x:si", NS)]
            root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    except (KeyError, zipfile.BadZipFile, ET.ParseError) as error:
        raise PublicMarketInputError("Damodaran ERP workbook was not a readable XLSX file.") from error
    rows: list[list[str]] = []
    for row in root.findall(".//x:sheetData/x:row", NS):
        values: dict[int, str] = {}
        for cell in row.findall("x:c", NS):
            reference = cell.get("r", "A1")
            letters = "".join(letter for letter in reference if letter.isalpha())
            index = 0
            for letter in letters:
                index = index * 26 + ord(letter) - 64
            raw = cell.findtext("x:v", default="", namespaces=NS)
            if cell.get("t") in {"inlineStr", "str"}:
                raw = "".join(item.text or "" for item in cell.findall(".//x:t", NS)) or raw
            if cell.get("t") == "s" and raw:
                raw = shared[int(raw)]
            values[index - 1] = raw
        rows.append([values.get(index, "") for index in range(max(values, default=-1) + 1)])
    return rows


def equity_risk_premium(cutoff: date) -> dict[str, object]:
    """Select a current monthly or, if needed, dated annual implied ERP.

    The historical annual table is released in January of the following year.
    We conservatively assume availability on January 31, rather than backdate
    the full-year figure to December 31.
    """
    try:
        response = requests.get(DAMODARAN_ERP_URL, timeout=30)
        response.raise_for_status()
    except requests.RequestException as error:
        raise PublicMarketInputError("Damodaran implied ERP data could not be retrieved.") from error
    rows = _xlsx_rows(response.content)
    if not rows:
        raise PublicMarketInputError("Damodaran ERP workbook has no rows.")
    headers = rows[0]
    try:
        date_index = headers.index("Start of month")
        erp_index = headers.index("ERP (T12m)")
    except ValueError as error:
        raise PublicMarketInputError("Damodaran ERP workbook no longer contains the documented TTM ERP columns.") from error
    selected: tuple[date, float] | None = None
    for row in rows[1:]:
        if len(row) <= max(date_index, erp_index) or not row[date_index] or not row[erp_index]:
            continue
        try:
            observed = date(1899, 12, 30) + timedelta(days=float(row[date_index]))
            value = float(row[erp_index])
        except ValueError:
            continue
        if observed <= cutoff:
            selected = observed, value
    if selected is not None and (cutoff - selected[0]).days <= 62:
        return {"value": selected[1], "as_of": selected[0].isoformat(), "source": "Damodaran monthly implied equity risk premium, TTM", "url": DAMODARAN_ERP_URL}
    try:
        historical = requests.get(DAMODARAN_HISTORICAL_ERP_URL, timeout=30)
        historical.raise_for_status()
    except requests.RequestException as error:
        raise PublicMarketInputError("Damodaran historical implied ERP data could not be retrieved.") from error
    annual: list[tuple[date, float]] = []
    for row in __import__("re").findall(r"<tr\b[^>]*>(.*?)</tr>", historical.text, flags=__import__("re").I | __import__("re").S):
        cells = [html.unescape(__import__("re").sub(r"<[^>]+>", "", cell)).strip() for cell in __import__("re").findall(r"<td\b[^>]*>(.*?)</td>", row, flags=__import__("re").I | __import__("re").S)]
        if not cells or not __import__("re").fullmatch(r"\d{4}", cells[0]):
            continue
        # The final column is Implied Premium (FCFE), the compatible CAPM ERP.
        match = __import__("re").search(r"(-?\d+(?:\.\d+)?)%", cells[-1])
        if not match:
            continue
        available = date(int(cells[0]) + 1, 1, 31)
        if available <= cutoff:
            annual.append((available, float(match.group(1)) / 100))
    if not annual:
        raise PublicMarketInputError("Damodaran has no dated implied ERP available by the valuation cutoff.")
    selected = max(annual, key=lambda item: item[0])
    return {"value": selected[1], "as_of": selected[0].isoformat(),
            "source": "Damodaran historical annual implied equity risk premium, FCFE; availability conservatively set to January 31 after the stated year",
            "url": DAMODARAN_HISTORICAL_ERP_URL}


def market_assumptions(cutoff: str) -> dict[str, object]:
    try:
        as_of = date.fromisoformat(cutoff)
    except ValueError as error:
        raise PublicMarketInputError("The valuation cutoff date is invalid.") from error
    return {"risk_free_rate": risk_free_rate(as_of), "equity_risk_premium": equity_risk_premium(as_of)}
