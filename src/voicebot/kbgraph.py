"""Knowledge graph for the presentation site (VG 05 Knowledge): GET /api/kb/graph.

A curated view of what the voicebot actually uses, built from code, not hand-drawn:
concepts (kb/concepts.py) and their RELATED links, verified facts (facts.py) wired to the concepts that pull them
(agent.FACT_FOR_CONCEPT) and to the BAG / css.ch page each fact quotes, the tasks (tasks.py) with their css.ch forms,
the hard rules (guardrails), and a few sample questions linked by the same concept matcher the router uses.
Shape: {nodes:[{id,label,kind,detail}], edges:[{source,target,label}]}, kinds question|concept|fact|bag|css|task|rule.
"""
from __future__ import annotations

from functools import lru_cache
from urllib.parse import urlparse

QUESTIONS = [
    "Was ist der Unterschied zwischen Franchise und Selbstbehalt?",
    "Wie viel zahle ich bei einer Rechnung von 1000 Franken mit Franchise 300?",
    "Gibt es eine Grenze beim Selbstbehalt?",
    "Ich war im Dezember beim Arzt, die Rechnung kam im Januar.",
    "Welche Franchise soll ich wählen?",
    "Zahlt die Grundversicherung den Zahnarzt?",
    "Mein Kind ist 10, wie viel zahlen wir?",
    "Ich bin im Ausland krank geworden.",
]
RULES = [
    ("rule:no_ids", "Never collects customer number, birth date, IBAN or street", "Typed by the customer into the form; long numbers are redacted from every reply and log."),
    ("rule:no_submit", "Never submits for the caller", "The assistant prepares and points; the customer presses send."),
    ("rule:emergency", "Emergency → 144", "Chest pain, breathing, unconscious: the call is about safety first, not insurance."),
    ("rule:no_advice", "No personal recommendation", "Explains trade-offs for a Franchise or model; the choice stays with the customer."),
    ("rule:cite", "Every sentence backed by a source", "Evidence gate: a sentence stays only if code finds its passage in the cited BAG/CSS text."),
    ("rule:handover", "Human handover with summary", "Unclear or personal cases go to an advisor with context, without personal data."),
]
RULE_LINKS = {"rule:no_ids": ["task"], "rule:no_submit": ["task"], "rule:cite": ["fact"], "rule:no_advice": ["concept:deductible", "concept:insurance_models"]}


def _page(url: str) -> tuple[str, str, str]:
    u = urlparse(url)
    kind = "css" if "css.ch" in u.netloc else "bag"
    name = (u.path.rstrip("/").split("/")[-1] or u.netloc).replace(".html", "").replace("-", " ")
    return f"{kind}:{u.netloc}{u.path}", kind, name[:48]


@lru_cache(maxsize=1)
def graph() -> dict:
    from . import tasks
    from .agent import FACT_FOR_CONCEPT
    from .facts import FACTS
    from .kb.concepts import CONCEPTS, RELATED, concepts_in

    nodes, edges, seen = [], [], set()

    def node(i, label, kind, detail=""):
        if i not in seen:
            seen.add(i)
            nodes.append({"id": i, "label": label, "kind": kind, "detail": detail})

    def edge(a, b, label):
        if a in seen and b in seen:
            edges.append({"source": a, "target": b, "label": label})

    used = {c for c, _ in FACT_FOR_CONCEPT} | {x for p in RELATED for x in p}
    for cid in CONCEPTS:
        if cid in used:
            node(f"concept:{cid}", CONCEPTS[cid]["label"], "concept", ", ".join(CONCEPTS[cid]["terms"][:4]))
    for a, b in RELATED:
        edge(f"concept:{a}", f"concept:{b}", "related")
    for fid, f in FACTS.items():
        node(f"fact:{fid}", fid.replace("_", " "), "fact", f.text.get("de", "")[:220])
        pid, kind, name = _page(f.url)
        node(pid, name, kind, f.url)
        edge(f"fact:{fid}", pid, "quotes")
    for cid, fid in FACT_FOR_CONCEPT:
        node(f"concept:{cid}", CONCEPTS.get(cid, {}).get("label", cid), "concept")
        edge(f"concept:{cid}", f"fact:{fid}", "answered by")
    for tid, t in tasks.TASKS.items():
        node(f"task:{tid}", t["title"]["de"], "task", t["title"]["en"])
        pid, kind, name = _page(t["url"])
        node(pid, name, kind, t["url"])
        edge(f"task:{tid}", pid, "form")
    for tid, cid in (("franchise_change", "deductible"), ("model_change", "insurance_models"), ("accident", "accident"),
                     ("cancel_insurer", "switching"), ("submit_bill", "invoice"), ("pause_insurance", "compulsory_insurance")):
        edge(f"task:{tid}", f"concept:{cid}", "about")
    for rid, label, detail in RULES:
        node(rid, label, "rule", detail)
    for rid, targets in RULE_LINKS.items():
        for t in targets:
            if t in ("task", "fact"):
                for n in [x["id"] for x in nodes if x["kind"] == t][:4]:
                    edge(rid, n, "guards")
            else:
                edge(rid, t, "guards")
    for i, q in enumerate(QUESTIONS):
        node(f"q:{i}", q, "question", "sample caller question; linked by the router's concept matcher")
        for cid in concepts_in(q):
            edge(f"q:{i}", f"concept:{cid}", "mentions")
    return {"nodes": nodes, "edges": edges,
            "stats": {k: sum(1 for n in nodes if n["kind"] == k) for k in ("question", "concept", "fact", "bag", "css", "task", "rule")}}
