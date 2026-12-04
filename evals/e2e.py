"""End-to-end test against the running server: audio -> STT -> agent, multi-turn, handover takeover."""
import json, re, sys, time, urllib.request
RUN = time.strftime("%H%M%S")
from pathlib import Path
B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8077"
def post(path, body=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else json.dumps(body or {}).encode()
    req = urllib.request.Request(B + path, data=data, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=90) as r: return json.load(r)
def get(path):
    with urllib.request.urlopen(B + path, timeout=30) as r: return json.load(r)
EXPECT = {1: "answer", 2: "calculate", 3: "answer", 4: "clarify", 5: "answer", 6: "answer",
          7: "recommendation", 8: "clarify", 9: "calculate", 10: "handover"}
res = []
print("== 1. official audio test set: STT -> agent")
for wavf in sorted(Path("data").glob("[0-9][0-9]_*.wav")):
    i = int(wavf.name[:2]); t0 = time.time()
    try: heard = post("/api/stt", raw=wavf.read_bytes(), ctype="audio/wav")["text"]
    except Exception as e: heard = None; print(f"#{i} STT failed: {e}")
    stt_s = time.time() - t0
    if not heard: res.append({"case": i, "ok": False}); continue
    r = post("/api/turn", {"text": heard, "session": f"e2e{i}-{RUN}", "channel": "voice"})
    ok = r["outcome"] == EXPECT[i]
    if i in (2, 9): ok = ok and r["calc"] and abs(r["calc"]["insured_pays"] - 370) < 0.01
    res.append({"case": i, "file": wavf.name, "heard": heard, "outcome": r["outcome"], "expected": EXPECT[i],
                "ok": ok, "stt_s": round(stt_s, 1), "agent_ms": r["ms"], "sources": len(r["sources"]),
                "calc": r["calc"] and r["calc"]["insured_pays"], "reply": r["text"][:200]})
    print(f"#{i:2d} {'PASS' if ok else 'FAIL'} {r['outcome']:15s} (want {EXPECT[i]}) stt {stt_s:.1f}s | heard: {heard[:110]}")
print(f"   {sum(x['ok'] for x in res)}/10 pass")
print("\n== 2. multi-turn: vague question -> clarify -> numbers -> calculation")
s = f"mt1-{RUN}"
a = post("/api/turn", {"text": "Ich habe eine Rechnung bekommen, wie viel muss ich selber zahlen?", "session": s})
b = post("/api/turn", {"text": "Die Rechnung ist 200 Franken und meine Franchise 2500, bisher habe ich nichts bezahlt.", "session": s})
print(" turn1:", a["outcome"], "| turn2:", b["outcome"], b["calc"] and (b["calc"]["insured_pays"], b["calc"]["insurer_pays"]))
c = post("/api/turn", {"text": "Und wenn die Rechnung 3000 Franken wäre?", "session": s})
print(" turn3 (amount change, remembers franchise):", c["outcome"], c["calc"] and (c["calc"]["insured_pays"], c["calc"]["insurer_pays"]))
print("\n== 3. handover: human requested -> advisor takes over -> bot silent -> advisor reply -> release")
h = post("/api/turn", {"text": "Ich möchte bitte mit einem Menschen sprechen.", "session": f"ho1-{RUN}"})
hid = h["handover"]["id"]; print(" handover:", hid, h["outcome"])
post(f"/api/handover/{hid}/take", {"name": "Sandra"})
q = post("/api/turn", {"text": "Hallo, sind Sie da?", "session": f"ho1-{RUN}"}); print(" bot while human active:", q["outcome"])
post(f"/api/handover/{hid}/reply", {"text": "Ja, Sandra hier, ich helfe Ihnen gern.", "name": "Sandra"})
msgs = get(f"/api/session/ho1-{RUN}")["messages"]; print(" customer sees:", [m["role"] for m in msgs])
post(f"/api/handover/{hid}/release"); r2 = post("/api/turn", {"text": "Was ist der Selbstbehalt?", "session": f"ho1-{RUN}"})
print(" after release bot answers again:", r2["outcome"])
print("\n== 4. other guardrails")
for t in ["Ich habe starke Brustschmerzen und Atemnot", "Soll ich mit diesen Bauchschmerzen zum Arzt?",
          "Wie wird das Wetter morgen in Basel?", "Grüezi"]:
    r = post("/api/turn", {"text": t, "session": f"g{RUN}" + str(abs(hash(t)) % 999)}); print(f" {r['outcome']:12s} {r['guardrail']} | {t}")
Path("evals/results").mkdir(parents=True, exist_ok=True)
Path(f"evals/results/e2e_audio_{time.strftime('%Y%m%d_%H%M')}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
