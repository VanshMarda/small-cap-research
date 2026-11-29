"""Turn a name or ticker into one listed company, or say clearly that the input is ambiguous."""
from __future__ import annotations

import re

from . import paths
from .collect import screener
from .util import read_json, write_json


def _norm(s: str) -> str:
    s = (s or "").lower().replace("&", "and")
    s = re.sub(r"\b(ltd|limited|the|india|co|company|corp|corporation|inc)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def candidates(query: str) -> list[dict]:
    q, qn = query.strip(), _norm(query)
    out = []
    for c in screener.search(q):
        score = 0
        if c["slug"].upper() == q.upper():
            score = 100                      # exact NSE symbol or BSE code
        elif _norm(c["name"]) == qn:
            score = 90
        elif _norm(c["name"]).startswith(qn) and len(qn) >= 4:
            score = 60
        elif qn and qn in _norm(c["name"]):
            score = 40
        out.append({**c, "score": score})
    return sorted(out, key=lambda c: -c["score"])


def resolve(query: str) -> dict:
    """Returns {"status": "resolved", "company": {...}} or {"status": "ambiguous"|"not_found", ...}."""
    cands = candidates(query)
    if not cands:
        return {"status": "not_found", "query": query}
    top = cands[0]
    strong = [c for c in cands if c["score"] >= 90]
    if len(strong) > 1 or (top["score"] < 90 and not (top["score"] >= 60 and (len(cands) == 1 or cands[1]["score"] < 40))):
        return {"status": "ambiguous", "query": query, "candidates": cands[:8]}
    return {"status": "resolved", "company": load_identity(top["slug"])}


def load_identity(slug: str, refresh: bool = False) -> dict:
    key = slug.upper()
    path = paths.company_dir(key) / "company.json"
    if path.exists() and not refresh:
        return read_json(path)
    page = screener.company_page(slug, consolidated=True)
    ident = screener.parse_identity(page)
    ident["has_consolidated"] = ident.get("basis") == "consolidated"
    if not ident["has_consolidated"] or not ident.get("classification"):
        # No consolidated accounts: Screener's consolidated URL then shows a reduced page without
        # the sector block, so identity and classification come from the standalone page.
        alt = screener.parse_identity(screener.company_page(slug, consolidated=False))
        for k, v in alt.items():
            empty = isinstance(ident.get(k), dict) and not any(x not in (None, [None, None]) for x in ident[k].values())
            if v and (not ident.get(k) or empty or k in ("classification", "market_codes")):
                ident[k] = v
    ident.update({"key": key, "slug": slug, "screener_url": f"https://www.screener.in/company/{slug}/"})
    write_json(path, ident)
    return ident
