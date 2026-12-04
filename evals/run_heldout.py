"""EXP-0008: 15 held-out, multi-turn cases (context, number words, caps, child, self-correction, PII, anger, mixed
language, false premise from today's news). The checks apply to the LAST turn's reply.

    uv run python evals/run_hard.py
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

CASES = json.loads((ROOT / "evals" / "heldout_cases.json").read_text())
RUN = time.strftime("%H%M%S")

if __name__ == "__main__":
    res = []
    for c in CASES:
        t0 = time.time()
        sid = f"heldout-{c['id']}-{RUN}"
        for t in c["turns"]:
            r = agent.turn(t, sid=sid)
        txt = fold(r["text"])
        ok_out = r["outcome"] in c["expect"]
        ok_must = all(any(fold(x) in txt for x in grp) for grp in c["must"])
        bad = [x for x in c["must_not"] if fold(x) in txt]
        ok = ok_out and ok_must and not bad
        res.append({"id": c["id"], "kind": c["kind"], "ok": ok, "outcome": r["outcome"], "facts_ok": ok_must,
                    "forbidden": bad, "s": round(time.time() - t0, 1), "answer": r["text"], "calc": r.get("calc")})
        print(f"{c['id']} {'PASS' if ok else 'FAIL'} {r['outcome']:14s} must={ok_must!s:5s} bad={bad} "
              f"{res[-1]['s']}s [{c['kind']}]\n    {r['text'][:260]!r}")
    print(f"\n{sum(x['ok'] for x in res)}/15 pass (HELD-OUT: never used for tuning)")
    out = ROOT / "evals" / "results" / f"heldout15_{time.strftime('%Y%m%d_%H%M')}.json"
    out.write_text(json.dumps({"model": llm.status(), "results": res}, ensure_ascii=False, indent=1, default=str))
