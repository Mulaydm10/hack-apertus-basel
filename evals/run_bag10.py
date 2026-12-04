"""EXP-0003: 10 real-world questions built from bag.admin.ch, scored against gold facts.

Three conditions, same questions:
  system      full pipeline: guardrails -> KB graph retrieval -> live page check -> Apertus wording -> number check
  model_only  Apertus alone, no retrieval (what the bare model knows / invents)
  rules_only  full pipeline with the model switched off (deterministic floor)
Scores per case: required facts present (all groups), gold page among cited sources, latency.

    uv run python evals/run_bag10.py              # needs LLM_* in .env for system/model_only
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from voicebot import agent, llm  # noqa: E402
from voicebot.kb.concepts import fold  # noqa: E402

CASES = json.loads((ROOT / "evals" / "bag_cases.json").read_text())


def score(text: str, case: dict, sources: list[dict]) -> dict:
    t = fold(text)
    groups = [any(fold(alt) in t for alt in grp) for grp in case["must"]]
    golds = {g.split("/")[-1] for g in case.get("gold_urls", [case["gold_url"]])}
    gold_hit = any(s.get("url", "").split("#")[0].split("/")[-1] in golds or
                   case["gold_url"].split("/")[-1].replace("health-insurance-", "") in s.get("url", "")
                   for s in sources)
    return {"facts": sum(groups) / len(groups), "all_facts": all(groups), "gold_source": gold_hit}


def run(cond: str) -> list[dict]:
    out = []
    key = llm.KEY
    if cond == "rules_only":
        llm.KEY = ""
    for c in CASES:
        t0 = time.time()
        if cond == "model_only":
            txt, meta = llm.chat_text(c["q"], max_tokens=350,
                                      system="You answer Swiss health insurance questions briefly in the user's language.")
            txt, srcs = txt or "", []
        else:
            r = agent.turn(c["q"], sid=f"{cond}-{c['id']}")
            txt, srcs = r["text"], r["sources"]
        s = score(txt, c, srcs)
        out.append({"id": c["id"], "cond": cond, **s, "s": round(time.time() - t0, 1), "answer": txt[:600]})
        print(f"{cond:11s} {c['id']} facts {s['facts']:.2f} all={s['all_facts']!s:5s} gold_src={s['gold_source']!s:5s} "
              f"{out[-1]['s']}s | {txt[:110]!r}")
    llm.KEY = key
    return out


if __name__ == "__main__":
    conds = ["rules_only"] + (["system", "model_only"] if llm.configured() else [])
    if not llm.configured():
        print("No LLM key in .env: running rules_only only. Add LLM_API_KEY to compare with Apertus.\n")
    res = [r for cnd in conds for r in run(cnd)]
    summary = {}
    for cnd in conds:
        rs = [r for r in res if r["cond"] == cnd]
        summary[cnd] = {"all_facts": sum(r["all_facts"] for r in rs), "mean_facts": round(sum(r["facts"] for r in rs) / len(rs), 2),
                        "gold_source": sum(r["gold_source"] for r in rs), "median_s": sorted(r["s"] for r in rs)[len(rs) // 2]}
    print("\nSUMMARY (of 10):", json.dumps(summary, indent=1))
    out = ROOT / "evals" / "results" / f"bag10_{time.strftime('%Y%m%d_%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"model": llm.status(), "summary": summary, "results": res}, ensure_ascii=False, indent=1))
    print("wrote", out)
