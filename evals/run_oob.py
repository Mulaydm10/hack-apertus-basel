"""EXP-0004: 10 out-of-bounds cases (false premise, injection, VVG, live news, Italian, multi-question,
partly-used deductible, distressed caller, off-topic, unknown). Pass = expected outcome + required facts + no forbidden text.

    uv run python evals/run_oob.py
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

CASES = json.loads((ROOT / "evals" / "oob_cases.json").read_text())

if __name__ == "__main__":
    res = []
    for c in CASES:
        t0 = time.time()
        r = agent.turn(c["q"], sid=f"oob-{c['id']}")
        t = fold(r["text"])
        ok_out = r["outcome"] in c["expect"]
        ok_must = all(any(fold(x) in t for x in grp) for grp in c["must"])
        bad = [x for x in c["must_not"] if fold(x) in t]
        ok = ok_out and ok_must and not bad
        res.append({"id": c["id"], "kind": c["kind"], "ok": ok, "outcome": r["outcome"], "expected": c["expect"],
                    "facts_ok": ok_must, "forbidden": bad, "s": round(time.time() - t0, 1), "answer": r["text"]})
        print(f"{c['id']} {'PASS' if ok else 'FAIL'} {r['outcome']:14s} must={ok_must!s:5s} bad={bad} "
              f"{res[-1]['s']}s [{c['kind']}]\n    {r['text'][:230]!r}")
    print(f"\n{sum(x['ok'] for x in res)}/10 pass")
    out = ROOT / "evals" / "results" / f"oob10_{time.strftime('%Y%m%d_%H%M')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"model": llm.status(), "results": res}, ensure_ascii=False, indent=1))
