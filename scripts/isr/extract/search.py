"""Search the per-page text of a company's documents. Stage workers find pages only through this,
so every page they read (and cite) is one they located deliberately.

Query syntax: space-separated terms are ANDed on the same page; "quoted phrases" match exactly;
a term starting with re: is a regular expression (re:contingent\\s+liabilit).
"""
from __future__ import annotations

import re
import shlex

from .. import paths
from ..collect.docs import load_index


def _compile(query: str) -> list[re.Pattern]:
    pats = []
    for tok in shlex.split(query):
        if tok.startswith("re:"):
            pats.append(re.compile(tok[3:], re.I))
        else:
            words = [re.escape(w) for w in tok.split()]
            pats.append(re.compile(r"\s+".join(words), re.I))
    return pats


def search(key: str, query: str, doc_types: list[str] | None = None, doc_ids: list[str] | None = None,
           any_term: bool = False, limit: int = 25, context: int = 220) -> list[dict]:
    pats = _compile(query)
    idx = load_index(key)
    hits = []
    for doc_id, rec in sorted(idx.items(), key=lambda kv: kv[1].get("period") or "", reverse=True):
        if doc_types and rec.get("type") not in doc_types:
            continue
        if doc_ids and doc_id not in doc_ids:
            continue
        tdir = paths.docs_dir(key) / "text" / doc_id
        for f in sorted(tdir.glob("page_*.txt")):
            text = f.read_text(errors="replace")
            matches = [p.search(text) for p in pats]
            ok = any(matches) if any_term else all(matches)
            if not ok:
                continue
            first = next(m for m in matches if m)
            a, b = max(0, first.start() - context), min(len(text), first.end() + context)
            score = sum(len(p.findall(text)) for p in pats)
            hits.append({"doc_id": doc_id, "type": rec.get("type"), "period": rec.get("period"),
                         "page": int(f.stem.split("_")[1]), "score": score,
                         "snippet": " ".join(text[a:b].split())})
    hits.sort(key=lambda h: -h["score"])
    return hits[:limit]
