"""Build the searchable knowledge base and the knowledge graph from kb/raw/pages.jsonl.

Outputs (all under kb/):
  index.sqlite   chunks table + FTS5 full-text index (BM25), one chunk per page section
  graph.json     nodes (page, section, concept, external, file) and typed edges

Graph edges:
  page -HAS_SECTION-> section          section -MENTIONS-> concept (weighted)
  page -LINKS_TO-> page | external     page -HAS_FILE-> file
  page -ABOUT-> concept (aggregated)   concept -RELATED-> concept
The graph answers "where on the live site should I look for X" (kb.search.where_to_look).

    uv run python -m voicebot.kb.build
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

from .concepts import CONCEPTS, RELATED, concepts_in

ROOT = Path(__file__).resolve().parents[3]
KB = ROOT / "kb"
# boilerplate sections that exist on every page and carry no knowledge
SKIP_HEADINGS = {"federal office of public health foph", "bundesamt fur gesundheit bag",
                 "bundesamt für gesundheit bag", "contact", "kontakt", "share", "teilen"}
MAX_CHUNK = 1800


def _id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def chunks_of(page: dict) -> list[dict]:
    out = []
    if page.get("lead"):
        out.append({"heading": page["title"], "anchor": "", "text": page["lead"]})
    for s in page["sections"]:
        if s["heading"].strip().lower() in SKIP_HEADINGS:
            continue
        text = s["text"]
        # long sections are split on paragraph boundaries so a citation stays precise
        while len(text) > MAX_CHUNK:
            cut = text.rfind("\n", 0, MAX_CHUNK)
            cut = cut if cut > 400 else MAX_CHUNK
            out.append({"heading": s["heading"], "anchor": s.get("anchor", ""), "text": text[:cut]})
            text = text[cut:].lstrip()
        out.append({"heading": s["heading"], "anchor": s.get("anchor", ""), "text": text})
    return [c for c in out if len(c["text"]) > 30]


def build() -> dict:
    pages = []
    for raw in ("pages.jsonl", "css_pages.jsonl"):  # BAG (federal authority) + CSS (the insurer)
        f = KB / "raw" / raw
        if f.exists():
            pages += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    for p in pages:
        p["source"] = "css" if "css.ch" in urlparse(p["url"]).netloc else "bag"
        p.setdefault("in_scope", True)
        p.setdefault("links", []); p.setdefault("files", [])
    # de-duplicate by URL (sitemap and links can both reach a page)
    pages = list({p["url"]: p for p in pages}.values())
    in_scope = [p for p in pages if p.get("in_scope")]
    urls = {p["url"] for p in in_scope}

    db_path = KB / "index.sqlite"
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    db.executescript("""
        CREATE TABLE chunks(id TEXT PRIMARY KEY, url TEXT, anchor TEXT, lang TEXT, page_title TEXT,
                            heading TEXT, text TEXT, concepts TEXT, fetched_at TEXT, text_hash TEXT);
        CREATE VIRTUAL TABLE chunks_fts USING fts5(page_title, heading, text, content='chunks',
                            content_rowid='rowid', tokenize='unicode61 remove_diacritics 2');
        CREATE TABLE pages(url TEXT PRIMARY KEY, lang TEXT, title TEXT, lead TEXT, fetched_at TEXT,
                           n_chunks INT, concepts TEXT);
    """)

    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    about: dict[str, Counter] = defaultdict(Counter)

    for cid, c in CONCEPTS.items():
        nodes[f"concept:{cid}"] = {"id": f"concept:{cid}", "type": "concept", "label": c["label"]}
    for a, b in RELATED:
        edges.append({"src": f"concept:{a}", "dst": f"concept:{b}", "type": "RELATED"})

    n_chunks = 0
    for p in in_scope:
        pid = f"page:{p['url']}"
        nodes[pid] = {"id": pid, "type": "page", "label": p["title"], "url": p["url"], "lang": p["lang"],
                      "source": p["source"]}
        sid = f"source:{p['source']}"
        nodes.setdefault(sid, {"id": sid, "type": "publisher", "label": {"bag": "Federal Office of Public Health (BAG)",
                                                                          "css": "CSS Versicherung"}[p["source"]]})
        edges.append({"src": pid, "dst": sid, "type": "PUBLISHED_BY"})
        page_concepts: Counter = Counter()
        cks = chunks_of(p)
        for i, c in enumerate(cks):
            cid = _id(p["url"], c["anchor"], str(i))
            hits = concepts_in(f"{p['title']} {c['heading']} {c['text']}")
            page_concepts.update(hits)
            db.execute("INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (cid, p["url"], c["anchor"], p["lang"], p["title"], c["heading"], c["text"],
                        json.dumps(hits), p["fetched_at"], hashlib.sha1(c["text"].encode()).hexdigest()))
            sid = f"section:{cid}"
            nodes[sid] = {"id": sid, "type": "section", "label": c["heading"], "url": p["url"],
                          "anchor": c["anchor"], "lang": p["lang"]}
            edges.append({"src": pid, "dst": sid, "type": "HAS_SECTION"})
            for con, w in hits.items():
                edges.append({"src": sid, "dst": f"concept:{con}", "type": "MENTIONS", "w": w})
            n_chunks += 1
        about[pid] = page_concepts
        for con, w in page_concepts.most_common(6):
            edges.append({"src": pid, "dst": f"concept:{con}", "type": "ABOUT", "w": round(w, 2)})
        db.execute("INSERT INTO pages VALUES (?,?,?,?,?,?,?)",
                   (p["url"], p["lang"], p["title"], p.get("lead", ""), p["fetched_at"], len(cks),
                    json.dumps(dict(page_concepts.most_common(8)))))
        for ln in p["links"]:
            u = ln["url"]
            if u in urls:
                edges.append({"src": pid, "dst": f"page:{u}", "type": "LINKS_TO", "label": ln["label"]})
            elif urlparse(u).netloc and not any(h in urlparse(u).netloc for h in ("bag.admin.ch", "css.ch")):
                xid = f"ext:{u}"
                nodes.setdefault(xid, {"id": xid, "type": "external", "label": ln["label"] or u, "url": u,
                                       "host": urlparse(u).netloc})
                edges.append({"src": pid, "dst": xid, "type": "LINKS_TO", "label": ln["label"]})
        for f in p["files"]:
            fid = f"file:{f['url']}"
            nodes.setdefault(fid, {"id": fid, "type": "file", "label": f["label"], "url": f["url"]})
            edges.append({"src": pid, "dst": fid, "type": "HAS_FILE"})

    db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
    db.commit()
    db.close()

    graph = {"nodes": list(nodes.values()), "edges": edges,
             "stats": {"pages": len(in_scope), "chunks": n_chunks,
                       "by_source": Counter(p["source"] for p in in_scope),
                       "by_type": Counter(n["type"] for n in nodes.values()),
                       "edges_by_type": Counter(e["type"] for e in edges)}}
    (KB / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=1))
    print(json.dumps(graph["stats"], indent=1))
    return graph["stats"]


if __name__ == "__main__":
    build()
