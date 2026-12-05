"""Live dialect-switch call demo (EXP-S021). Copy of the repo's call page + speech/ modules; the main voicebot
(src/voicebot, running on :8077) is used unchanged through its HTTP API.

Flow per caller turn:
  mic (VAD in page) -> POST /api/stt  : stt_accent (Flix MLX, LID, normalisation) || Bern detector, in parallel
                                       -> mean p(Bern) over the caller's LAST 2 German turns (sliding window, so a
                                          call can open in another dialect) -> switch to Bernese when that mean
                                          >= 0.6 (the validated 2-turn rule, S018), sticky for the rest of the call
                    -> POST /api/turn : proxied to the voicebot (:8077). In Bern mode the answer is rewritten to
                                        Bärndütsch by bernese_text (number lock) — on any failure: normal answer
                    -> POST /api/tts  : Piper Swiss voice ("default" before the switch, "bern" after)
Start voice per call: "hd" (Standard German, Thorsten voice) or "zh" (Züritüütsch text + Zürich voice).
Greeting, filler and switch announcement are generated per call by Apertus (bernese_text.phrase), fixed fallback.
No audio is stored. A text-only turn log (transcript, p(Bern), switch, timings) goes to demo/logs/turns.jsonl.
Run: ../.venv/bin/python demo/server.py   (port 8090)
"""
from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import bernese_text  # noqa: E402
import dialect_id  # noqa: E402
import stt_accent  # noqa: E402
import tts_bern  # noqa: E402

BOT = "http://127.0.0.1:8077"
PORT = 8090
SWITCH_THR, SWITCH_K, SWITCH_N = dialect_id.BERN_THR, 2, 3   # 2 of the last 3 counted German turns >= 0.7 (EXP-S024, S028)
MIN_SEC, MIN_WORDS = 1.5, 3                    # shorter turns carry no dialect evidence -> not counted
BACKCHANNEL = __import__("re").compile(r"^\W*(mhm|hm|ja|jo|okay|ok|genau|aha|ich verstehe|danke|merci|vielen dank)\W*$", 2)
CALLS: dict[str, dict] = {}  # call id -> {"p": [...], "bern", "forced", "start": "hd"|"zh", "announce": bool}
LOG = HERE / "logs" / "turns.jsonl"


def log(event: str, cid: str | None, **kw) -> None:
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, "call": cid, **kw},
                               ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass
app = FastAPI(title="Dialect switch demo")


def call(cid: str | None) -> dict:
    cid = cid or "anon"
    return CALLS.setdefault(cid, {"p": [], "bern": False, "forced": False, "start": "zh", "announce": False})


def voice_of(c: dict) -> str | None:
    return "bern" if c["bern"] else ("zh" if c["start"] == "zh" else None)


@app.on_event("startup")
def _warm():
    import numpy as np
    stt_accent.warmup()
    tts_bern.warmup()
    try:  # load the dialect encoder + Bern head now, not on the first caller turn
        dialect_id.predict_vec  # noqa: B018
        dialect_id.embed_audio(np.zeros(16000 * 2, dtype="float32"))
    except Exception:  # noqa: BLE001
        pass


@app.get("/")
def page():
    return FileResponse(HERE / "call.html")


@app.get("/api/status")
async def status():
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            s = (await c.get(f"{BOT}/api/status")).json()
    except Exception:  # noqa: BLE001
        s = {"model": {"configured": False}, "kb": {"pages": "?", "chunks": "?"}}
    s["voice"] = {"enabled": True, "provider": tts_bern.PROVIDER}
    return s


@app.post("/api/call/new")
def new_call(start: str = "zh"):
    cid = uuid.uuid4().hex[:10]
    CALLS[cid] = {"p": [], "bern": False, "forced": False, "start": start if start in ("hd", "zh") else "zh",
                  "announce": False}
    log("call", cid, start=CALLS[cid]["start"])
    return {"call": cid, "start": CALLS[cid]["start"]}


@app.post("/api/phrase")
async def phrase(request: Request):
    """Dynamic greeting / filler in the call's current voice: {kind, call_id, context}."""
    b = await request.json()
    c = call(b.get("call_id"))
    d = voice_of(c) or "hd"
    r = await bernese_text.phrase(b.get("kind", "filler"), d, b.get("context", ""))
    r["dialect"] = None if d == "hd" else d
    log("phrase", b.get("call_id"), kind=b.get("kind"), dialect=d, text=r["text"], dynamic=r["dynamic"])
    return r


# ---- Dialect stress test (/dialect): free speech, no bot, no voice. Each utterance -> STT (language gate + text) and
# ONE encoder pass scored by both heads (Bern v3 + 6-way region hint). Same junk rule and 2-of-3 rule as the call.
DTEST: dict[str, dict] = {}
_BERN_Z: dict = {}


def _bern_p(v) -> float:
    return dialect_id.p_bern_vec(v)  # max(v3 clean head, hall head), EXP-S028


async def score_bern(wav: bytes):
    """-> (p_bern, region hint) from ONE encoder pass on the focused audio (EXP-S028 front-end). Never raises."""
    def run():
        from stt_whisper_hf import _decode_16k
        a = _decode_16k(wav)
        if a is None:
            return None, None
        v = dialect_id.embed_audio(dialect_id.focus(a))
        if v is None:
            return None, None
        r = dialect_id.predict_vec(v)
        return _bern_p(v), ({"dialect": r["dialect"], "confidence": r["confidence"]} if r else None)
    try:
        return await asyncio.to_thread(run)
    except Exception:  # noqa: BLE001
        return None, None


@app.get("/dialect")
def dialect_page():
    return FileResponse(HERE / "dialect.html")


@app.post("/api/dialect")
async def dialect_test(request: Request, sid: str = "anon", label: str = "bern", who: str = ""):
    wav = await request.body()
    t0 = time.perf_counter()
    det, (p_raw, region) = await asyncio.gather(stt_accent.stt_detail(wav), score_bern(wav))
    try:
        import wave, io
        with wave.open(io.BytesIO(wav)) as w:
            sec = w.getnframes() / w.getframerate()
    except Exception:  # noqa: BLE001
        sec = 0.0
    text, lang = (det or {}).get("text", ""), (det or {}).get("lang")
    st = DTEST.setdefault(sid, {"p": [], "fired_at": None, "n": 0})
    st["n"] += 1
    p = round(p_raw, 3) if (p_raw is not None and lang == "de") else None
    region = region if p is not None else None
    junk = det is None or sec < MIN_SEC or len(text.split()) < MIN_WORDS or bool(BACKCHANNEL.match(text))
    if p is not None and not junk:
        st["p"].append(p)
    win = st["p"][-SWITCH_N:]
    hits = sum(x >= SWITCH_THR for x in win)
    if st["fired_at"] is None and hits >= SWITCH_K:
        st["fired_at"] = len(st["p"])
    out = {"n": st["n"], "text": text, "lang": lang, "sec": round(sec, 1), "p_bern": p, "bern": p is not None and p >= SWITCH_THR,
           "region": region, "junk": junk, "counted": len(st["p"]), "hits": hits, "fired_at": st["fired_at"],
           "hallucination": det is None and sec >= MIN_SEC, "ms": round((time.perf_counter() - t0) * 1000)}
    log("dtest", sid, who=who[:30], label=label, **{k: out[k] for k in ("n", "text", "lang", "sec", "p_bern", "region", "junk", "hits", "fired_at")})
    return out


@app.post("/api/dialect/reset")
def dialect_reset(sid: str = "anon"):
    DTEST.pop(sid, None)
    return {"ok": True}


@app.get("/samples")
def samples_page():
    import html
    rows = json.loads((HERE / "samples/index.json").read_text())
    voice = {"bern": "Bärndütsch (SwissDial BE)", "zh": "Züritüütsch (SwissDial ZH)", "hd": "Hochdeutsch (Thorsten)"}
    out, grp = [], None
    for r in rows:
        if r["group"] != grp:
            grp = r["group"]; out.append(f"<h2>{html.escape(grp)}</h2>")
        out.append(f"<div class=s><div><b>{html.escape(r['text'])}</b></div><div class=m>{voice[r['voice']]} · Tempo {r['speed']}"
                   f" · unser Bern-Detektor: p={r['p_bern']}" + (f" · gesprochen als: <i>{html.escape(r['spoken'])}</i>" if r['spoken'] != r['text'] else "")
                   + f"</div><audio controls preload=none src='/samples/{r['file']}'></audio></div>")
    return Response("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Bern-Stimme: Hörproben</title>"
                    "<style>body{font:16px/1.5 system-ui;max-width:820px;margin:20px auto;padding:0 14px;color:#16233a}.s{border:1px solid #e3e8ef;border-radius:12px;padding:10px 14px;margin:10px 0}"
                    ".m{font-size:13px;color:#5d6b82}audio{width:100%;margin-top:6px}</style><h1>🔊 Bern-Stimme: Hörproben</h1><p class=m>Alles lokal mit unseren offenen Modellen erzeugt "
                    "(Piper SwissDial, kein Cloud-Dienst). Bitte achten auf: klingt es Berndeutsch? Wörter richtig ausgesprochen? Zahlen? Tempo 1.0 / 1.15 / 1.3 bei Probe 2 und 8 vergleichen. "
                    "<a href='/'>← Anruf-Demo</a> · <a href='/dialect'>Dialekt-Stresstest</a></p>" + "".join(out), media_type="text/html")


@app.get("/samples/{name}")
def sample_file(name: str):
    f = (HERE / "samples" / name).resolve()
    if f.parent != (HERE / "samples").resolve() or not f.exists():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(f, media_type="audio/wav")


@app.post("/api/testlog")
async def testlog(request: Request):
    """One teleprompter check row (expected vs. what happened), text only."""
    b = await request.json()
    log("test", b.pop("call_id", None), **b)
    return {"ok": True}


@app.post("/api/call/{cid}/force")
def force(cid: str, on: bool = True):
    c = call(cid)
    c["forced"] = on
    if on and not c["bern"]:
        c["announce"] = True
    c["bern"] = on or c["bern"]
    log("force", cid, on=on)
    return c


@app.post("/api/stt")
async def stt(request: Request, call_id: str | None = None):
    wav = await request.body()
    t0 = time.perf_counter()
    det, (p_raw, _reg) = await asyncio.gather(stt_accent.stt_detail(wav), score_bern(wav))
    bern = {"p_bern": p_raw} if p_raw is not None else None
    if det is None:
        return JSONResponse({"error": "stt unavailable"}, status_code=503)
    c = call(call_id)
    try:
        import wave, io
        with wave.open(io.BytesIO(wav)) as w:
            sec = w.getnframes() / w.getframerate()
    except Exception:  # noqa: BLE001
        sec = 0.0
    junk = sec < MIN_SEC or len(det["text"].split()) < MIN_WORDS or bool(BACKCHANNEL.match(det["text"]))
    p = bern["p_bern"] if (bern and det["lang"] == "de") else None
    if p is not None and not junk:
        c["p"].append(p)
    win = c["p"][-SWITCH_N:]
    mean = statistics.fmean(win) if win else 0.0
    hits = sum(x >= SWITCH_THR for x in win)
    switched_now = False
    if not c["bern"] and hits >= SWITCH_K:
        c["bern"] = switched_now = True
        c["announce"] = True
    log("stt", call_id, text=det["text"], lang=det["lang"], p_bern=p, p_mean=round(mean, 3), hits=hits, junk=junk,
        sec=round(sec, 2), bern=c["bern"],
        switched_now=switched_now, repetition_collapsed=det.get("repetition_collapsed"), ms=det["ms"]["total"])
    return {"text": det["text"], "lang": det["lang"], "p_bern": p, "p_mean": round(mean, 3), "turns": len(c["p"]), "hits": hits, "junk": junk,
            "bern": c["bern"], "switched_now": switched_now, "forced": c["forced"],
            "numbers_uncertain": det.get("numbers_uncertain"),
            "ms": {"stt": det["ms"]["total"], "stt_and_dialect": round((time.perf_counter() - t0) * 1000)}}


@app.post("/api/precheck")
async def precheck(request: Request):
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            return (await c.post(f"{BOT}/api/precheck", json=await request.json())).json()
    except Exception:  # noqa: BLE001
        return {}


@app.post("/api/turn")
async def turn(request: Request):
    body = await request.json()
    cid = body.pop("call_id", None)
    t0 = time.perf_counter()
    async with httpx.AsyncClient(timeout=60) as c:
        r = (await c.post(f"{BOT}/api/turn", json=body)).json()
    t1 = time.perf_counter()
    r["ms"] = {"agent": round((t1 - t0) * 1000)}
    c = call(cid)
    spoken = r.get("text", "")
    if r.get("follow_up") and r.get("outcome") != "clarify":
        spoken += " " + r["follow_up"]
    r["spoken"], r["dialect"] = spoken, None
    target = voice_of(c)
    if target and spoken and (r.get("lang") or "de") == "de":
        jobs = [bernese_text.to_bernese_detail(spoken, target)]
        if target == "bern" and c["announce"]:
            jobs.append(bernese_text.phrase("switch", "bern"))
        res = await asyncio.gather(*jobs)
        d = res[0]
        r["ms"]["bernese"] = round((time.perf_counter() - t1) * 1000)
        if d["text"]:
            r["spoken"], r["dialect"] = d["text"], target
            if len(res) > 1:
                r["spoken"] = res[1]["text"] + " " + r["spoken"]
                r["announcement"] = res[1]["text"]
                c["announce"] = False
        else:
            r["bern_rejected"] = d.get("reason")
    log("turn", cid, user=body.get("text"), outcome=r.get("outcome"), dialect=r["dialect"], spoken=r["spoken"],
        rejected=r.get("bern_rejected"), ms=r["ms"])
    return r


@app.post("/api/tts")
async def tts(request: Request):
    b = await request.json()
    t0 = time.perf_counter()
    audio = await tts_bern.tts(b.get("text", ""), b.get("lang") or "de", b.get("dialect"), b.get("speed"))
    if not audio:
        return JSONResponse({"error": "no voice for this language"}, status_code=503)
    return Response(audio, media_type="audio/wav",
                    headers={"X-TTS-ms": str(round((time.perf_counter() - t0) * 1000))})


@app.get("/api/session/{sid}")
async def session(sid: str, since: int = 0):
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            return (await c.get(f"{BOT}/api/session/{sid}", params={"since": since})).json()
    except Exception:  # noqa: BLE001
        return {"messages": [], "advisor": None}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
