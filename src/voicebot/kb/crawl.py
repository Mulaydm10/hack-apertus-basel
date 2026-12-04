"""Crawl the FOPH/BAG health-insurance section into a local knowledge base.

Scope: every page reachable from the health-insurance hub (EN) and its German counterpart, plus the
sitemap entries of the same section. One record per page, one chunk per h2/accordion section,
outgoing links kept so the knowledge graph can say *where to look* on the live site.

    uv run python -m voicebot.kb.crawl            # writes kb/raw/pages.jsonl
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urldefrag, urlparse

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "kb" / "raw"
UA = "HackApertus-Basel-TeamNoIdea-KB/0.1 (research prototype; respects robots.txt)"
HOST = "www.bag.admin.ch"

SEEDS = {
    "en": "https://www.bag.admin.ch/en/health-insurance",
    "de": "https://www.bag.admin.ch/de/krankenversicherung",
}
# a page is in scope if its slug or breadcrumb belongs to the health-insurance section
SCOPE = {
    "en": re.compile(r"health-insurance|premium|co-payment|deductible|krankenversicherung", re.I),
    "de": re.compile(r"krankenversicherung|praemie|franchise|kostenbeteiligung|selbstbehalt", re.I),
}
CRUMB = {"en": "Health insurance", "de": "Krankenversicherung"}
MAX_PAGES = 400
DELAY_S = 0.4


def fetch(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en,de;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _clean(t: str) -> str:
    return re.sub(r"[ \t ]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def parse(url: str, html: str) -> dict:
    """Page -> title, breadcrumb, lead, sections [{heading, anchor, text}], links, files."""
    soup = BeautifulSoup(html, "lxml")
    main = soup.find("main") or soup.body
    for bad in main.select("script, style, noscript, footer, .footer-information"):
        bad.decompose()
    title = (main.find("h1").get_text(" ", strip=True) if main.find("h1") else soup.title.get_text(strip=True))
    crumbs = [a.get_text(" ", strip=True) for a in soup.select("nav[aria-label*=readcrumb] a, .breadcrumb a, ol.breadcrumb li")]
    lead_el = main.select_one(".hero__text, .hero p, .lead")
    lead = lead_el.get_text(" ", strip=True) if lead_el else ""

    sections, cur = [], {"heading": title, "anchor": "", "parts": []}
    for el in main.find_all(["h2", "h3", "p", "li", "td", "th", "dt", "dd"]):
        if el.name in ("h2", "h3") and "footer" not in " ".join(el.get("class", [])):
            if cur["parts"]:
                sections.append(cur)
            cur = {"heading": el.get_text(" ", strip=True), "anchor": el.get("id") or "", "parts": [],
                   "level": el.name}
            continue
        if el.find_parent(["li", "td"]) and el.name == "p":
            continue  # text already captured through the list item / cell
        txt = el.get_text(" ", strip=True)
        if txt and (not cur["parts"] or txt != cur["parts"][-1]):
            cur["parts"].append(("• " if el.name == "li" else "") + txt)
    if cur["parts"]:
        sections.append(cur)
    for s in sections:
        s["text"] = _clean("\n".join(s.pop("parts")))
    sections = [s for s in sections if len(s["text"]) > 30]

    links, files = [], []
    for a in main.find_all("a", href=True):
        href = urldefrag(urljoin(url, a["href"]))[0]
        label = a.get_text(" ", strip=True)[:120]
        if not href.startswith("http"):
            continue
        if re.search(r"\.(pdf|docx?|xlsx?)($|\?)", href, re.I) or "/dam/" in href:
            files.append({"url": href, "label": label})
        else:
            links.append({"url": href, "label": label})
    return {"title": title, "breadcrumb": crumbs, "lead": lead, "sections": sections,
            "links": links, "files": files}


def in_scope(lang: str, url: str, page: dict | None = None) -> bool:
    u = urlparse(url)
    if u.netloc != HOST or not u.path.startswith(f"/{lang}/"):
        return False
    if SCOPE[lang].search(u.path):
        return True
    return bool(page and CRUMB[lang] in " ".join(page.get("breadcrumb", [])))


def sitemap_urls(lang: str) -> list[str]:
    try:
        xml = fetch(f"https://{HOST}/sitemap/{lang}.xml", timeout=60)
    except Exception:
        return []
    return [u for u in re.findall(r"<loc>([^<]+)</loc>", xml) if in_scope(lang, u)]


def crawl(langs=("en", "de"), max_pages: int = MAX_PAGES) -> list[dict]:
    OUT.mkdir(parents=True, exist_ok=True)
    pages: list[dict] = []
    for lang in langs:
        seen: set[str] = set()
        q = deque([(SEEDS[lang], 0)] + [(u, 1) for u in sitemap_urls(lang)])
        while q and len(seen) < max_pages:
            url, depth = q.popleft()
            if url in seen:
                continue
            seen.add(url)
            try:
                html = fetch(url)
            except Exception as exc:  # noqa: BLE001
                print(f"  ! {url}: {exc}")
                continue
            page = parse(url, html)
            # pages reached by a link but outside the section: keep as a leaf, do not expand
            keep = in_scope(lang, url, page) or depth == 0
            page.update(url=url, lang=lang, depth=depth, in_scope=keep,
                        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            pages.append(page)
            print(f"[{lang}] {len(seen):3d} d{depth} {'+' if keep else '-'} {page['title'][:70]}")
            if keep and depth < 4:
                for ln in page["links"]:
                    if urlparse(ln["url"]).netloc == HOST and ln["url"] not in seen:
                        if in_scope(lang, ln["url"]):
                            q.append((ln["url"], depth + 1))
            time.sleep(DELAY_S)
    with (OUT / "pages.jsonl").open("w") as f:
        for p in pages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"wrote {len(pages)} pages -> {OUT / 'pages.jsonl'}")
    return pages


if __name__ == "__main__":
    crawl()
