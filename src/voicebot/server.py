"""Web server: customer voice/chat page, advisor console, and the JSON API.

    uv run uvicorn voicebot.server:app --port 8077         # then open http://localhost:8077

Routes
  GET  /                      customer page (voice call + chat)
  GET  /ops                   advisor console: handovers, live traces, take over a conversation
  POST /api/turn              {text, session} -> agent reply
  POST /api/stt?lang=de       WAV body -> {text}
  POST /api/tts               {text, lang} -> audio/mpeg
  GET  /api/session/{sid}     messages incl. advisor replies (customer page polls this)
  POST /api/handover/{id}/take | /reply | /release   advisor actions
  GET  /api/kb/search?q=      knowledge-graph search;  GET /api/kb/live?url=  live page read
  GET  /api/status            model, voice, KB and fact-verification status
"""
from __future__ import annotations

import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from . import store, agent, llm, voice, guide, speech_local
import asyncio
import threading
from .facts import verify
from .kb import live
from .kb.search import search, stats, where_to_look

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="CSS Insurance Voice Guide — Team No Idea")
FACTS_OK = {}
MESSAGES: dict[str, list[dict]] = {}     # session -> visible conversation (bot, user, advisor)
TAKEN: dict[str, str] = {}               # session -> advisor name, while a human has taken over


@app.on_event("startup")
def _startup():
    if speech_local.ENABLED:   # load Whisper / dialect head / Piper now, not on the first caller turn
        threading.Thread(target=speech_local.warmup, daemon=True).start()
    FACTS_OK.update(verify())


class TurnIn(BaseModel):
    text: str
    session: str | None = None
    channel: str = "chat"
    dialect_text: str | None = None   # 'bern' / 'zh': answer text rewritten into that dialect (works without local speech)
    call_id: str | None = None


class SpeakIn(BaseModel):
    text: str
    lang: str = "de"
    dialect: str | None = None
    speed: float | None = None


class AdvisorIn(BaseModel):
    text: str = ""
    name: str = "CSS Beraterin"


def _log(sid: str, role: str, text: str, **extra):
    msgs = _messages(sid)
    if not msgs:   # first message of a new call: put it in the calls index
        store.append("calls", {"id": sid, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "channel": extra.get("channel") or "app"}, limit=200)
        CALLS.insert(0, {"id": sid, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "channel": extra.get("channel") or "app"})
    msgs.append({"role": role, "text": text, "ts": time.strftime("%H:%M:%S"), **extra})
    MESSAGES[sid] = msgs
    store.put("m:" + sid, msgs[-200:])


CALLS: list[dict] = []


def _messages(sid: str) -> list[dict]:
    return (store.get("m:" + sid) if store.remote() else None) or MESSAGES.get(sid, [])


def _taken() -> dict:
    return (store.get("taken") if store.remote() else None) or TAKEN


def _set_taken(sid: str, name: str | None) -> None:
    t = dict(_taken())
    if name:
        t[sid] = name
    else:
        t.pop(sid, None)
    TAKEN.clear(); TAKEN.update(t)
    store.put("taken", t)


def _save_handover(h: dict) -> None:
    hs = [h if x["id"] == h["id"] else x for x in _handovers()]
    for i, x in enumerate(agent.HANDOVERS):
        if x["id"] == h["id"]:
            agent.HANDOVERS[i] = h
    store.put("handovers", hs[:300])


def _handovers() -> list[dict]:
    return (store.get("handovers") if store.remote() else None) or agent.HANDOVERS


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/ops")
def ops():
    return FileResponse(STATIC / "ops.html")


@app.get("/app")
def app_page():
    return FileResponse(STATIC / "app.html")


@app.get("/phone")
def phone_page():
    """The phone web app inside a phone frame, for desktop screens and the live demo."""
    return FileResponse(STATIC / "phone.html")


async def _dialect_text(out: dict, d: str) -> dict:
    """Bärndütsch / Züritüütsch switch without the local voice: Apertus rewrites the spoken answer (numbers locked)."""
    import sys
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "speech" / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))
    try:
        try:
            import bernese_text            # speech team module, local
        except ModuleNotFoundError:
            from . import bernese_text     # bundled copy, Vercel
        has_q = bool(out.get("follow_up") and out.get("outcome") != "clarify")
        spoken = speech_local.for_voice(out["text"], "de", offer=not has_q)
        if has_q:
            spoken += " " + out["follow_up"]
        res = await bernese_text.to_bernese_detail(spoken, d)
        if res.get("text"):
            out["spoken"], out["dialect"] = res["text"], d
        else:
            out["dialect_skipped"] = res.get("reason")
    except Exception as e:  # noqa: BLE001  the Standard German answer stays
        out["dialect_skipped"] = type(e).__name__
    return out


@app.post("/api/turn")
def api_turn(t: TurnIn):
    text = t.text.strip()
    if not text:
        raise HTTPException(400, "empty")
    sid = t.session or None
    if sid and sid in _taken():  # a human advisor has the conversation: the bot stays quiet
        _log(sid, "user", agent.redact(text), channel=t.channel)
        return {"session": sid, "text": "", "outcome": "human_active", "advisor": _taken()[sid], "sources": []}
    out = agent.turn(text, sid)
    if speech_local.ENABLED and t.call_id:   # voice call: the answer in the call's dialect, for the local voice
        out = asyncio.run(speech_local.shape(out, t.call_id))
    elif t.dialect_text in ("bern", "zh") and (out.get("lang") or "de") == "de" and out.get("text"):
        out = asyncio.run(_dialect_text(out, t.dialect_text))
    _log(out["session"], "user", agent.redact(text), channel=t.channel)
    card = out.get("task") or {}
    _log(out["session"], "bot", out["text"], outcome=out["outcome"], sources=out["sources"],
         handover=out.get("handover"), lang=out.get("lang"), ms=out.get("ms"), guardrail=out.get("guardrail"),
         intent=out.get("intent"),
         task={"title": card.get("title"), "status": card.get("status"), "url": card.get("url"),
               "fields": [{"label": f.get("label"), "value": f.get("value")} for f in card.get("fields", []) if f.get("filled")]} if card else None)
    return out


@app.post("/api/precheck")
def api_precheck(t: TurnIn):
    return agent.precheck(t.text.strip(), t.session or None)


@app.get("/api/session/{sid}")
def api_session(sid: str, since: int = 0):
    msgs = _messages(sid)
    return {"session": sid, "messages": msgs[since:], "count": len(msgs), "advisor": _taken().get(sid)}


# ---------------------------------------------------------------- voice call on Vercel: borrow the Mac's local speech
# SPEECH_REMOTE = the team Mac's public (Tailscale Funnel) address. Where the local models are missing, the call's
# speech requests (STT, Bern voice, call state, dialect turns) go there, so Vercel's /call sounds and hears like the Mac.
import os as _os
SPEECH_REMOTE = _os.environ.get("SPEECH_REMOTE", "").rstrip("/")
_FWD = ("/api/stt", "/api/tts", "/api/phrase", "/api/call/", "/api/phone/")


@app.middleware("http")
async def _speech_remote(request: Request, call_next):
    path = request.url.path
    if not SPEECH_REMOTE or speech_local.ENABLED:
        return await call_next(request)
    body = await request.body() if request.method == "POST" else b""
    fwd = path.startswith(_FWD) or (path == "/api/turn" and b'"call_id"' in body and b'"call_id":null' not in body.replace(b" ", b""))
    if not fwd:
        if path == "/api/status":
            resp = await call_next(request)
            import json
            raw = b"".join([c async for c in resp.body_iterator])
            d = json.loads(raw)
            d["voice"] = {"enabled": True, "provider": "team Mac local speech (Flix STT + SwissDial Piper) via " + SPEECH_REMOTE.split("//")[-1]}
            return JSONResponse(d)
        if body:
            async def receive():
                return {"type": "http.request", "body": body, "more_body": False}
            request = Request(request.scope, receive)
        return await call_next(request)
    import httpx
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.request(request.method, SPEECH_REMOTE + path, params=request.query_params, content=body,
                                headers={"Content-Type": request.headers.get("content-type", "application/json")})
    except Exception:  # noqa: BLE001  Mac offline: the page falls back to browser speech
        return JSONResponse({"error": "team Mac speech offline"}, status_code=503)
    h = {k: v for k, v in r.headers.items() if k.lower() in ("content-type", "x-tts-ms")}
    return Response(r.content, status_code=r.status_code, headers=h)


@app.post("/api/stt")
async def api_stt(request: Request, lang: str | None = None, call_id: str | None = None):
    if speech_local.ENABLED:
        r = await speech_local.stt(await request.body(), call_id, lang)
        if r is None:
            return JSONResponse({"error": "stt unavailable"}, status_code=503)
        return {**r, "provider": speech_local.PROVIDER}
    text = await voice.stt(await request.body(), lang)
    if text is None:
        return JSONResponse({"error": "stt unavailable"}, status_code=503)
    return {"text": text, "provider": voice.PROVIDER}


@app.post("/api/tts")
async def api_tts(s: SpeakIn):
    if speech_local.ENABLED:
        t0 = time.perf_counter()
        audio = await speech_local.tts(s.text, s.lang, s.dialect, s.speed)
        if not audio:
            return JSONResponse({"error": "no voice for this language"}, status_code=503)
        return Response(audio, media_type="audio/wav", headers={"X-TTS-ms": str(round((time.perf_counter() - t0) * 1000))})
    audio = await voice.tts(s.text, s.lang)
    if not audio:
        return JSONResponse({"error": "tts unavailable"}, status_code=503)
    return Response(audio, media_type="audio/mpeg")


# ---------------------------------------------------------------- calls viewer (pattern from the Berlin FixFlow ops page)
@app.get("/calls")
def calls_page():
    return FileResponse(STATIC / "calls.html")


def _summary(c: dict) -> dict:
    msgs = _messages(c["id"])
    bots = [m for m in msgs if m["role"] == "bot"]
    tasks_ = [m["task"] for m in bots if m.get("task")]
    last = bots[-1] if bots else {}
    flags = sorted({m.get("guardrail") for m in bots if m.get("guardrail")} | {"handover" for m in bots if m.get("handover")})
    ms = [m["ms"] for m in bots if m.get("ms") is not None]
    return {**c, "turns": len(bots), "lang": next((m.get("lang") for m in reversed(bots) if m.get("lang")), None),
            "last_ts": msgs[-1]["ts"] if msgs else None, "outcome": last.get("outcome"),
            "task": tasks_[-1] if tasks_ else None, "flags": flags,
            "ms_p50": sorted(ms)[len(ms) // 2] if ms else None,
            "first": next((m["text"][:90] for m in msgs if m["role"] == "user"), "")}


@app.get("/api/calls")
def api_calls():
    idx = (store.get("calls") if store.remote() else None) or CALLS
    seen, out = set(), []
    for c in idx:
        if c["id"] not in seen:
            seen.add(c["id"]); out.append(_summary(c))
    st = {"calls": len(out), "ready": sum(1 for c in out if (c["task"] or {}).get("status") == "ready"),
          "handover": sum(1 for c in out if "handover" in c["flags"]),
          "emergency": sum(1 for c in out if "emergency" in c["flags"])}
    return {"calls": out[:100], "stats": st}


@app.get("/api/calls/{sid}")
def api_call(sid: str):
    return {"id": sid, "messages": _messages(sid), "advisor": _taken().get(sid)}


@app.get("/api/handovers")
def api_handovers():
    traces = (store.get("traces") if store.remote() else None) or agent.TRACES[:60]
    return {"handovers": _handovers(), "traces": traces, "taken": _taken()}


@app.post("/api/handover/{hid}/take")
def take(hid: str, a: AdvisorIn):
    h = next((x for x in _handovers() if x["id"] == hid), None)
    if not h:
        raise HTTPException(404)
    h["status"] = "in_progress"
    h["advisor"] = a.name
    _save_handover(h)
    _set_taken(h["session"], a.name)
    _log(h["session"], "system", f"{a.name} hat das Gespräch übernommen. Sie sprechen jetzt mit einem Menschen.")
    return h


@app.post("/api/handover/{hid}/reply")
def advisor_reply(hid: str, a: AdvisorIn):
    h = next((x for x in _handovers() if x["id"] == hid), None)
    if not h or h["session"] not in _taken():
        raise HTTPException(409, "take the handover first")
    _log(h["session"], "advisor", a.text, name=a.name)
    return {"ok": True}


@app.post("/api/handover/{hid}/release")
def release(hid: str):
    h = next((x for x in _handovers() if x["id"] == hid), None)
    if not h:
        raise HTTPException(404)
    h["status"] = "closed"
    _save_handover(h)
    _set_taken(h["session"], None)
    _log(h["session"], "system", "Die Beraterin hat das Gespräch beendet. Der KI-Assistent ist wieder für Sie da.")
    return h


@app.get("/api/kb/search")
def api_search(q: str, k: int = 6):
    return {"results": search(q, k=k), "where_to_look": where_to_look(q)}


@app.get("/api/kb/live")
def api_live(url: str, anchor: str | None = None):
    return live.read_live(url, anchor)


# ---------------------------------------------------------------- voice call with local speech (speech/ workstream)
# ---------------------------------------------------------------- phone line (testing): Vonage carries the call, our speech + agent
@app.post("/api/phone/call")
async def phone_call(request: Request):
    from . import phone
    if not (speech_local.ENABLED and phone.configured()):
        raise HTTPException(503, "phone line runs on the team Mac only")
    b = await request.json()
    return await phone.place(str(b.get("to", "")), b.get("dialect", "zh"))


@app.get("/api/phone/lines")
def phone_lines():
    from . import phone
    return {"configured": phone.configured(), "lines": phone.LINES}


@app.websocket("/api/phone/ws")
async def phone_ws(ws: WebSocket, cid: str = ""):
    from . import phone
    await ws.accept()
    await phone.serve(ws, cid)


@app.get("/call")
def call_page():
    f = STATIC / "call.html"   # served copy with the recording fixes (speech/demo/call.html stays the speech team's)
    if not f.exists():
        f = speech_local.SPEECH / "demo" / "call.html"
    if not f.exists():
        raise HTTPException(404, "voice call page not available here")
    return FileResponse(f)


@app.post("/api/call/new")
def call_new(start: str = "zh"):
    return speech_local.new_call(start)


@app.post("/api/call/{cid}/force")
def call_force(cid: str, on: bool = True):
    return speech_local.force(cid, on)


@app.post("/api/phrase")
async def call_phrase(request: Request):
    b = await request.json()
    if not speech_local.ENABLED:
        return {"text": "", "dynamic": False, "dialect": None}
    return await speech_local.phrase(b.get("kind", "filler"), b.get("call_id"), b.get("context", ""))


@app.post("/api/testlog")
async def call_testlog(request: Request):
    return {"ok": True}   # the demo's teleprompter log: not kept here (no caller data stored)


# ---------------------------------------------------------------- presentation site (Voice Guide) + extension download
SITE = STATIC / "site"


@app.get("/site")
@app.get("/site/")
def site_index():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/site/Voice%20Guide.dc.html")


@app.get("/site/{name:path}")
def site_file(name: str):
    f = (SITE / name).resolve()
    if SITE.resolve() not in f.parents or not f.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(f)


@app.get("/extension.zip")
def extension_zip():
    import io
    import zipfile
    root = Path(__file__).resolve().parents[2] / "extension"
    if not root.is_dir():
        raise HTTPException(404, "extension not bundled here")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, "css-voice-guide-extension/" + str(f.relative_to(root)))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="css-voice-guide-extension.zip"'})


@app.get("/api/kb/graph")
def api_kb_graph():
    from . import kbgraph
    return kbgraph.graph()


@app.get("/api/status")
def api_status():
    v = {"enabled": True, "provider": speech_local.PROVIDER} if speech_local.ENABLED else {"enabled": voice.enabled(), "provider": voice.PROVIDER}
    return {"model": llm.status(), "voice": v,
            "kb": stats(), "facts_verified": FACTS_OK}



# ---------------------------------------------------------------- live form guide (browser extension)
@app.post("/api/guide")
async def api_guide(req: Request):
    page = await req.json()
    st = agent.SESSIONS.get(page.get("session") or "")
    out = guide.plan(page, st)
    return JSONResponse(out, headers={"Access-Control-Allow-Origin": "*"})


@app.options("/api/guide")
def api_guide_options():
    return Response(headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "POST, OPTIONS",
                             "Access-Control-Allow-Headers": "Content-Type"})


@app.get("/guide.js")
def guide_js():
    return FileResponse(STATIC.parent.parent.parent / "extension" / "content.js", media_type="application/javascript",
                        headers={"Access-Control-Allow-Origin": "*"})



@app.get("/api/guide/page")
def api_guide_page(url: str, session: str = "", goal: str = ""):
    """Phone mode: the server reads the form (allow-listed hosts) and returns the guided steps for the chat."""
    try:
        out = guide.resolve(url, agent.SESSIONS.get(session), goal=goal or None)
    except Exception as e:
        raise HTTPException(502, f"could not read the page: {type(e).__name__}")
    if out.get("error"):
        raise HTTPException(400, out["error"])
    return out
