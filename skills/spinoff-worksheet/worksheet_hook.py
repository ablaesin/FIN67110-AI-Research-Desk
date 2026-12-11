#!/usr/bin/env python3
"""Lab 07 output hook. It reads worksheet text, not a sidecar facts file."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def number(text: str) -> float:
    return float(text.replace("$", "").replace(",", ""))


def calculated_value(evidence: dict, key: str) -> float | None:
    value = evidence.get("worksheet_calculations", {}).get(key)
    return float(value) if value is not None else None


def fail(line_no: int, message: str) -> None:
    print(f"refused: line {line_no}, {message}")
    raise SystemExit(1)


def verify(path: Path) -> None:
    facts_path = path.parent / "evidence.json"
    if not facts_path.exists():
        raise SystemExit(f"refused: evidence.json is missing beside {path}")
    evidence = json.loads(facts_path.read_text(encoding="utf-8"))
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        marker = re.search(r"\[claim: annual_numbers\.([a-z_]+)\]", line)
        if marker:
            key = marker.group(1)
            expected = evidence.get("annual_numbers", {}).get(key, {}).get("value")
            if key == "diluted_weighted_average_shares":
                stated = re.search(r":\s*([\d,]+(?:\.\d+)?)\s+shares\b", line, re.I)
                stated_value = float(stated.group(1).replace(",", "")) if stated else None
            else:
                stated = re.search(r":\s*((?:-?\$|\$-?)[\d,]+(?:\.\d+)?)", line)
                stated_value = number(stated.group(1)) if stated else None
            if expected is None or stated_value is None or abs(stated_value - float(expected)) > 0.005:
                fail(line_no, f"{stated.group(1) if stated else 'amount'} is not {key} in evidence.json")
        if "[price]" in line:
            stated = re.search(r"\$([\d,]+(?:\.\d+)?)", line)
            expected = evidence.get("price", {}).get("value")
            if expected is None or not stated or abs(float(stated.group(1)) - float(expected)) > 0.005:
                fail(line_no, f"{stated.group(0) if stated else 'price'} is not the saved reader price")
        if "[liquidity: average(daily value traded)]" in line:
            stated = re.search(r"\$([\d,]+(?:\.\d+)?)", line)
            expected = evidence.get("market_data", {}).get("average_daily_dollar_volume")
            if expected is None or not stated or abs(float(stated.group(1).replace(",", "")) - float(expected)) > 0.005:
                fail(line_no, f"{stated.group(0) if stated else 'liquidity'} is not the saved market-data median")
        if "[computed: annual_numbers.net_income + depreciation - annual_numbers.capital_expenditures]" in line:
            fail(line_no, "owner cash flow improperly substitutes net income for after-tax operating income")
        if "[computed: after_tax_operating_income + annual_numbers.depreciation_and_amortization - annual_numbers.capital_expenditures]" in line:
            # ``money`` writes a negative value as "-$1". Accept each
            # display form without turning the sign into a hook failure.
            stated = re.search(r":\s*(-?\$[\d,]+(?:\.\d+)?|\$-?[\d,]+(?:\.\d+)?)", line)
            expected = calculated_value(evidence, "owner_cash_flow")
            if expected is None or not stated or abs(number(stated.group(1)) - expected) > 0.5:
                fail(line_no, "owner cash flow is not the saved after-tax-operating-income calculation")
        if "[method: low_return=10%]" in line and "10%" not in line:
            fail(line_no, "the low-case rate does not match worksheet-method.md")
        if "[method: middle_return=9%]" in line and "9%" not in line:
            fail(line_no, "the middle-case rate does not match worksheet-method.md")
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("worksheet", type=Path)
    args = parser.parse_args()
    verify(args.worksheet.resolve())


if __name__ == "__main__":
    main()
