"""Live web tool: read an official page *now*, so answers are checked against the current site.

Only official, allow-listed hosts are fetched. Results are cached for an hour, and each section is
compared with the crawled copy, so the agent can say "this page changed since our index".
"""
from __future__ import annotations

import hashlib
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from .crawl import fetch, parse

ROOT = Path(__file__).resolve().parents[3]
ALLOWED = {"www.bag.admin.ch", "www.priminfo.admin.ch", "www.ch.ch", "www.fedlex.admin.ch",
           "www.css.ch", "www.kvg.org", "www.om-kv.ch"}
TTL_S = 3600
_cache: dict[str, tuple[float, dict]] = {}


def allowed(url: str) -> bool:
    return urlparse(url).netloc in ALLOWED


def read_live(url: str, anchor: str | None = None) -> dict:
    """Fetch and parse a page; return its sections (or the one under `anchor`) plus freshness info."""
    if not allowed(url):
        return {"ok": False, "url": url, "error": "host not on the official allow-list"}
    now = time.time()
    if url in _cache and now - _cache[url][0] < TTL_S:
        page = _cache[url][1]
        cached = True
    else:
        try:
            page = parse(url, fetch(url, timeout=12))
        except Exception as exc:  # noqa: BLE001  - never break a turn because a site is slow
            return {"ok": False, "url": url, "error": f"{type(exc).__name__}: {exc}"[:200]}
        page["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _cache[url] = (now, page)
        cached = False
    secs = page["sections"]
    if anchor:
        secs = [s for s in secs if s.get("anchor") == anchor] or secs
    changed = _changed_since_index(url, secs)
    return {"ok": True, "url": url, "title": page["title"], "fetched_at": page["fetched_at"], "cached": cached,
            "sections": [{"heading": s["heading"], "anchor": s.get("anchor", ""), "text": s["text"][:2500]}
                         for s in secs[:8]],
            "changed_since_index": changed}


def _changed_since_index(url: str, secs: list[dict]) -> list[str]:
    db = ROOT / "kb" / "index.sqlite"
    if not db.exists():
        return []
    con = sqlite3.connect(db)
    old = {a: h for a, h in con.execute("SELECT anchor, text_hash FROM chunks WHERE url=?", (url,))}
    con.close()
    out = []
    for s in secs:
        a = s.get("anchor", "")
        if a and a in old and hashlib.sha1(s["text"].encode()).hexdigest() != old[a]:
            out.append(a)
    return out
