"""Check the transcribed annual-report statements (data/ar_statements.json) before they are
trusted: accounting identities inside each year, and agreement with Screener where both exist.
A failed identity usually means a transcription error (wrong row, wrong unit, wrong column);
the stage-0.5 worker must fix it before the spine is used."""
from __future__ import annotations

from .. import paths
from ..util import read_json, write_json
from .build import AR_TO_SPINE

TOL = 0.02          # 2% relative
ABS_TOL = 1.0       # or ₹1 crore absolute, whichever is larger


def _v(rec: dict, name: str):
    item = (rec.get("lines") or {}).get(name)
    if isinstance(item, dict) and item.get("value") is not None:
        return item["value"] * rec.get("multiplier_to_crore", 1.0)
    return None


def _close(a: float, b: float, tol: float = TOL) -> bool:
    return abs(a - b) <= max(ABS_TOL, tol * max(abs(a), abs(b)))


def identities(fy: str, rec: dict) -> list[dict]:
    out = []

    def check(name, lhs, rhs, tol=TOL):
        if lhs is None or rhs is None:
            out.append({"period": fy, "check": name, "status": "skipped", "reason": "missing inputs"})
            return
        out.append({"period": fy, "check": name, "status": "pass" if _close(lhs, rhs, tol) else "FAIL",
                    "lhs": round(lhs, 2), "rhs": round(rhs, 2), "diff": round(lhs - rhs, 2)})

    check("assets = equity + liabilities", _v(rec, "total_assets"), _v(rec, "total_equity_and_liabilities"), 0.002)
    cf = [_v(rec, k) for k in ("cfo", "cfi", "cff")]
    check("cfo + cfi + cff = net change in cash", sum(cf) if all(x is not None for x in cf) else None, _v(rec, "net_change_in_cash"), 0.05)
    ti = [_v(rec, "revenue_from_operations"), _v(rec, "other_income")]
    check("revenue + other income = total income", sum(ti) if all(x is not None for x in ti) else None, _v(rec, "total_income"))
    ti_, te, ex = _v(rec, "total_income"), _v(rec, "total_expenses"), _v(rec, "exceptional_items") or 0
    check("total income - total expenses + exceptional = PBT", (ti_ - te + ex) if ti_ is not None and te is not None else None, _v(rec, "profit_before_tax"))
    pbt, tax = _v(rec, "profit_before_tax"), _v(rec, "total_tax")
    check("PBT - tax = PAT", (pbt - tax) if pbt is not None and tax is not None else None, _v(rec, "profit_after_tax"))
    return out


def run(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    ar = read_json(rd / "data" / "ar_statements.json", {}) or {}
    spine_scr = read_json(rd / "data" / "screener.json", {})
    basis = spine_scr.get("primary_basis") or "standalone"
    from .build import BS, CF, PL, _series
    t = (spine_scr.get("tables") or {}).get(basis) or {}
    scr_lines = {**_series(t.get("profit_loss"), PL), **_series(t.get("balance_sheet"), BS), **_series(t.get("cash_flow"), CF)}
    results, compares = [], []
    for fy, rec in sorted(ar.items()):
        if rec.get("basis") and rec["basis"] != basis:
            results.append({"period": fy, "check": "basis", "status": "FAIL", "reason": f"AR transcribed {rec['basis']}, spine is {basis}"})
        results.extend(identities(fy, rec))
        for ar_name, spine_name in AR_TO_SPINE.items():
            a = _v(rec, ar_name)
            s = (scr_lines.get(spine_name) or {}).get(fy)
            if a is None or s is None:
                continue
            compares.append({"period": fy, "line": spine_name, "annual_report": round(a, 2), "screener": s,
                             "status": "pass" if _close(a, s) else "DIFF", "diff_pct": round((a - s) / s * 100, 2) if s else None})
    fails = [r for r in results if r["status"] == "FAIL"]
    diffs = [c for c in compares if c["status"] == "DIFF"]
    out = {"identity_checks": results, "screener_comparison": compares,
           "summary": {"years": sorted(ar.keys()), "identity_fails": len(fails), "screener_diffs": len(diffs),
                       "ok": not fails, "note": "Screener diffs are expected for restated or reclassified lines; the annual report wins. Identity fails mean the transcription must be fixed."}}
    write_json(rd / "data" / "reconciliation.json", out)
    return out["summary"] | {"fails": fails[:10], "diffs": diffs[:15]}
