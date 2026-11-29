"""validate_card: a card is not accepted until it passes every check below.

1. Envelope matches schemas/card.schema.json; the stage's required payload keys are present.
2. Every citation resolves: D:<doc_id>#p<n> (doc in the index, page in range),
   S:<file>.<path> (value exists in data/<file>.json), C:<stage>#<id> (card and id exist).
3. A key metric cited to S: equals the computed value (within 0.5%): the model may not retype numbers.
4. Every `quote` appears on the page it cites (fuzzy match >= 90). Made-up quotes fail.
5. Flags carry evidence; scripted flags for this stage are all present; KILL flags from scripts
   cannot be resolved; a resolved flag needs a written resolution with a D: citation.
6. FACT and CLAIM findings cite a document or a computed number.
7. Data gaps list what was searched.
8. Narrative text has no filler phrases.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
from rapidfuzz import fuzz

from .. import config, paths
from ..collect.docs import load_index
from ..extract.pdf_pages import read_page
from ..util import read_json, write_json

_FILES = "spine|metrics|forensics|projections|valuation|decision|manifest|screener|peers"
CITE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?P<dk>[DW]):(?P<doc>[A-Z][A-Z0-9]*-[A-Za-z0-9_.\-]*[A-Za-z0-9])(?:#p(?P<page>\d+))?"
    r"|(?P<sk>S):(?P<path>(?:" + _FILES + r")\.[A-Za-z0-9_.\-]*[A-Za-z0-9])"
    r"|(?P<ck>C):(?P<card>P\d\.\d)(?:#(?P<cid>[A-Za-z0-9_\-]+))?)"
)


def parse_cite(m: re.Match) -> tuple[str, str, str | None]:
    if m.group("dk"):
        return m.group("dk"), m.group("doc"), m.group("page")
    if m.group("sk"):
        return "S", m.group("path"), None
    return "C", m.group("card"), m.group("cid")
BANNED = ["well-positioned", "well positioned", "poised to", "robust growth", "strong fundamentals", "capitalise on",
          "capitalize on", "leverage synergies", "leveraging synergies", "best-in-class", "world-class", "going forward, the company",
          "remains to be seen", "it is worth noting", "in conclusion"]

REQUIRED_PAYLOAD = {
    "P1.1": ["market", "structure", "cyclicality", "supply_side", "policy_dependence", "industry_growth", "company_share"],
    "P1.2": ["business_type", "segments", "revenue_drivers", "customer_concentration", "targets_register"],
    "P2.1": ["explanations"],
    "P2.2": ["auditor", "caro", "contingent_liabilities", "related_party_revenue", "normalised_earnings", "checks_from_notes"],
    "P2.3": ["leverage", "maturities", "sources_uses_review", "capex_track_record", "acquisitions", "dilution"],
    "P3.1": ["integrity_status", "promoter_holding", "pledge", "insider_trades", "related_parties", "auditor_history",
             "director_exits", "remuneration", "regulatory", "ratings_history", "group_structure", "fund_use"],
    "P3.2": ["register", "hit_rate", "delivery_ratio", "silent_drops", "quarters_covered"],
    "P3.3": ["calls_held", "topics", "qa", "c_share", "repeated_questions", "tone_shifts"],
    "P3.4": ["integrity", "execution", "transparency", "capital_allocation"],
    "P4.1": ["peers", "position", "share_claims"],
    "P4.2": ["sources"],
    "P4.3": ["moat_score", "rating", "trend", "proven_sources", "breakers"],
    "P5.1": ["risks", "failure_paths"],
    "P5.2": ["assumptions_summary", "checks_review", "justification"],
    "P5.3": ["interpretation", "liquidity", "surveillance"],
    "P6.1": ["reasons", "change_my_mind", "monitor", "downgrade"],
}
DATA_FILES = ("spine", "metrics", "forensics", "projections", "valuation", "decision", "manifest", "screener", "peers")


def _iter_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _iter_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _iter_strings(v)


def _num(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    return None


class Resolver:
    def __init__(self, key: str, rd: Path):
        self.key, self.rd = key, rd
        self.index = load_index(key)
        self._data: dict[str, dict] = {}

    def data(self, name):
        if name not in self._data:
            self._data[name] = read_json(self.rd / "data" / f"{name}.json", {}) or {}
        return self._data[name]

    def resolve(self, kind: str, ref: str, frag: str | None):
        """Returns (ok, value_or_reason)."""
        if kind in ("D", "W"):
            if ref not in self.index:
                return False, f"document {ref} is not in the index"
            if frag is None:
                return True, None
            if not frag.isdigit():
                return False, f"page '{frag}' is not a number"
            pages = self.index[ref].get("pages") or 0
            if not (1 <= int(frag) <= pages):
                return False, f"page {frag} outside 1..{pages} of {ref}"
            return True, None
        if kind == "S":
            parts = ref.split(".")
            if parts[0] not in DATA_FILES:
                return False, f"unknown data file '{parts[0]}'"
            node = self.data(parts[0])
            rest = parts[1:]
            if parts[0] == "metrics" and rest:
                if rest[0] in node.get("summary", {}):
                    node, rest = node["summary"], rest
                elif rest[0] in node.get("per_year", {}):
                    node = node["per_year"]
            if parts[0] == "spine" and rest and rest[0] in node.get("lines", {}):
                node = node["lines"]
            for p in rest:
                if isinstance(node, dict) and p in node:
                    node = node[p]
                elif isinstance(node, list) and p.isdigit() and int(p) < len(node):
                    node = node[int(p)]
                else:
                    return False, f"path {ref} not found"
            return True, node
        if kind == "C":
            card = read_json(self.rd / "cards" / f"{ref}.json")
            if not card:
                return False, f"card {ref} not found"
            if frag:
                ids = {x.get("id") for x in card.get("findings", []) + card.get("flags", [])}
                if frag not in ids and f"{frag}" not in json.dumps(card.get("payload", {})):
                    return False, f"id {frag} not in card {ref}"
            return True, None
        return False, f"unknown citation kind {kind}"


def validate(key: str, stage: str, run_id: str | None = None) -> dict:
    rd = paths.run_dir(key, run_id)
    path = rd / "cards" / f"{stage}.json"
    errors, warnings = [], []
    try:
        card = json.loads(path.read_text())
    except FileNotFoundError:
        return {"ok": False, "errors": [f"{path} not found"]}
    except json.JSONDecodeError as e:
        return {"ok": False, "errors": [f"invalid JSON: {e}"]}

    schema = json.loads((paths.SKILL_ROOT / "schemas" / "card.schema.json").read_text())
    for e in jsonschema.Draft202012Validator(schema).iter_errors(card):
        errors.append(f"schema: {'/'.join(str(p) for p in e.path)}: {e.message}")
    if card.get("stage") != stage:
        errors.append(f"card.stage is {card.get('stage')}, expected {stage}")
    for k in REQUIRED_PAYLOAD.get(stage, []):
        if k not in (card.get("payload") or {}):
            errors.append(f"payload missing '{k}'")

    R = Resolver(key, rd)

    # 2. every citation anywhere in the card resolves
    seen = set()
    for s in _iter_strings(card):
        for m in CITE.finditer(s):
            c = m.group(0)
            if c in seen:
                continue
            seen.add(c)
            ok, why = R.resolve(*parse_cite(m))
            if not ok:
                errors.append(f"citation {c}: {why}")

    # 3. key metrics cited to S: must equal the computed value
    for km in card.get("key_metrics", []):
        src = str(km.get("source", ""))
        m = CITE.match(src)
        if not m:
            errors.append(f"key_metric '{km.get('name')}' has no citation source")
            continue
        kind, ref, frag = parse_cite(m)
        if kind == "S":
            ok, val = R.resolve("S", ref, frag)
            if ok and _num(val) is not None and _num(km.get("value")) is not None:
                a, b = _num(km["value"]), _num(val)
                if abs(a - b) > max(0.01, 0.005 * abs(b)) and abs(a - b * 100) > max(0.05, 0.005 * abs(b * 100)):
                    errors.append(f"key_metric '{km.get('name')}' = {a} but {src} = {b}")

    # 4. quotes must be on the cited page
    def check_quote(q, cites, where):
        pages = [(m.group("doc"), int(m.group("page"))) for c in cites for m in [CITE.match(c)] if m and m.group("dk") and m.group("page")]
        if not pages:
            errors.append(f"{where}: quote has no D: page citation")
            return
        nq = " ".join(q.lower().split())
        best = 0
        for doc, pg in pages:
            text = " ".join(read_page(key, doc, pg).lower().split())
            best = max(best, fuzz.partial_ratio(nq, text) if text else 0)
        if best < 90:
            errors.append(f"{where}: quote not found on cited page (match {best:.0f}/100): \"{q[:80]}\"")

    for f in card.get("findings", []):
        cites = f.get("citations", [])
        if f.get("quote"):
            check_quote(f["quote"], cites, f"finding {f.get('id')}")
        kinds = {parse_cite(CITE.match(c))[0] for c in cites if CITE.match(c)}
        if f.get("type") in ("FACT", "CLAIM") and not kinds & {"D", "S", "W"}:
            errors.append(f"finding {f.get('id')} ({f.get('type')}) needs a D: or S: citation")
        if f.get("type") == "CLAIM" and not kinds & {"D", "W"}:
            errors.append(f"finding {f.get('id')} is a CLAIM (management said it) and must cite the document")
    for item in _quoted_items(card.get("payload")):
        check_quote(item["quote"], item.get("citations") or ([item["citation"]] if item.get("citation") else []), f"payload quote '{item.get('id') or item.get('source') or ''}'")

    # 5. flags
    th = config.load("thresholds")
    scripted = [f for f in (read_json(rd / "data" / "forensics.json", {}) or {}).get("flags", []) if f.get("card") == stage]
    card_flags = {f.get("id"): f for f in card.get("flags", [])}
    for sf in scripted:
        cf = card_flags.get(sf["id"])
        if not cf:
            errors.append(f"scripted flag {sf['id']} ({sf['severity']}) missing from the card; carry it over (resolve it only with evidence)")
        elif sf["severity"] == "KILL" and cf.get("resolved"):
            errors.append(f"scripted KILL flag {sf['id']} cannot be resolved by a worker")
        elif cf.get("severity") != sf["severity"] and not cf.get("resolved"):
            errors.append(f"flag {sf['id']} severity changed from {sf['severity']} to {cf.get('severity')}")
    for f in card.get("flags", []):
        tk = f.get("threshold_key")
        if tk and config.get("thresholds", tk) is None:
            warnings.append(f"flag {f.get('id')}: threshold_key '{tk}' not in thresholds.yaml")
        if f.get("resolved"):
            rc = f.get("resolution_citations") or []
            if not f.get("resolution") or not any(c.startswith(("D:", "W:")) for c in rc):
                errors.append(f"flag {f.get('id')} is marked resolved without a written resolution citing a document")

    if stage == "P5.1":
        _check_p51(card.get("payload") or {}, card.get("flags", []), errors)

    # 6/7. gaps and score
    for g in card.get("data_gaps", []):
        if not g.get("searched"):
            errors.append(f"data gap '{g.get('item')}' does not say what was searched")
    sc = card.get("score")
    if sc and sc.get("value") is not None and not sc.get("rubric_row"):
        errors.append("score given without the rubric row it matched")

    # 8. filler
    for s in _iter_strings({"f": card.get("findings"), "p": card.get("payload")}):
        low = s.lower()
        for b in BANNED:
            if b in low:
                warnings.append(f"filler phrase '{b}' in: \"{s[:80]}\"")

    res = {"ok": not errors, "stage": stage, "errors": errors, "warnings": warnings,
           "citations_checked": len(seen), "framework_version": config.framework_version()}
    write_json(rd / "cards" / f"{stage}.validation.json", res)
    return res


def _check_p51(payload: dict, flags: list, errors: list) -> None:
    """K-RISK flags may not restate what the gates already test (price, returns, cash conversion,
    leverage: G4/G5), or the same problem is penalised twice. A failure path is `visible_now`
    only when a numeric trigger has been crossed by a cited current value."""
    risks = {r.get("id"): r for r in payload.get("risks", []) if isinstance(r, dict)}
    for f in flags:
        fid = str(f.get("id") or "")
        if not fid.startswith("K-RISK-"):
            continue
        r = risks.get(fid[len("K-RISK-"):])
        if r is None:
            errors.append(f"flag {fid}: no risk with id '{fid[len('K-RISK-'):]}' in payload.risks")
        elif "valuation" in str(r.get("category", "")).lower():
            errors.append(f"flag {fid}: a valuation risk is tested by the price gate (G5); keep it in the register, not as a RED flag")
        elif r.get("gated_metric_only"):
            errors.append(f"flag {fid}: rests only on a metric the quality floor already tests (G4); keep it in the register, not as a RED flag")
    for fp in payload.get("failure_paths", []):
        if not isinstance(fp, dict) or not fp.get("visible_now"):
            continue
        trig, cur = fp.get("trigger"), fp.get("current_value")
        if not (isinstance(trig, str) and re.search(r"\d", trig)) or _num(cur) is None:
            errors.append(f"failure path {fp.get('id')}: visible_now needs a numeric `trigger` and the numeric `current_value` that crossed it")
        elif not CITE.search(str(fp.get("current_reading", ""))):
            errors.append(f"failure path {fp.get('id')}: visible_now needs a cited `current_reading`")


def _quoted_items(obj):
    """Payload items that carry a `quote` with citations (e.g. moat claims, say-do statements)."""
    if isinstance(obj, dict):
        if obj.get("quote") and (obj.get("citations") or obj.get("citation")):
            yield obj
        for v in obj.values():
            yield from _quoted_items(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _quoted_items(v)
