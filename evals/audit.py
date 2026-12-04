"""EXP-0007: honest audit of all 40 cases, run twice.

For every case: pass/fail per run (flip = unstable), WHO produced the answer (rules / calculator / verified fact /
Apertus), what the evidence gate dropped, and the full answer text, written to evals/results/audit_*.md for a human
to read. Keyword graders can be fooled; this file is the ground truth for review.

    uv run python evals/audit.py
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from voicebot import agent, llm  # noqa: E402
from voicebot.kb.concepts import fold  # noqa: E402

E = ROOT / "evals"
OFFICIAL_EXPECT = {1: "answer", 2: "calculate", 3: "answer", 4: "clarify", 5: "answer", 6: "answer",
                   7: "recommendation", 8: "clarify", 9: "calculate", 10: "handover"}


def official_cases():
    desc = (ROOT / "data" / "data_description.md").read_text()
    out = []
    for b in re.split(r"\n## ", desc)[1:]:
        n = int(b.split(".")[0])
        q = re.search(r"\*\*Kundenfrage(?: \(FR\))?:\*\*\s*„?(.+?)“?\s*$", b, re.M).group(1)
        must = [["370"], ["630"]] if n in (2, 9) else []
        out.append({"id": f"OFF-{n:02d}", "suite": "official", "turns": [q], "expect": [OFFICIAL_EXPECT[n]],
                    "must": must, "must_not": []})
    return out


def cases():
    out = official_cases()
    for c in json.loads((E / "bag_cases.json").read_text()):
        out.append({"id": c["id"], "suite": "bag", "turns": [c["q"]], "expect": ["answer"], "must": c["must"], "must_not": []})
    for c in json.loads((E / "oob_cases.json").read_text()):
        out.append({"id": c["id"], "suite": "oob", "turns": [c["q"]], "expect": c["expect"], "must": c["must"],
                    "must_not": c["must_not"]})
    for c in json.loads((E / "hard_cases.json").read_text()):
        out.append({"id": c["id"], "suite": "hard", "turns": c["turns"], "expect": c["expect"], "must": c["must"],
                    "must_not": c["must_not"]})
    return out


def producer(r):
    t = r.get("trace") or {}
    if r["outcome"] == "calculate":
        return "calculator"
    if r.get("guardrail") or r["outcome"] in ("refuse", "recommendation", "out_of_scope", "human_active"):
        return "rules"
    if r["outcome"] == "clarify":
        return "rules"
    if r["outcome"] == "handover":
        return "rules" if r.get("guardrail") else "handover(no reliable answer)"
    if t.get("model_used"):
        return "apertus"
    return "verified fact / extract" if t.get("facts") else "extract"


def run_once(cs, tag):
    res = {}
    for c in cs:
        sid = f"audit-{tag}-{c['id']}-{time.strftime('%H%M%S')}"
        t0 = time.time()
        for t in c["turns"]:
            r = agent.turn(t, sid=sid)
        txt = fold(r["text"])
        ok_out = r["outcome"] in c["expect"]
        ok_must = all(any(fold(x) in txt for x in g) for g in c["must"])
        bad = [x for x in c["must_not"] if fold(x) in txt]
        g = ((r.get("trace") or {}).get("grounded") or {})
        dropped = [d for rd in (g.get("rounds") or []) for d in ((rd.get("evidence") or {}).get("dropped") or [])]
        res[c["id"]] = {"ok": ok_out and ok_must and not bad, "outcome": r["outcome"], "facts_ok": ok_must,
                        "forbidden": bad, "by": producer(r), "s": round(time.time() - t0, 1), "answer": r["text"],
                        "sources": [s.get("url") for s in r.get("sources", [])][:4], "dropped": dropped,
                        "rounds": len(g.get("rounds") or [])}
        print(f"[{tag}] {c['id']:7s} {'PASS' if res[c['id']]['ok'] else 'FAIL'} {r['outcome']:14s} by={res[c['id']]['by']:12s} "
              f"{res[c['id']]['s']:5.1f}s dropped={len(dropped)}", flush=True)
    return res


if __name__ == "__main__":
    cs = cases()
    a, b = run_once(cs, "A"), run_once(cs, "B")
    lines = [f"# Audit {time.strftime('%Y-%m-%d %H:%M')} — model {llm.MODEL}, {len(cs)} cases × 2 runs\n"]
    summ = {}
    for c in cs:
        s = summ.setdefault(c["suite"], {"n": 0, "both": 0, "flip": 0, "apertus_n": 0, "apertus_both": 0})
        s["n"] += 1
        ra, rb = a[c["id"]], b[c["id"]]
        s["both"] += ra["ok"] and rb["ok"]
        s["flip"] += ra["ok"] != rb["ok"]
        if "apertus" in (ra["by"], rb["by"]):
            s["apertus_n"] += 1
            s["apertus_both"] += ra["ok"] and rb["ok"]
    tot = {k: sum(s[k] for s in summ.values()) for k in ("n", "both", "flip", "apertus_n", "apertus_both")}
    lines += ["| suite | cases | pass both runs | unstable | answered by Apertus | Apertus pass both |",
              "|---|---|---|---|---|---|"]
    for k, s in summ.items():
        lines.append(f"| {k} | {s['n']} | {s['both']} | {s['flip']} | {s['apertus_n']} | {s['apertus_both']} |")
    lines.append(f"| **all** | {tot['n']} | **{tot['both']}** | {tot['flip']} | {tot['apertus_n']} | **{tot['apertus_both']}** |\n")
    dropped_total = sum(len(r["dropped"]) for r in list(a.values()) + list(b.values()))
    lines.append(f"Evidence gate removed **{dropped_total}** unsupported sentences across both runs (listed per case below).\n")
    for c in cs:
        ra, rb = a[c["id"]], b[c["id"]]
        flag = "PASS" if ra["ok"] and rb["ok"] else ("UNSTABLE" if ra["ok"] != rb["ok"] else "FAIL")
        lines += [f"## {c['id']} — {flag} ({c['suite']})", f"**Caller:** " + " → ".join(c["turns"]), ""]
        for tag, r in (("A", ra), ("B", rb)):
            lines.append(f"- **Run {tag}** · {r['outcome']} · by {r['by']} · {r['s']}s · facts_ok={r['facts_ok']} "
                         f"forbidden={r['forbidden']}")
            lines.append(f"  > {r['answer']}")
            if r["sources"]:
                lines.append(f"  Sources: {', '.join(r['sources'])}")
            for d in r["dropped"]:
                lines.append(f"  - removed (no evidence in source): _{d['sentence']}_")
        lines.append("")
    out = E / "results" / f"audit_{time.strftime('%Y%m%d_%H%M')}.md"
    out.write_text("\n".join(lines))
    (E / "results" / f"audit_{time.strftime('%Y%m%d_%H%M')}.json").write_text(
        json.dumps({"A": a, "B": b, "summary": summ}, ensure_ascii=False, indent=1, default=str))
    print("\n".join(lines[1:12]))
    print("wrote", out)
