"""Run the task-assistant cases. Usage: python evals/run_tasks.py [dev|blind] [-v]"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("DEMO_TODAY", "2026-12-04")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from voicebot import agent  # noqa: E402
from task_cases import DEV, BLIND, BLIND2  # noqa: E402

name = (sys.argv[1:2] or ["dev"])[0]
suite = {"dev": DEV, "blind": BLIND, "blind2": BLIND2}[name]
verbose = "-v" in sys.argv


def check(o, e):
    bad, c = [], o.get("task")
    low = o["text"].lower()
    if "outcome" in e and o["outcome"] != e["outcome"]:
        bad.append(f"outcome {o['outcome']}!={e['outcome']}")
    if "task" in e:
        got = c["id"] if c else None
        if got != e["task"]:
            bad.append(f"task {got}!={e['task']}")
    if "status" in e and (not c or c["status"] != e["status"]):
        bad.append(f"status {(c or {}).get('status')}!={e['status']}")
    for k, v in (e.get("fields") or {}).items():
        val = next((f["value"] for f in (c or {}).get("fields", []) if f["id"] == k), None)
        if not val or v.lower() not in str(val).lower():
            bad.append(f"{k}={val}!~{v}")
    if e.get("has") and not all(h.lower() in low for h in e["has"]):
        bad.append(f"missing {[h for h in e['has'] if h.lower() not in low]}")
    for n in e.get("not_", []):
        if n.lower() in low:
            bad.append(f"contains '{n}'")
    return bad


passed, t0 = 0, time.time()
for name, turns in suite:
    sid, fails = None, []
    for i, (q, e) in enumerate(turns):
        o = agent.turn(q, sid)
        sid = o["session"]
        b = check(o, e)
        if b:
            fails.append((i + 1, q, b, o["text"][:220], (o.get("task") or {}).get("status")))
    if fails:
        print(f"FAIL {name}")
        for i, q, b, txt, stt in fails:
            print(f"   t{i} «{q}» -> {b}\n        bot[{stt}]: {txt}")
    else:
        passed += 1
        if verbose:
            print(f"ok   {name}")
print(f"{passed}/{len(suite)} cases pass  ({time.time() - t0:.0f}s)")
