"""Orchestration in code: the steps between stage workers, so the orchestrator spends one tool
call per step instead of several (each orchestrator turn re-reads its whole context).

  prep       new run, sector gate, collection, coverage
  after      validate the cards a group wrote, build P3.4 when due, checkpoint, and pack the
             next group; returns what to spawn next (stage, module, model, pack, input cards)
  scorecard  P3.4 built from P3.1, P3.2, P3.3 and P2.3 (it is a copy plus one rule)
  finish     decide, draft P6.1, and after the orchestrator completes it: decide again, report
"""
from __future__ import annotations

import datetime as dt
import json

from .. import config, paths
from ..util import read_json, write_json

# Groups in run order. "P3.2+P3.3" etc. are one worker writing both cards from one pack.
GROUPS: list[tuple[str, list[str]]] = [
    ("P0.5", ["P0.5"]),
    ("A", ["P1.1", "P1.2", "P2.2"]),
    ("B", ["P2.1", "P2.3"]),
    ("C", ["P3.1", "P3.2+P3.3"]),
    ("C2", ["P3.4"]),
    ("D1", ["P4.1+P4.2"]),
    ("D2", ["P4.3"]),
    ("E1", ["P5.1"]),
    ("E2", ["P5.2+P5.3"]),
]
INPUT_CARDS = {
    "P2.1": ["P1.2"], "P2.3": ["P1.2"],
    "P3.1": ["P1.2", "P2.2", "P2.3"], "P3.2+P3.3": ["P1.2", "P2.2", "P2.3"],
    "P4.1+P4.2": ["P1.1", "P1.2", "P2.1"], "P4.3": ["P1.1", "P2.1", "P4.1", "P4.2"],
    "P5.1": ["all earlier"], "P5.2+P5.3": ["all earlier"],
}
NAMES = {"P0.5": "Annual-report statements", "P1.1": "Industry", "P1.2": "Business", "P2.1": "Returns",
         "P2.2": "Forensic accounting", "P2.3": "Balance sheet and capital allocation", "P3.1": "Governance and integrity",
         "P3.2": "Say-do", "P3.3": "Transcripts", "P4.1": "Peers", "P4.2": "Moat evidence", "P4.3": "Moat rating",
         "P5.1": "Risk and pre-mortem", "P5.2": "Growth scenarios", "P5.3": "Valuation"}


def _parts(stage: str) -> list[str]:
    return stage.split("+")


def _module(stage: str) -> str:
    hits = sorted((paths.SKILL_ROOT / "modules").glob(f"{stage}-*.md"))
    return hits[0].name if hits else f"{stage}.md"


def _model(stage: str) -> str:
    m = config.load("models")
    if m.get("default_all"):
        return m["default_all"]
    picks = [(m.get("stages") or {}).get(p, "opus") for p in _parts(stage)]
    return "opus" if "opus" in picks else picks[0]


def _spawn(key: str, rd, stage: str) -> dict:
    from ..extract import pack  # noqa: PLC0415
    row = {"stage": stage, "name": " + ".join(NAMES.get(p, p) for p in _parts(stage)),
           "modules": [_module(p) for p in _parts(stage)], "model": _model(stage),
           "cards_to_write": _parts(stage), "input_cards": INPUT_CARDS.get(stage, [])}
    if stage != "P0.5":
        res = pack.build(key, stage, rd.name)
        row["pack"] = res["pack"]
        row["pack_chars"] = res["chars"]
    return row


def _group_index(name: str) -> int:
    return next(i for i, (g, _) in enumerate(GROUPS) if g == name)


def _group_stages(name: str) -> list[str]:
    """A group name, or a single stage run on its own (P3.1 before an early stop)."""
    return GROUPS[_group_index(name)][1] if any(g == name for g, _ in GROUPS) else [name]


def prep(key: str, mode: str = "research", as_of: str | None = None, site: bool = True) -> dict:
    from .. import sector_gate  # noqa: PLC0415
    from ..collect import run_collect  # noqa: PLC0415
    run_id = paths.new_run(key, mode, as_of)
    rd = paths.run_dir(key, run_id)
    meta = read_json(rd / "run.json")
    meta.update({"framework_version": config.framework_version(), "config_hash": config.config_hash()})
    write_json(rd / "run.json", meta)
    gate = sector_gate.check_key(key)
    write_json(rd / "data" / "gate.json", gate)
    if gate.get("status") == "OUT_OF_SCOPE":
        return {"run_id": run_id, "stop": True, "gate": gate["status"], "message": gate.get("message")}
    col = run_collect.collect(key, run_id, site=site)
    m = read_json(rd / "data" / "manifest.json", {}) or {}
    cov = m.get("coverage", {})
    gaps = [f"{t}: have {v['have']}, minimum {v['minimum']}, target {v['target']}" for t, v in cov.get("by_type", {}).items() if not v.get("ok") or v["have"] < v["target"]]
    blocked = [{k: b.get(k) for k in ("type", "period", "url")} for b in m.get("blocked", [])][:15]
    browser = bool(blocked or col.get("needs_browser") or not cov.get("sufficient"))
    return {"run_id": run_id, "run_dir": str(rd), "gate": gate.get("status"), "warnings": gate.get("warnings") or [],
            "acquired": col.get("acquired"), "sufficient": cov.get("sufficient"), "missing": cov.get("missing", []),
            "below_target": gaps, "blocked": blocked, "needs_browser": col.get("needs_browser", [])[:15],
            "next": ("run the Chrome layer for the gaps listed, then `isr add-urls`; then spawn P0.5" if browser else "spawn P0.5"),
            "spawn": [_spawn(key, rd, "P0.5")]}


def scorecard(key: str, run_id: str | None = None) -> dict:
    """P3.4 from its four input cards, written and validated in code."""
    from ..cards import validate  # noqa: PLC0415
    rd = paths.run_dir(key, run_id)
    c = {st: read_json(rd / "cards" / f"{st}.json") or {} for st in ("P3.1", "P3.2", "P3.3", "P2.3", "P1.2")}
    missing = [st for st in ("P3.1", "P3.2", "P3.3", "P2.3") if not c[st]]
    if missing:
        return {"ok": False, "error": f"cards missing: {missing}"}
    p31, p32, p33 = c["P3.1"].get("payload", {}), c["P3.2"].get("payload", {}), c["P3.3"].get("payload", {})
    status = p31.get("integrity_status")
    status = status.get("status") if isinstance(status, dict) else status
    reds = [f["id"] for f in c["P3.1"].get("flags", []) if f.get("severity") in ("RED", "KILL") and not f.get("resolved")]
    beyond = bool(p31.get("concerns_beyond_flags"))
    score = lambda st: (c[st].get("score") or {}).get("value")  # noqa: E731
    row = lambda st: (c[st].get("score") or {}).get("rubric_row")  # noqa: E731
    trans = score("P3.3")
    p12 = json.dumps({k: (c["P1.2"].get("payload") or {}).get(k) for k in ("segments", "customer_concentration", "capacity")})
    opaque = p12.count("NOT DISCLOSED") >= 3
    if isinstance(trans, (int, float)) and opaque:
        trans = max(1, trans - 1)
    flags = []
    if status == "DISQUALIFIED":
        flags.append({"id": "M-INTEGRITY", "severity": "KILL", "check": "Integrity DISQUALIFIED in governance review",
                      "citations": ["C:P3.1"], "resolved": False, "source": "script"})
    meta = read_json(rd / "run.json") or {}
    card = {
        "stage": "P3.4", "company": key, "run_id": rd.name, "as_of": meta.get("as_of"), "framework_version": config.framework_version(),
        "basis": c["P3.1"].get("basis") or {"statements": "n/a", "unit": "INR crore", "periods": []},
        "key_metrics": [], "findings": [], "flags": flags, "score": None, "unexplained": [], "data_gaps": [],
        "confidence": {"level": "MEDIUM", "reason": "Built in code from validated P3.1, P3.2, P3.3 and P2.3 cards; each carries its own data gaps."},
        "payload": {
            "integrity": {"status": status, "basis": f"P3.1 integrity_status {status}; unresolved RED/KILL: {', '.join(reds) or 'none'}",
                          "from_flags": reds, "concerns_beyond_flags": beyond, "citations": ["C:P3.1"]},
            "execution": {"score": score("P3.2"), "rubric_row": row("P3.2"), "hit_rate": p32.get("hit_rate"), "citations": ["C:P3.2"]},
            "transparency": {"score": trans, "rubric_row": (row("P3.3") or "") + (" (-1: no segment, customer or capacity disclosure, C:P1.2)" if opaque else ""),
                             "c_share": p33.get("c_share"), "citations": ["C:P3.3"]},
            "capital_allocation": {"score": score("P2.3"), "rubric_row": row("P2.3"), "citations": ["C:P2.3"]},
        },
    }
    write_json(rd / "cards" / "P3.4.json", card)
    P = card["payload"]
    (rd / "cards" / "P3.4.md").write_text(
        "# P3.4 Management scorecard (built in code)\n\n"
        f"- Integrity: {status} (C:P3.1); unresolved RED/KILL: {', '.join(reds) or 'none'}.\n"
        f"- Execution: {P['execution']['score']}/5, hit rate {P['execution']['hit_rate']} (C:P3.2).\n"
        f"- Transparency: {P['transparency']['score']}/5, evasive share {P['transparency']['c_share']} (C:P3.3).\n"
        f"- Capital allocation: {P['capital_allocation']['score']}/5 (C:P2.3).\n")
    v = validate.validate(key, "P3.4", rd.name)
    return {"valid": v["ok"], "errors": v["errors"][:5], "integrity": status, "execution": P["execution"]["score"]}


def after(key: str, group: str, run_id: str | None = None, full: bool = False, accept_degraded: bool = False) -> dict:
    """Close a group: validate its cards (compact errors), checkpoint, and set up the next group."""
    from ..analysis import decide  # noqa: PLC0415
    from ..cards import validate  # noqa: PLC0415
    rd = paths.run_dir(key, run_id)
    single = not any(g == group for g, _ in GROUPS)
    i = _group_index("B") if single else _group_index(group)
    out: dict = {"group": group, "validation": {}}
    bad = []
    for stage in _group_stages(group):
        for st in _parts(stage):
            if st == "P0.5":
                continue
            v = validate.validate(key, st, rd.name)
            out["validation"][st] = "valid" if v["ok"] else {"errors": v["errors"][:8], "more": max(0, len(v["errors"]) - 8)}
            if not v["ok"]:
                bad.append(st)
    if bad and not accept_degraded:
        out["next"] = (f"send these errors back to the worker for {bad} once; if still invalid, "
                       f"run `isr after {key} {group} --accept-degraded`")
        return out
    if bad:
        out["degraded"] = mark_degraded(key, group, rd.name)["degraded"]
    nxt = i + 1
    if group == "C":
        out["scorecard"] = scorecard(key, rd.name)
        nxt += 1
    if group != "P0.5":
        cp = decide.checkpoint(key, rd.name, full)
        out["checkpoint"] = {k: cp[k] for k in ("stop", "kills", "unresolved_red", "next") if k in cp}
        if cp.get("stop"):
            out["next"] = f"early stop ({cp.get('verdict')}): run `isr finish {key}`"
            return out
        if "run P3.1 alone" in cp.get("next", ""):
            out["next"] = f"spawn P3.1 alone, then run `isr after {key} P3.1`"
            out["spawn"] = [_spawn(key, rd, "P3.1")]
            return out
    if nxt >= len(GROUPS):
        out["next"] = f"run `isr finish {key}`"
        return out
    g, stages = GROUPS[nxt]
    out["next"] = f"spawn group {g} in one message, then run `isr after {key} {g}`"
    out["spawn"] = [_spawn(key, rd, st) for st in stages]
    return out


def mark_degraded(key: str, group: str, run_id: str | None = None) -> dict:
    """After one failed retry: record the invalid stages as DEGRADED and move on."""
    rd = paths.run_dir(key, run_id)
    deg = read_json(rd / "data" / "degraded.json", {}) or {}
    for stage in _group_stages(group):
        for st in _parts(stage):
            v = read_json(rd / "cards" / f"{st}.validation.json", {}) or {}
            if not v.get("ok"):
                deg[st] = {"errors": (v.get("errors") or [])[:5], "at": dt.datetime.now().isoformat(timespec="seconds")}
    write_json(rd / "data" / "degraded.json", deg)
    return {"degraded": sorted(deg)}


def finish(key: str, run_id: str | None = None) -> dict:
    """First call: decide and draft P6.1 from the decision. Second call (P6.1 completed): validate
    P6.1, decide again (applies a downgrade; upgrades are rejected) and write the report."""
    from ..analysis import decide  # noqa: PLC0415
    from ..cards import validate  # noqa: PLC0415
    from ..report import render  # noqa: PLC0415
    from . import registry  # noqa: PLC0415
    rd = paths.run_dir(key, run_id)
    p61 = rd / "cards" / "P6.1.json"
    if not p61.exists():
        d = decide.run(key, rd.name)
        meta = read_json(rd / "run.json") or {}
        draft = {
            "stage": "P6.1", "company": key, "run_id": rd.name, "as_of": meta.get("as_of"), "framework_version": config.framework_version(),
            "basis": {"statements": "n/a", "unit": "INR crore", "periods": []}, "key_metrics": [], "findings": [], "flags": [],
            "score": None, "unexplained": [], "data_gaps": [], "confidence": {"level": "MEDIUM", "reason": ""},
            "payload": {"reasons": [f"{r} (S:decision.reasons)" for r in d.get("reasons") or []], "downgrade": None,
                        "change_my_mind": [], "monitor": [],
                        "watchlist_entry": {"price": d.get("entry_price_for_hurdle"), "upgrade_evidence": ""}},
        }
        write_json(p61, draft)
        return {"decision": d, "draft": str(p61),
                "next": ("complete cards/P6.1.json per modules/P6.1-decision.md: rewrite `reasons` (3-5, cited), "
                         "fill `change_my_mind` (2-4) and `monitor` (5-8), set `downgrade` only if a gate missed something, "
                         f"confidence.reason; then run `isr finish {key}` again")}
    v = validate.validate(key, "P6.1", rd.name)
    if not v["ok"]:
        return {"valid": False, "errors": v["errors"][:8], "next": f"fix cards/P6.1.json, then `isr finish {key}` again"}
    d = decide.run(key, rd.name)
    out = render.render(key, rd.name)
    row = registry.update(key, rd.name)
    return {"verdict": d.get("verdict"), "conviction": d.get("conviction"), "downgraded_from": d.get("downgraded_from"),
            "rejected_upgrade": d.get("rejected_upgrade"), "reasons": d.get("reasons"), "entry_price_for_hurdle": d.get("entry_price_for_hurdle"),
            "early_stop": d.get("early_stop"), "report": str(out), "next_review": row.get("next_review")}
