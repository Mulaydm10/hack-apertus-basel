"""Crawl the customer-facing parts of css.ch (DE) with the same parser as the BAG crawl.

robots.txt (checked 2026-12-04): everything allowed except /content/css/* and two JSON endpoints.
Scope: insurance pages (richtig-versichert) and self-service how-tos (schnell-erledigt). Health magazine,
jobs, investor and provider pages are left out: callers don't ask the voicebot about them.

    uv run python -m voicebot.kb.crawl_css
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

from .crawl import fetch, parse

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "kb" / "raw" / "css_pages.jsonl"
SITEMAP = "https://www.css.ch/de.sitemap.xml"
KEEP = re.compile(r"/de/privatkunden/(richtig-versichert|schnell-erledigt)(/|\.html)")
SKIP = re.compile(r"/content/css/|weitere-versicherungen/(haftpflicht|hausrat|gebaeude|rechtsschutz)|/erfolgreich|/bestaetigung|/danke")


def urls() -> list[str]:
    req = urllib.request.Request(SITEMAP, headers={"User-Agent": "Mozilla/5.0 (hackathon research crawler)"})
    xml = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    out = [u for u in re.findall(r"<loc>([^<]+)</loc>", xml) if KEEP.search(u) and not SKIP.search(u)]
    return sorted(dict.fromkeys(out))


def crawl(delay: float = 0.6) -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with OUT.open("w") as f:
        for u in urls():
            try:
                p = parse(u, fetch(u))
            except Exception as e:  # noqa: BLE001
                print("skip", u, type(e).__name__)
                continue
            if not p.get("sections"):
                continue
            p.update(url=u, in_scope=True, depth=0, lang="de", source="css", fetched_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
            n += 1
            time.sleep(delay)
    print("css pages:", n, "->", OUT)
    return n


if __name__ == "__main__":
    crawl()
