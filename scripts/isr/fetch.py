"""Polite HTTP: one user agent, per-host pacing shared across processes, a content cache, and
strict checks on what came back. It never sends cookies, spoofed Origin/Referer headers or
anything else meant to get past a site's bot protection. A refused request is reported as
blocked so the caller can route it to the Chrome layer or the inbox instead."""
from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import httpx

from . import config, paths


class FetchError(Exception):
    def __init__(self, url: str, reason: str, status: int | None = None):
        super().__init__(f"{reason} ({status}) {url}")
        self.url, self.reason, self.status = url, reason, status


@dataclass
class Response:
    url: str
    status: int
    content: bytes
    content_type: str
    from_cache: bool

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content)


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.lower()


def _pace(host: str) -> None:
    rates = config.get("sources", "rate_limit_seconds") or {}
    wait = float(rates.get(host, rates.get("default", 2.5)))
    stamp = paths.cache_dir() / "hosts" / f"{host}.last"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    if stamp.exists():
        try:
            elapsed = time.time() - float(stamp.read_text() or 0)
            if elapsed < wait:
                time.sleep(wait - elapsed)
        except ValueError:
            pass
    stamp.write_text(str(time.time()))


def _cache_files(url: str) -> tuple[Path, Path]:
    h = hashlib.sha1(url.encode()).hexdigest()
    d = paths.cache_dir() / "http" / h[:2]
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{h}.body", d / f"{h}.json"


def _client() -> httpx.Client:
    t = config.get("sources", "timeouts_seconds") or {}
    return httpx.Client(
        headers={"User-Agent": config.get("sources", "user_agent"), "Accept-Language": "en-IN,en;q=0.9"},
        timeout=httpx.Timeout(t.get("read", 90), connect=t.get("connect", 15)),
        follow_redirects=True,
    )


def get(url: str, *, kind: str = "page", ttl_hours: float | None = None, use_cache: bool = True, retries: int = 2) -> Response:
    """GET with cache. kind='page' (HTML/JSON, short TTL) or 'pdf' (long TTL)."""
    body_f, meta_f = _cache_files(url)
    ttl = ttl_hours if ttl_hours is not None else (config.get("sources", f"cache_ttl_hours.{kind}") or 24)
    if use_cache and body_f.exists() and meta_f.exists():
        meta = json.loads(meta_f.read_text())
        if time.time() - meta["ts"] < ttl * 3600:
            return Response(url, meta["status"], body_f.read_bytes(), meta["content_type"], True)

    last_err: Exception | None = None
    for attempt in range(retries + 1):
        _pace(_host(url))
        try:
            with _client() as c:
                r = c.get(url)
        except httpx.HTTPError as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
            continue
        ctype = r.headers.get("content-type", "")
        if r.status_code in (401, 403) or (r.status_code == 200 and b"Access Denied" in r.content[:2000] and "html" in ctype):
            raise FetchError(url, "blocked", r.status_code)
        if r.status_code == 429 or r.status_code >= 500:
            last_err = FetchError(url, "server", r.status_code)
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise FetchError(url, "http_error", r.status_code)
        body_f.write_bytes(r.content)
        meta_f.write_text(json.dumps({"ts": time.time(), "status": r.status_code, "content_type": ctype, "final_url": str(r.url)}))
        return Response(str(r.url), r.status_code, r.content, ctype, False)
    raise FetchError(url, f"failed after retries: {last_err}")


def download_pdf(url: str, dest: Path) -> dict:
    """Download a PDF to dest. Raises FetchError('not_pdf') when the server returns a page instead
    (a login wall, a viewer page or a bot check), so it can be routed to the browser or inbox."""
    r = get(url, kind="pdf")
    max_mb = config.get("sources", "max_pdf_mb") or 120
    if len(r.content) > max_mb * 1024 * 1024:
        raise FetchError(url, "too_large", r.status)
    if not r.content.startswith(b"%PDF"):
        raise FetchError(url, "not_pdf", r.status)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return {"bytes": len(r.content), "sha256": hashlib.sha256(r.content).hexdigest(), "from_cache": r.from_cache}
