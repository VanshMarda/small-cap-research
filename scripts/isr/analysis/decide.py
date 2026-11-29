"""P6.1: the verdict, decided in code. Gates run in order and nothing can be traded off against
anything else; the model writes the explanation afterwards and may only downgrade.

G0 scope -> OUT OF SCOPE      G1 data -> INSUFFICIENT DATA     G2 any KILL -> AVOID
G3 >=2 RED -> PASS (1 RED caps at WATCHLIST)                   G4 quality floor -> PASS
G5 price test -> WATCHLIST (with entry price)                  G6 visible failure path -> cap WATCHLIST
G7 conviction: BUY (High) or BUY (Starter)
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .. import config, paths
from ..util import read_json, write_json

ORDER = {"AVOID": 0, "PASS": 1, "WATCHLIST": 2, "BUY": 3}
STAGES = ["P1.1", "P1.2", "P2.1", "P2.2", "P2.3", "P3.1", "P3.2", "P3.3", "P3.4", "P4.1", "P4.2", "P4.3", "P5.1", "P5.2", "P5.3"]
CRITICAL = ["P2.2", "P3.1", "P5.3"]


def _gate(name, rule, result, value=None, threshold=None, source=None):
    return {"gate": name, "rule": rule, "result": result, "value": value, "threshold": threshold, "source": source}


SEVERITY = {"KILL": 3, "RED": 2, "AMBER": 1}


def collect_flags(rd: Path, cards: dict) -> list[dict]:
    """One entry per flag id: the same flag raised by two cards (e.g. B-RPT-ACQ in P2.3 and P3.1)
    is one problem, counted once. The most severe copy wins; it is resolved only if every copy is."""
    by_id: dict = {}

    def add(f, card, note=None):
        fid = f.get("id") or f.get("check")
        cur = by_id.get(fid)
        if cur is None:
            by_id[fid] = {**f, "card": card, "cards": [card]} | ({"note": note} if note else {})
            return
        if card not in cur["cards"]:
            cur["cards"].append(card)
        resolved = bool(cur.get("resolved")) and bool(f.get("resolved"))
        if SEVERITY.get(f.get("severity"), 0) > SEVERITY.get(cur.get("severity"), 0):
            by_id[fid] = {**f, "card": card, "cards": cur["cards"]}
        by_id[fid]["resolved"] = resolved

    for st, c in cards.items():
        for f in c.get("flags", []):
            add(f, st)
    # scripted flags count even if a card failed to carry them
    for f in (read_json(rd / "data" / "forensics.json", {}) or {}).get("flags", []):
        if (f.get("id") or f.get("check")) not in by_id:
            add(f, f.get("card"), (f.get("note") or "") + " [not carried into card]")
    for f in (read_json(rd / "data" / "projections.json", {}) or {}).get("flags", []):
        if (f.get("id") or f.get("check")) not in by_id:
            add(f, "P5.2")
    return list(by_id.values())


def decide(rd: Path, cards: dict, validations: dict, manifest: dict, metrics: dict, valuation: dict | None,
           gate: dict | None, th: dict, policy: dict, early: dict | None = None) -> dict:
    G, verdict, cap, reasons = [], None, "BUY", []
    sm = (metrics or {}).get("summary", {})

    # G0 scope
    if gate and gate.get("status") == "OUT_OF_SCOPE":
        G.append(_gate("G0 scope", "non-financial companies only", "FAIL", gate.get("classification")))
        return {"verdict": "OUT OF SCOPE", "gates": G, "message": gate.get("message")}
    G.append(_gate("G0 scope", "non-financial companies only", "PASS", (gate or {}).get("classification")))

    # G1 data sufficiency
    cov = (manifest or {}).get("coverage", {})
    missing = list(cov.get("missing", []))
    for st in CRITICAL:
        if st not in cards:
            missing.append(f"card {st} missing")
        elif not (validations.get(st) or {}).get("ok"):
            missing.append(f"card {st} failed validation")
    if valuation is None or not valuation.get("price"):
        missing.append("valuation (price, scenarios) missing")
    if len((metrics or {}).get("years", [])) < 5:
        missing.append("fewer than 5 years of financials")

    flags = collect_flags(rd, cards)
    kills = [f for f in flags if f["severity"] == "KILL"]  # KILL can never be resolved
    if kills:
        # A kill flag decides the verdict even with incomplete data: more data cannot rescue it.
        G.append(_gate("G1 data sufficiency", "minimum documents and critical cards", "PASS" if not missing else "SKIPPED", missing or None))
        G.append(_gate("G2 kill flags", "any KILL flag => AVOID", "FAIL", [f"{f['id']} ({f['card']}): {f['check']}" for f in kills]))
        return _finish("AVOID", None, G, flags, reasons + [f"KILL: {f['check']}" for f in kills], valuation, sm, policy)
    reds = [f for f in flags if f["severity"] == "RED" and not f.get("resolved")]
    if missing and early and len(reds) >= 2:
        # Early stop (see checkpoint): later stages can only add flags or downgrade, so PASS is final.
        G.append(_gate("G1 data sufficiency", "minimum documents and critical cards", "SKIPPED", {"early_stop": early.get("skipped")}))
        G.append(_gate("G2 kill flags", "any KILL flag => AVOID", "PASS"))
        G.append(_gate("G3 red flags", ">=2 unresolved RED => PASS", "FAIL", [f"{f['id']}: {f['check']}" for f in reds]))
        res = _finish("PASS", None, G, flags, [f"RED: {f['check']}" for f in reds], valuation, sm, policy)
        res["early_stop"] = early
        return res
    if missing:
        G.append(_gate("G1 data sufficiency", "minimum documents and critical cards", "FAIL", missing))
        return _finish("INSUFFICIENT DATA", None, G, flags, ["Collect: " + "; ".join(missing)], valuation, sm, policy)
    G.append(_gate("G1 data sufficiency", "minimum documents and critical cards", "PASS"))
    G.append(_gate("G2 kill flags", "any KILL flag => AVOID", "PASS"))

    # G3 red flags (a resolved RED counts as AMBER, never disappears)
    if len(reds) >= 2:
        G.append(_gate("G3 red flags", ">=2 unresolved RED => PASS", "FAIL", [f"{f['id']}: {f['check']}" for f in reds]))
        return _finish("PASS", None, G, flags, [f"RED: {f['check']}" for f in reds], valuation, sm, policy)
    if len(reds) == 1:
        cap = "WATCHLIST"
        G.append(_gate("G3 red flags", "1 unresolved RED caps at WATCHLIST", "CAP", f"{reds[0]['id']}: {reds[0]['check']}"))
        reasons.append(f"RED: {reds[0]['check']}")
    else:
        G.append(_gate("G3 red flags", "no unresolved RED", "PASS"))

    # G4 quality floor
    q = th["quality_floor"]
    p43 = (cards.get("P4.3") or {}).get("payload", {})
    p34 = (cards.get("P3.4") or {}).get("payload", {})
    moat = p43.get("moat_score")
    proven = p43.get("proven_sources") or []
    roce5, roce_alt, inc3 = sm.get("roce_pretax_5y_avg"), q["roce_5y_avg_alt_min"], sm.get("incremental_roce_3y")
    nd, ic = sm.get("net_debt_to_ebitda_latest"), sm.get("interest_cover_3y_min")
    integ = (p34.get("integrity") or {}).get("status")
    execs = (p34.get("execution") or {}).get("score")
    # CONCERNS that rests on a governance RED already counted at G3 caps at WATCHLIST instead of
    # failing Q4: one RED is penalised once. CONCERNS from anything else still fails Q4.
    gov_reds = [f["id"] for f in reds if "P3.1" in f.get("cards", [f.get("card")])]
    concerns_from_red = (integ == "CONCERNS" and bool(gov_reds)
                         and not (p34.get("integrity") or {}).get("concerns_beyond_flags")
                         and not ((cards.get("P3.1") or {}).get("payload") or {}).get("concerns_beyond_flags"))
    checks = [
        ("Q1 moat", (moat or 0) >= q["moat_min_score"] and len(proven) >= 1, {"moat_score": moat, "proven_sources": len(proven)}, f">= {q['moat_min_score']} with a proven source", "C:P4.3"),
        ("Q2 returns", roce5 is not None and (roce5 >= q["roce_5y_avg_min"] or (roce5 >= roce_alt and (inc3 or 0) >= q["incremental_roce_3y_alt_min"])),
         {"roce_5y_avg": roce5, "incremental_roce_3y": inc3}, f"ROCE >= {q['roce_5y_avg_min']:.0%} (or >= {roce_alt:.0%} with incremental >= {q['incremental_roce_3y_alt_min']:.0%})", "S:metrics.roce_pretax_5y_avg"),
        ("Q3 cash conversion", (sm.get("cfo_to_ebitda_5y") or 0) >= q["cfo_to_ebitda_5y_min"], sm.get("cfo_to_ebitda_5y"), f">= {q['cfo_to_ebitda_5y_min']:.0%}", "S:metrics.cfo_to_ebitda_5y"),
        ("Q4 management", (integ == "CLEAR" or concerns_from_red) and (execs or 0) >= th["management"]["execution_quality_min"], {"integrity": integ, "execution": execs, "concerns_from_red": gov_reds if concerns_from_red else None}, "Integrity CLEAR (CONCERNS from a G3-counted RED caps at WATCHLIST), Execution >= 3", "C:P3.4"),
        ("Q5 balance sheet", (nd is None or nd <= q["net_debt_to_ebitda_max"]) and (ic is None or ic >= q["interest_cover_min"] or (nd is not None and nd <= 0)),
         {"net_debt_to_ebitda": nd, "interest_cover_3y_min": ic}, f"ND/EBITDA <= {q['net_debt_to_ebitda_max']}x and cover >= {q['interest_cover_min']}x", "S:metrics.net_debt_to_ebitda_latest"),
    ]
    failed = []
    for name, ok, val, rule, src in checks:
        capped = ok and name == "Q4 management" and concerns_from_red
        G.append(_gate(f"G4 {name}", rule, "CAP" if capped else ("PASS" if ok else "FAIL"), val, source=src))
        if capped:
            cap = "WATCHLIST"
            reasons.append(f"Integrity CONCERNS from {', '.join(gov_reds)} (already counted at G3): capped at WATCHLIST")
        if not ok:
            failed.append(name)
    if failed:
        trigger = (cards.get("P5.2") or {}).get("payload", {}).get("improvement_trigger")
        info = _info_gates(cards, valuation, policy)
        if trigger and isinstance(trigger, dict) and trigger.get("metric") and trigger.get("date"):
            return _finish("WATCHLIST", None, G + info, flags, [f"Quality floor not met ({', '.join(failed)}); upgrade trigger: {trigger}"], valuation, sm, policy)
        return _finish("PASS", None, G + info, flags, [f"Quality floor not met: {', '.join(failed)}"], valuation, sm, policy)

    # G5 price test
    v = valuation or {}
    h = policy["hurdle_rate"]
    base_r = (v.get("scenarios", {}).get("base") or {}).get("return_5y")
    bear = v.get("bear_change_3y")
    pw, ud = v.get("probability_weighted_return_5y"), v.get("upside_downside")
    dte = (v.get("liquidity") or {}).get("days_to_exit")
    price_checks = [
        ("V1 base return", base_r is not None and base_r >= h, base_r, f">= hurdle {h:.0%}"),
        ("V2 bear drawdown", bear is not None and bear >= -policy["bear_drawdown_max_3y"], bear, f">= -{policy['bear_drawdown_max_3y']:.0%} over 3y"),
        ("V3 weighted return & skew", pw is not None and pw >= policy.get("weighted_return_min", h) and ud is not None and ud >= policy["upside_downside_min"], {"prob_weighted": pw, "upside_downside": ud}, f">= {policy.get('weighted_return_min', h):.0%} and >= {policy['upside_downside_min']}x"),
        ("V4 liquidity", dte is None or dte <= policy["liquidity"]["max_exit_days"], dte, f"exit in <= {policy['liquidity']['max_exit_days']} days at {policy['liquidity']['adtv_participation']:.0%} of ADTV"),
    ]
    pfail = []
    for name, ok, val, rule in price_checks:
        G.append(_gate(f"G5 {name}", rule, "PASS" if ok else "FAIL", val, source="S:valuation"))
        if not ok:
            pfail.append(name)
    if dte is None:
        G[-1]["result"] = "UNKNOWN"
        reasons.append("Liquidity unknown (no volume data); check average traded value before sizing")
    if pfail:
        cap = "WATCHLIST"
        reasons.append(f"Price test not met ({', '.join(pfail)}); entry price for the hurdle: {v.get('entry_price_for_hurdle')}")

    # G6 pre-mortem
    fps = (cards.get("P5.1") or {}).get("payload", {}).get("failure_paths", [])
    visible = [fp for fp in fps if fp.get("visible_now")]
    if visible:
        cap = "WATCHLIST"
        G.append(_gate("G6 pre-mortem", "no failure path already visible", "CAP", [fp.get("path") for fp in visible], source="C:P5.1"))
        reasons.append("Failure path already visible: " + "; ".join(str(fp.get("path")) for fp in visible))
    else:
        G.append(_gate("G6 pre-mortem", "no failure path already visible", "PASS", source="C:P5.1"))

    verdict = "BUY" if cap == "BUY" else cap
    conviction = None
    if verdict == "BUY":
        amber_gf = [f for f in flags if f["severity"] == "AMBER" and not f.get("resolved") and f.get("card") in ("P2.2", "P3.1")]
        any_red = [f for f in flags if f["severity"] == "RED"]
        quarters = (cards.get("P3.2") or {}).get("payload", {}).get("quarters_covered") or 0
        high = (not any_red and not amber_gf and base_r is not None and base_r >= h + policy["buy_high_extra_return"]
                and quarters >= th["management"]["min_quarters_for_high_conviction"])
        conviction = "High" if high else "Starter"
        G.append(_gate("G7 conviction", "High needs no RED, no governance/forensic AMBER, return >= hurdle + 5pp, 8+ quarters of say-do",
                       conviction, {"governance_forensic_amber": len(amber_gf), "red_any": len(any_red), "say_do_quarters": quarters}))
    return _finish(verdict, conviction, G, flags, reasons, valuation, sm, policy)


def _info_gates(cards, valuation, policy):
    """Price test and pre-mortem evaluated for the report after an earlier gate already decided:
    they are information only (result INFO-PASS / INFO-FAIL) and cannot change the verdict."""
    v, h, out = valuation or {}, policy["hurdle_rate"], []
    base_r = (v.get("scenarios", {}).get("base") or {}).get("return_5y")
    bear, pw, ud = v.get("bear_change_3y"), v.get("probability_weighted_return_5y"), v.get("upside_downside")
    for name, ok, val, rule in (
        ("V1 base return", base_r is not None and base_r >= h, base_r, f">= hurdle {h:.0%}"),
        ("V2 bear drawdown", bear is not None and bear >= -policy["bear_drawdown_max_3y"], bear, f">= -{policy['bear_drawdown_max_3y']:.0%} over 3y"),
        ("V3 weighted return & skew", pw is not None and pw >= policy.get("weighted_return_min", h) and ud is not None and ud >= policy["upside_downside_min"], {"prob_weighted": pw, "upside_downside": ud}, f">= {policy.get('weighted_return_min', h):.0%} and >= {policy['upside_downside_min']}x"),
    ):
        out.append(_gate(f"G5 {name} (info)", rule, "INFO-PASS" if ok else "INFO-FAIL", val, source="S:valuation"))
    visible = [fp.get("path", "")[:80] for fp in (cards.get("P5.1") or {}).get("payload", {}).get("failure_paths", []) if fp.get("visible_now")]
    out.append(_gate("G6 pre-mortem (info)", "no failure path already visible", "INFO-FAIL" if visible else "INFO-PASS", visible or None, source="C:P5.1"))
    return out


def _finish(verdict, conviction, gates, flags, reasons, valuation, sm, policy):
    band = None
    if verdict == "BUY":
        band = policy["position_size_bands"]["buy_high" if conviction == "High" else "buy_starter"]
    elif verdict == "WATCHLIST":
        band = policy["position_size_bands"]["watchlist"]
    return {
        "verdict": verdict, "conviction": conviction, "position_band": band, "gates": gates, "reasons": reasons,
        "entry_price_for_hurdle": (valuation or {}).get("entry_price_for_hurdle"),
        "price_at_decision": (valuation or {}).get("price") or sm.get("market", {}).get("price"),
        "flag_counts": {s: sum(1 for f in flags if f["severity"] == s and not f.get("resolved")) for s in ("KILL", "RED", "AMBER")},
        "flags": [{k: f.get(k) for k in ("id", "severity", "card", "cards", "check", "value", "resolved", "resolution")} for f in flags],
    }


def apply_downgrade(result: dict, p61: dict | None) -> dict:
    """The P6.1 worker may lower the verdict with a reason; it can never raise it."""
    d = ((p61 or {}).get("payload") or {}).get("downgrade") or {}
    to = d.get("to")
    if to and result["verdict"] in ORDER and to in ORDER and ORDER[to] < ORDER[result["verdict"]]:
        result["downgraded_from"] = result["verdict"]
        result["verdict"] = to
        result["downgrade_reason"] = d.get("reason")
        if to != "BUY":
            result["conviction"] = None
    elif to and to in ORDER and result["verdict"] in ORDER and ORDER[to] > ORDER[result["verdict"]]:
        result["rejected_upgrade"] = f"P6.1 asked for {to}; upgrades are not allowed"
    return result


def run(key: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    cards, validations = {}, {}
    for st in STAGES + ["P6.1"]:
        c = read_json(rd / "cards" / f"{st}.json")
        if c:
            cards[st] = c
            validations[st] = read_json(rd / "cards" / f"{st}.validation.json", {})
    res = decide(rd, {k: v for k, v in cards.items() if k != "P6.1"}, validations, read_json(rd / "data" / "manifest.json", {}),
                 read_json(rd / "data" / "metrics.json", {}), read_json(rd / "data" / "valuation.json"), read_json(rd / "data" / "gate.json"),
                 config.load("thresholds"), config.load("policy"), read_json(rd / "data" / "early_stop.json"))
    res = apply_downgrade(res, cards.get("P6.1"))
    res.update({"company": key, "run_id": rd.name, "decided_at": dt.datetime.now().isoformat(timespec="seconds"),
                "framework_version": config.framework_version(), "config_hash": config.config_hash()})
    write_json(rd / "data" / "decision.json", res)
    return {k: res.get(k) for k in ("verdict", "conviction", "position_band", "reasons", "entry_price_for_hurdle", "flag_counts", "downgraded_from", "rejected_upgrade", "early_stop")}


def checkpoint(key: str, run_id: str | None = None, full: bool = False) -> dict:
    """Between stage groups: can the verdict already be settled, so the remaining stages are skipped?

    - any KILL (scripted or in a validated card) -> stop: AVOID
    - >= 2 unresolved RED after P2.2 and P2.3 had the chance to resolve them -> run P3.1 alone
      (the only remaining source of a KILL that would turn PASS into AVOID), then stop: PASS
    Later stages can only add flags or downgrade, so a stop never hides a better verdict.
    """
    rd = paths.run_dir(key, run_id)
    cards, validations = {}, {}
    for st in STAGES:
        c = read_json(rd / "cards" / f"{st}.json")
        v = read_json(rd / "cards" / f"{st}.validation.json", {}) or {}
        if c and v.get("ok"):
            cards[st], validations[st] = c, v
    flags = collect_flags(rd, cards)
    kills = [f"{f['id']} ({f.get('card')})" for f in flags if f["severity"] == "KILL"]
    reds = [f"{f['id']} ({f.get('card')})" for f in flags if f["severity"] == "RED" and not f.get("resolved")]
    done = sorted(cards)
    skipped = [s for s in STAGES if s not in cards]
    out = {"stages_done": done, "kills": kills, "unresolved_red": reds, "stop": False, "next": "continue with the next group"}
    if full:
        out["next"] = "full run requested: continue with the next group"
        return out
    if kills:
        out.update(stop=True, verdict="AVOID", next="go to Stage 6 (isr decide)")
    elif len(reds) >= 2 and {"P2.2", "P2.3"} <= set(cards):
        if "P3.1" in cards:
            out.update(stop=True, verdict="PASS", next="go to Stage 6 (isr decide)")
        else:
            out["next"] = "run P3.1 alone (governance KILL check), then run isr checkpoint again"
    if out["stop"]:
        write_json(rd / "data" / "early_stop.json", {"verdict": out["verdict"], "kills": kills, "unresolved_red": reds,
                                                     "skipped": skipped, "at": dt.datetime.now().isoformat(timespec="seconds")})
    else:
        (rd / "data" / "early_stop.json").unlink(missing_ok=True)
    return out
