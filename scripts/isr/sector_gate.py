"""Version 1 covers non-financial companies only. This decides IN_SCOPE / OUT_OF_SCOPE / UNKNOWN
and, for OUT_OF_SCOPE, produces the exact message the Skill must show before stopping."""
from __future__ import annotations

import re

from . import config, paths
from .util import read_json


def check(ident: dict, ar_text: str | None = None) -> dict:
    cfg = config.load("sector_gate")
    names = [c.get("name", "") for c in ident.get("classification", [])]
    label = " > ".join(names) or "unclassified"
    warnings = []

    for code in ident.get("market_codes", []):
        macro = code[:4]
        if macro in (cfg.get("stop_macro_sectors") or {}):
            return _out(ident, f"{cfg['stop_macro_sectors'][macro]} ({label})", f"Screener sector code {code}")

    stop_ind = {s.lower() for s in cfg.get("stop_industries") or []}
    for n in names:
        if n.lower() in stop_ind:
            return _out(ident, label, f"industry '{n}'")

    if not names:
        text = " ".join([ident.get("name") or "", ident.get("about") or ""]).lower()
        hits = [k for k in cfg.get("keyword_stops") or [] if re.search(rf"\b{re.escape(k)}\b", text)]
        if hits:
            return _out(ident, f"possibly financial ({', '.join(hits)})", "no Screener classification; keywords matched")
        warnings.append("No Screener classification; confirm sector from the annual report.")

    if ar_text:
        marks = [m for m in cfg.get("annual_report_markers") or [] if m.lower() in ar_text.lower()]
        if marks:
            return _out(ident, f"financial-sector accounts ({label})", f"annual report mentions: {'; '.join(marks)}")

    mcap = (ident.get("top_ratios") or {}).get("market_cap")
    ceiling = config.get("policy", "smallcap_mcap_ceiling_cr")
    if isinstance(mcap, (int, float)) and ceiling and mcap > ceiling:
        warnings.append(f"Market cap ₹{mcap:,.0f} cr is above the small-cap ceiling (₹{ceiling:,} cr). The framework is built for small caps; results still apply but peers and base rates differ.")

    return {"status": "IN_SCOPE" if names else "UNKNOWN", "classification": label, "warnings": warnings}


def _out(ident: dict, classification: str, evidence: str) -> dict:
    msg = config.load("sector_gate")["message"].format(name=ident.get("name") or ident.get("key"), classification=classification)
    return {"status": "OUT_OF_SCOPE", "classification": classification, "evidence": evidence, "message": msg.strip()}


def check_key(key: str) -> dict:
    ident = read_json(paths.company_dir(key) / "company.json")
    if not ident:
        raise SystemExit(f"Unknown company {key}; run `isr resolve` first.")
    return check(ident)
