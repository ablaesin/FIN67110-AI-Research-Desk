"""Read a user-supplied LSEG export without saving its rows in the repository."""
from __future__ import annotations

import csv
import re
import statistics
import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
IDENTIFIER_COLUMNS = {"ticker", "ticker symbol", "symbol", "ric", "instrument", "instrument code"}
LIQUIDITY_LOOKBACK_DAYS = 20
RIC_IN_HEADER = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z0-9]{0,15}(?:\.[A-Z0-9]{1,10})+)(?![A-Z0-9])")
LSEG_FIELD_HEADER = re.compile(r"^\s*([A-Z][A-Z0-9]{0,15}(?:\.[A-Z0-9]{1,10})*)\s+\((?:TRDPRC_1|FUNDAMENTAL)\)", re.I)


def value(text: str) -> float:
    clean = text.replace("\u202f", "").replace("\u00a0", "").replace("\u2007", "").replace(",", "").strip()
    multiplier = 1
    if clean[-1:].upper() == "K": clean, multiplier = clean[:-1], 1_000
    if clean[-1:].upper() == "M": clean, multiplier = clean[:-1], 1_000_000
    if clean[-1:].upper() == "B": clean, multiplier = clean[:-1], 1_000_000_000
    return float(clean.strip()) * multiplier


def xlsx_rows(path: Path) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as archive:
        sheets = [name for name in archive.namelist() if name.startswith("xl/worksheets/") and name.endswith(".xml")]
        if not sheets: return []
        root = ET.fromstring(archive.read(sheets[0]))
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.text or "" for node in item.findall(".//x:t", NS)) for item in strings.findall("x:si", NS)]
    raw_rows = []
    for row in root.findall(".//x:sheetData/x:row", NS):
        record = {}
        for cell in row.findall("x:c", NS):
            column = "".join(letter for letter in cell.attrib["r"] if letter.isalpha())
            item = cell.find("x:v", NS)
            raw = item.text if item is not None and item.text else ""
            if cell.attrib.get("t") in {"str", "inlineStr"}:
                inline = "".join(node.text or "" for node in cell.findall(".//x:t", NS))
                raw = inline or raw
            record[column] = shared[int(raw)] if cell.attrib.get("t") == "s" and raw else raw
        raw_rows.append(record)
    for index, row in enumerate(raw_rows):
        headers = {column: item.strip() for column, item in row.items()}
        normalized = {item.lower() for item in headers.values()}
        if any("date" in item for item in normalized) and "close" in normalized:
            return [{headers[column]: data.get(column, "") for column in headers if headers[column]} for data in raw_rows[index + 1:]]
        # LSEG Workspace chart exports have a two-row header: the RIC/field group
        # is on row one and the field label is on row two.
        if index + 1 < len(raw_rows):
            second = raw_rows[index + 1]
            combined = {column: " ".join(part for part in (headers.get(column, ""), second.get(column, "").strip()) if part).strip()
                        for column in set(headers) | set(second)}
            names = {item.lower() for item in combined.values()}
            if any("date" == item or item.endswith(" date") for item in names) and any("close" in item for item in names):
                return [{combined[column]: data.get(column, "") for column in combined if combined[column]} for data in raw_rows[index + 2:]]
    return []


def rows(path: Path) -> list[dict[str, str]]:
    if path.suffix.lower() == ".xlsx": return xlsx_rows(path)
    if path.suffix.lower() != ".csv": raise ValueError("Market data must be an LSEG CSV or XLSX file.")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def dollar_volume_method(path: Path) -> str:
    """Describe the supplied field; never call close-times-volume vendor DVT."""
    headers = {key.strip().lower() for row in rows(path)[:1] for key in row if key}
    if any("daily value traded" in key or "turnover" in key for key in headers):
        return "Daily Value Traded"
    if any(key == "volume" or key.endswith(" volume") for key in headers):
        return "calculated close × daily share volume fallback"
    return "not available"


def parsed_date(text: str) -> date:
    try: return date.fromisoformat(text.replace("T00:00:00.000Z", ""))
    except ValueError: return (datetime(1899, 12, 30) + timedelta(days=float(text))).date()


def matches_ticker(identifier: str, ticker: str) -> bool:
    """Match a bare ticker or its LSEG RIC without assuming an exchange suffix.

    LSEG uses exchange-specific suffixes (for example, ``KO.N`` and ``AAPL.O``).
    Compare the complete base symbol instead of accepting a prefix, so a file for
    KOO.N cannot be used for KO.
    """
    identifier = identifier.strip().upper()
    target = ticker.strip().upper()
    if identifier == target:
        return True
    base, dot, suffix = identifier.partition(".")
    return bool(dot and base == target and suffix and re.fullmatch(r"[A-Z0-9]{1,10}(?:\.[A-Z0-9]{1,10})*", suffix))


def identifier_from_row(normalized: dict[str, str]) -> str:
    """Read an explicit identifier first, then the RIC embedded in an LSEG header."""
    explicit = next((item for key, item in normalized.items() if key in IDENTIFIER_COLUMNS), "")
    if explicit:
        return explicit
    ric = next((match.group(1) for key in normalized for match in [RIC_IN_HEADER.search(key.upper())] if match), "")
    if ric:
        return ric
    # Workspace may label the field group with a bare exchange ticker (KO),
    # rather than a RIC (KO.N). The grouped field label is still an identifier.
    return next((match.group(1).upper() for key in normalized for match in [LSEG_FIELD_HEADER.search(key)] if match), "")


def daily_data(path: Path, ticker: str) -> list[tuple[date, float, float | None]]:
    """Return one unambiguous LSEG/Reuters series for ticker."""
    data = []
    identifiers: set[str] = set()
    for row in rows(path):
        normalized = {key.strip().lower(): str(item or "").strip() for key, item in row.items() if key}
        identifier = identifier_from_row(normalized)
        if not identifier:
            raise ValueError("Market-data file needs a ticker, RIC, symbol, or instrument column.")
        if not matches_ticker(identifier, ticker):
            continue
        identifiers.add(identifier.upper())
        date_text = next((item for key, item in normalized.items() if key in {"date", "exchange date"} or key.endswith(" date")), "")
        close_text = next((item for key, item in normalized.items() if key == "close" or key.endswith(" close")), "")
        traded_text = next((item for key, item in normalized.items() if "daily value traded" in key or "turnover" in key), "")
        volume_text = next((item for key, item in normalized.items() if key == "volume" or key.endswith(" volume")), "")
        try:
            close = value(close_text)
            dollars = value(traded_text) if traded_text else close * value(volume_text)
            data.append((parsed_date(date_text), close, dollars))
        except (ValueError, IndexError):
            continue
    if not identifiers:
        raise ValueError(f"Market-data file has no rows for {ticker.upper()} or an LSEG RIC whose base symbol is {ticker.upper()}.")
    if len(identifiers) != 1:
        raise ValueError("Market-data file has multiple matching identifiers; provide one unambiguous ticker or RIC series.")
    dates = [day for day, _, _ in data]
    if len(dates) != len(set(dates)):
        raise ValueError("Market-data file has duplicate dates for the selected series.")
    return sorted(data)


def cutoff_date(before: datetime) -> date:
    """Use the prior close for a release before the 4:00 PM Eastern close."""
    eastern = before.astimezone(ZoneInfo("America/New_York"))
    return eastern.date() if eastern.time() >= time(16) else eastern.date() - timedelta(days=1)


def last_close_before(path: Path, ticker: str, release_time: datetime) -> tuple[date, float] | None:
    usable = [(day, close) for day, close, _ in daily_data(path, ticker) if day <= cutoff_date(release_time)]
    return usable[-1] if usable else None


def average_dollar_volume(path: Path, ticker: str, through: date, lookback: int = LIQUIDITY_LOOKBACK_DAYS) -> dict[str, object] | None:
    """Average the required last N pre-release trading observations only."""
    usable = [(day, dollars) for day, _, dollars in daily_data(path, ticker) if day <= through and dollars is not None]
    usable = usable[-lookback:]
    if not usable: return None
    return {"average": statistics.fmean(dollars for _, dollars in usable), "start": usable[0][0], "end": usable[-1][0], "observations": len(usable)}
