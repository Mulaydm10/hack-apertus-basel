"""EXP-0005: latency stress test of the full call path (no Laya: Listener = ElevenLabs Scribe for now).

Part A, call path over HTTP, the 10 official dialect recordings, at 1, 3 and 5 concurrent callers:
    audio -> /api/stt -> /api/turn -> /api/tts      (each stage timed; outcome checked against the expected one)
Part B, the brain alone: Apertus 70B vs 8B, streamed time-to-first-token and total, same prompt, 5 runs each.

    uv run python evals/stress.py
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import statistics as st
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from voicebot import llm  # noqa: E402

B = "http://127.0.0.1:8077"
EXPECT = {1: "answer", 2: "calculate", 3: "answer", 4: "clarify", 5: "answer", 6: "answer",
          7: "recommendation", 8: "clarify", 9: "calculate", 10: "handover"}


def post(path, body=None, raw=None, ctype="application/json", timeout=180):
    data = raw if raw is not None else json.dumps(body or {}).encode()
    req = urllib.request.Request(B + path, data=data, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def one_call(wav: Path, tag: str) -> dict:
    i = int(wav.name[:2])
    out = {"case": i, "tag": tag}
    t0 = time.time()
    try:
        body, _ = post("/api/stt", raw=wav.read_bytes(), ctype="audio/wav")
        heard = json.loads(body)["text"]
        t1 = time.time()
        body, _ = post("/api/turn", {"text": heard, "session": f"stress-{tag}-{i}", "channel": "voice"})
        r = json.loads(body)
        t2 = time.time()
        audio, ct = post("/api/tts", {"text": r["text"][:600], "lang": r.get("lang", "de")})
        t3 = time.time()
        out.update(stt=t1 - t0, brain=t2 - t1, tts=t3 - t2, total=t3 - t0, outcome=r["outcome"],
                   ok=r["outcome"] == EXPECT[i], model_used=bool((r.get("trace") or {}).get("model_used")),
                   tts_bytes=len(audio))
    except Exception as e:  # noqa: BLE001
        out.update(error=f"{type(e).__name__}: {e}"[:200], ok=False)
    return out


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def summarize(rows):
    good = [r for r in rows if "error" not in r]
    s = {"calls": len(rows), "errors": len(rows) - len(good), "correct": sum(r["ok"] for r in rows)}
    for k in ("stt", "brain", "tts", "total"):
        xs = [r[k] for r in good]
        s[k] = {"p50": round(st.median(xs), 2), "p90": round(pct(xs, 90), 2), "max": round(max(xs), 2)} if xs else None
    fast = [r["brain"] for r in good if not r["model_used"]]
    slow = [r["brain"] for r in good if r["model_used"]]
    s["brain_no_model_p50"] = round(st.median(fast), 3) if fast else None
    s["brain_with_apertus_p50"] = round(st.median(slow), 2) if slow else None
    s["turns_using_apertus"] = len(slow)
    return s


def part_a():
    wavs = sorted((ROOT / "data").glob("[0-9][0-9]_*.wav"))
    res = {}
    for conc in (1, 3, 5):
        t0 = time.time()
        with cf.ThreadPoolExecutor(conc) as pool:
            rows = list(pool.map(lambda w: one_call(w, f"c{conc}"), wavs))
        res[conc] = {"wall_s": round(time.time() - t0, 1), **summarize(rows), "rows": rows}
        s = res[conc]
        print(f"\n[{conc} concurrent] wall {s['wall_s']}s  correct {s['correct']}/10  errors {s['errors']}")
        for k in ("stt", "brain", "tts", "total"):
            print(f"   {k:6s} {s[k]}")
        print(f"   brain without model p50 {s['brain_no_model_p50']}s | with Apertus p50 {s['brain_with_apertus_p50']}s "
              f"({s['turns_using_apertus']} of 10 turns used Apertus)")
    return res


PROMPT = ("Erkläre in zwei kurzen Sätzen den Unterschied zwischen Franchise und Selbstbehalt "
          "in der Schweizer Grundversicherung.")


def stream_once(model: str) -> dict:
    body = json.dumps({"model": model, "stream": True, "temperature": 0, "max_tokens": 160,
                       "messages": [{"role": "user", "content": PROMPT}]}).encode()
    req = urllib.request.Request(llm.BASE.rstrip("/") + "/chat/completions", data=body,
                                 headers={"Authorization": f"Bearer {llm.KEY}", "Content-Type": "application/json"})
    t0 = time.time(); ttft = None; text = []
    with urllib.request.urlopen(req, timeout=120) as r:
        for line in r:
            line = line.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            try:
                d = json.loads(line[5:])
            except json.JSONDecodeError:
                continue
            delta = (d.get("choices") or [{}])[0].get("delta", {}).get("content") or ""
            if delta and ttft is None:
                ttft = time.time() - t0
            text.append(delta)
    return {"ttft": ttft, "total": time.time() - t0, "text": "".join(text)}


def part_b(runs=5):
    out = {}
    for m in ("apertus-v1-5-70b", "apertus-v1-5-8b"):
        rows = []
        for _ in range(runs):
            try:
                rows.append(stream_once(m))
            except Exception as e:  # noqa: BLE001
                rows.append({"error": str(e)[:120]})
        ok = [r for r in rows if "error" not in r and r["ttft"] is not None]
        out[m] = {"runs": runs, "errors": runs - len(ok),
                  "ttft_p50": round(st.median([r["ttft"] for r in ok]), 2) if ok else None,
                  "ttft_max": round(max(r["ttft"] for r in ok), 2) if ok else None,
                  "total_p50": round(st.median([r["total"] for r in ok]), 2) if ok else None,
                  "total_max": round(max(r["total"] for r in ok), 2) if ok else None,
                  "sample": ok[0]["text"][:300] if ok else None}
        print(f"\n[{m}] first token p50 {out[m]['ttft_p50']}s (max {out[m]['ttft_max']}) | "
              f"full answer p50 {out[m]['total_p50']}s (max {out[m]['total_max']}) | errors {out[m]['errors']}")
        print("   sample:", (out[m]["sample"] or "").replace("\n", " "))
    return out


if __name__ == "__main__":
    a = part_a()
    b = part_b()
    p = ROOT / "evals" / "results" / f"stress_{time.strftime('%Y%m%d_%H%M')}.json"
    p.write_text(json.dumps({"call_path": a, "models": b}, ensure_ascii=False, indent=1, default=str))
    print("\nwrote", p)
