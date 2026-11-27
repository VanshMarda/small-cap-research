"""Crawl the investor-relations part of the company's own website for filed PDFs.

SEBI LODR Regulation 46 requires listed companies to publish results, annual reports,
shareholding patterns, call transcripts, presentations, credit ratings and policies on their
website, so this is often the most complete tier-1 source. The crawl stays on the company's
domain, follows only investor-looking links, respects robots.txt and is depth/page limited.
Pages that render their links with JavaScript are reported as `needs_browser` so the Chrome
layer can read them instead."""
from __future__ import annotations

import hashlib
import re
import urllib.parse
import urllib.robotparser
from collections import deque

from bs4 import BeautifulSoup

from .. import config, fetch

SKIP_EXT = re.compile(r"\.(jpg|jpeg|png|gif|svg|webp|mp4|mp3|zip|rar|docx?|xlsx?|pptx?|css|js)(\?|$)", re.I)


def _registrable(host: str) -> str:
    parts = host.lower().split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "net", "org", "gov", "ac") and parts[-1] == "in":
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _robots(root: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = fetch.get(urllib.parse.urljoin(root, "/robots.txt"))
        rp.parse(r.text.splitlines())
        return rp
    except Exception:
        return None


def _context(a) -> str:
    """Anchor text plus the nearest heading/row text, which often holds the year or quarter."""
    bits = [a.get_text(" ", strip=True), a.get("title") or ""]
    for parent in a.parents:
        if parent.name in ("tr", "li"):
            # use the row's text only when the row holds just this link (a table of filings);
            # a list of many links would lend every link its neighbours' words
            if len(parent.find_all("a")) == 1:
                bits.append(parent.get_text(" ", strip=True)[:200])
            break
    h = a.find_previous(re.compile(r"^h[1-5]$"))
    if h:
        bits.append(h.get_text(" ", strip=True)[:120])
    return " | ".join(b for b in bits if b)


def _label(host: str) -> str:
    """'www.garwarefibres.com' -> 'garwarefibres'"""
    return _registrable(host).split(".")[0]


def _sibling(host: str, root_label: str, name_tokens: list[str]) -> bool:
    """A different domain that belongs to the same company: it shares a 6+ letter prefix with the
    original domain (garwareropes / garwarefibres) or contains the company's first name word."""
    lab = _label(host)
    if not lab or lab == root_label:
        return False
    if _registrable(host).split(".", 1)[-1] not in ("com", "in", "co.in", "net", "org", "net.in", "org.in"):
        return False  # country sites (.cl, .no ...) of the same group rarely host Indian filings
    common = 0
    for a, b in zip(lab, root_label):
        if a != b:
            break
        common += 1
    return common >= 6 or any(t in lab for t in name_tokens)


def _swap_host(url: str, host: str) -> str:
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(("https", host, p.path, p.query, ""))


def crawl(website: str, company_name: str | None = None) -> dict:
    cfg = config.get("sources", "company_site") or {}
    kw = [k.lower() for k in cfg.get("keywords", [])]
    max_depth, max_pages = cfg.get("max_depth", 3), cfg.get("max_pages", 120)
    if not website.startswith("http"):
        website = "https://" + website
    root_label = _label(urllib.parse.urlsplit(website).netloc)
    name_tokens = [w.lower() for w in re.findall(r"[A-Za-z]{5,}", company_name or "")[:1]]
    allowed = {_registrable(urllib.parse.urlsplit(website).netloc)}
    robots = _robots(website)
    ua = config.get("sources", "user_agent")

    seen, pdfs, visited, needs_browser, errors, shells = set(), {}, [], [], [], []
    root_hash = None
    investor_pages: list[str] = []
    queue = deque([(website, 0)])
    while queue and len(visited) < max_pages and len(seen) < 2 * max_pages:  # cap total requests too
        url, depth = queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        if robots and _registrable(urllib.parse.urlsplit(url).netloc) == _registrable(urllib.parse.urlsplit(website).netloc) and not robots.can_fetch(ua, url):
            continue
        try:
            r = fetch.get(url)
        except fetch.FetchError as e:
            errors.append({"url": url, "error": e.reason, "status": e.status})
            if depth == 0 or e.reason == "blocked":
                needs_browser.append(url)  # the site refuses scripts: the Chrome layer reads it
            continue
        if depth == 0:
            allowed.add(_registrable(urllib.parse.urlsplit(r.url).netloc))  # follow a redirect to a new domain
        if "pdf" in r.content_type or r.content[:4] == b"%PDF":
            pdfs.setdefault(url, {"url": url, "context": "", "found_on": url})
            continue
        if "html" not in r.content_type:
            continue
        h = hashlib.md5(r.content).hexdigest()
        if root_hash is None:
            root_hash = h
        elif h == root_hash:
            # The server returned the homepage for an inner address (a shell domain). Try the
            # same path on the company's sibling domains instead.
            shells.append(url)
            for dom in allowed:
                cand = _swap_host(url, "www." + dom if not dom.startswith("www.") else dom)
                if cand not in seen:
                    queue.appendleft((cand, depth))
            continue
        visited.append(url)
        soup = BeautifulSoup(r.text, "lxml")
        anchors = soup.find_all("a", href=True)
        if depth == 0 and len(anchors) < 8:
            needs_browser.append(url)
        for a in anchors:
            href = urllib.parse.urljoin(r.url, a["href"].strip())
            parts = urllib.parse.urlsplit(href)
            if parts.scheme not in ("http", "https") or SKIP_EXT.search(parts.path):
                continue
            reg = _registrable(parts.netloc)
            if reg not in allowed:
                if _sibling(parts.netloc, root_label, name_tokens):
                    allowed.add(reg)
                elif parts.path.lower().endswith(".pdf") and any(k in (_context(a) + parts.path).lower() for k in kw):
                    # a filing hosted elsewhere (exchange, CDN) but linked from the company's IR page
                    pdfs.setdefault(href, {"url": href, "context": _context(a), "found_on": r.url})
                    continue
                else:
                    continue
            href = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))
            ctx = _context(a)
            if parts.path.lower().endswith(".pdf"):
                pdfs.setdefault(href, {"url": href, "context": ctx, "found_on": r.url})
                continue
            blob = (ctx + " " + parts.path).lower()
            if depth < max_depth and any(k in blob for k in kw):
                queue.append((href, depth + 1))
                investor_pages.append(href)
        # An investor page with no PDF links and few anchors is probably rendered by JavaScript.
        if depth >= 1 and not any(p["found_on"] == r.url for p in pdfs.values()) and len(anchors) < 15 and any(k in r.url.lower() for k in kw):
            needs_browser.append(r.url)
    if not pdfs:
        # Nothing found by script: hand the investor pages (or the site) to the Chrome layer.
        needs_browser.extend(investor_pages[:5] or [website])
    elif len(pdfs) >= 10:
        needs_browser = []  # the script read the site; the browser is not needed for it
    needs_browser = sorted(set(needs_browser))[:10]
    return {"website": website, "domains": sorted(allowed), "pages_visited": len(visited), "shell_pages": len(shells),
            "pdfs": list(pdfs.values()), "needs_browser": needs_browser, "errors": errors[:30]}
