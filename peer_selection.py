"""Small, deterministic SEC-SIC peer selector.

It deliberately does not crawl a company universe during a live run.  The
seed map is a reviewed starting universe; selection is recorded in evidence.
"""
from __future__ import annotations

from pathlib import Path
import json


# Reviewed U.S. operating-company candidates, grouped by SEC SIC prefix/range.
# A miss is an honest "not available", not a model-selected peer set.
PEER_CACHE = {
    "208": ["PEP", "KDP", "MNST"],
    "283": ["LLY", "MRK", "PFE", "BMY"],
    "357": ["HPQ", "NTAP", "STX", "WDC"],
    "366": ["CSCO", "JNPR", "ANET", "HPE"],
    "367": ["NVDA", "AMD", "QCOM", "AVGO"],
    "371": ["GM", "F", "TSLA", "RIVN"],
    # SEC SIC 352 covers industrial and farm machinery.  These are broad
    # operating comparables for every issuer in that SIC family, not a ticker
    # exception. The selection remains recorded and editable in each run.
    "352": ["AGCO", "CAT", "CNH"],
    "451": ["DAL", "UAL", "AAL", "LUV"],
    "481": ["VZ", "T", "TMUS", "LUMN"],
    "531": ["WMT", "TGT", "COST", "BJ"],
    "581": ["MCD", "YUM", "QSR", "DPZ"],
    "602": ["JPM", "BAC", "WFC", "C"],
    "737": ["MSFT", "ORCL", "CRM", "ADBE"],
}

def select(ticker: str, sic: str | int | None) -> tuple[list[str], dict]:
    key = str(sic or "")[:3]
    peers = [item for item in PEER_CACHE.get(key, []) if item != ticker.upper()][:3]
    rationale = {"method": "reviewed SEC-SIC industry peer map; no live universe crawl", "target_sic": str(sic or "not available"), "sic_prefix": key or "not available", "candidates": peers,
                 "industry_evidence": f"SEC SIC {sic or 'not available'} mapped to reviewed operating-company candidates"}
    if not peers:
        rationale["limitation"] = "No reviewed candidates exist for this SIC prefix; peer comparison is not available."
    return peers, rationale

def cache_note() -> dict:
    return {"source": "peer_selection.py reviewed peer cache", "refresh": "offline only; never rebuilt during a live run"}
