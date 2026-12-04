"""Hybrid retrieval over the BAG knowledge base: BM25 (SQLite FTS5) + knowledge-graph concept boost.

search(query)        -> ranked chunks with url#anchor citations
where_to_look(query) -> the graph's answer to "which live pages should be read for this question",
                        used by the live web tool to fetch only the pages that matter
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .concepts import RELATED, concepts_in, fold

ROOT = Path(__file__).resolve().parents[3]
KB = ROOT / "kb"

STOP = set("""a an and are as at be but by can do does for from has have how i if in is it its me my of on or
so that the their there this to was we what when where which who why will with you your ich du er sie es wir ihr
und oder aber der die das den dem des ein eine einen einem einer ist sind bin hat habe haben wie was wann wo
warum wer mit von zu zum zur im in an auf aus bei fur für mir mich mein meine meinen noch schon auch nicht nur
dann denn wenn ob dass muss muss kann konnen können sie le la les un une des du de et ou est sont je tu il elle
nous vous ils elles pour par avec dans sur que qui quoi comment combien mon ma mes ce cette""".split())


def _con():
    return sqlite3.connect(f"file:{KB / 'index.sqlite'}?mode=ro&immutable=1", uri=True, check_same_thread=False)


@lru_cache(maxsize=1)
def graph() -> dict:
    g = json.loads((KB / "graph.json").read_text())
    adj = defaultdict(list)
    for e in g["edges"]:
        adj[e["src"]].append(e)
    g["adj"] = adj
    g["by_id"] = {n["id"]: n for n in g["nodes"]}
    return g


def _fts_query(q: str) -> str:
    toks = [t for t in re.findall(r"[\w']+", fold(q)) if len(t) > 2 and t not in STOP]
    return " OR ".join(f'"{t}"' for t in dict.fromkeys(toks)) or '""'


def expand_concepts(q: str) -> dict[str, float]:
    hits = {k: float(v) for k, v in concepts_in(q).items()}
    for a, b in RELATED:  # one hop along RELATED, at reduced weight
        for x, y in ((a, b), (b, a)):
            if x in hits and y not in hits:
                hits[y] = 0.3
    return hits


def search(query: str, k: int = 6, lang: str | None = None) -> list[dict]:
    con = _con()
    qc = expand_concepts(query)
    sql = ("SELECT c.id, c.url, c.anchor, c.lang, c.page_title, c.heading, c.text, c.concepts, c.fetched_at, "
           "bm25(chunks_fts, 2.0, 3.0, 1.0) AS s FROM chunks_fts JOIN chunks c ON c.rowid = chunks_fts.rowid "
           "WHERE chunks_fts MATCH ? ORDER BY s LIMIT 60")
    rows = con.execute(sql, (_fts_query(query),)).fetchall()
    out = []
    for r in rows:
        cons = json.loads(r[7])
        bm = -r[9]  # fts5 bm25: lower is better
        overlap = sum(min(cons.get(c, 0), 3) * w for c, w in qc.items())
        score = bm + 1.5 * overlap + (0.5 if lang and r[3] == lang else 0)
        out.append({"id": r[0], "url": r[1], "anchor": r[2], "lang": r[3], "page_title": r[4], "heading": r[5],
                    "text": r[6], "concepts": cons, "fetched_at": r[8], "score": round(score, 3),
                    "cite": r[1] + (f"#{r[2]}" if r[2] else "")})
    # concept-only fallback: the query matched no words but did name concepts (dialect, paraphrase)
    if not out and qc:
        for r in con.execute("SELECT id,url,anchor,lang,page_title,heading,text,concepts,fetched_at FROM chunks"):
            cons = json.loads(r[7])
            ov = sum(min(cons.get(c, 0), 3) * w for c, w in qc.items())
            if ov > 0:
                out.append({"id": r[0], "url": r[1], "anchor": r[2], "lang": r[3], "page_title": r[4],
                            "heading": r[5], "text": r[6], "concepts": cons, "fetched_at": r[8],
                            "score": round(ov, 3), "cite": r[1] + (f"#{r[2]}" if r[2] else "")})
    out.sort(key=lambda x: -x["score"])
    seen, best = set(), []
    for c in out:  # at most two chunks per page keeps the context diverse
        n = sum(1 for b in best if b["url"] == c["url"])
        if c["id"] in seen or n >= 2:
            continue
        seen.add(c["id"])
        best.append(c)
        if len(best) == k:
            break
    return best


def where_to_look(query: str, k: int = 4) -> list[dict]:
    """Rank live pages by concept weight in the graph (ABOUT edges), for the live web tool."""
    g = graph()
    qc = expand_concepts(query)
    score: dict[str, float] = defaultdict(float)
    why: dict[str, list] = defaultdict(list)
    for nid, n in g["by_id"].items():
        if n["type"] != "page":
            continue
        for e in g["adj"][nid]:
            if e["type"] == "ABOUT":
                c = e["dst"].split(":", 1)[1]
                if c in qc:
                    score[nid] += e["w"] * qc[c]
                    why[nid].append(c)
    ranked = sorted(score, key=lambda x: -score[x])[:k]
    return [{"url": g["by_id"][p]["url"], "title": g["by_id"][p]["label"], "lang": g["by_id"][p]["lang"],
             "score": round(score[p], 2), "concepts": sorted(set(why[p]))} for p in ranked]


def stats() -> dict:
    con = _con()
    return {"pages": con.execute("SELECT count(*) FROM pages").fetchone()[0],
            "chunks": con.execute("SELECT count(*) FROM chunks").fetchone()[0],
            "by_lang": dict(con.execute("SELECT lang, count(*) FROM pages GROUP BY lang").fetchall()),
            "graph": graph()["stats"]}
