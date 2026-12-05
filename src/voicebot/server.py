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

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel

from . import store, agent, llm, voice, guide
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
    FACTS_OK.update(verify())


class TurnIn(BaseModel):
    text: str
    session: str | None = None
    channel: str = "chat"


class SpeakIn(BaseModel):
    text: str
    lang: str = "de"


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


@app.post("/api/stt")
async def api_stt(request: Request, lang: str | None = None):
    text = await voice.stt(await request.body(), lang)
    if text is None:
        return JSONResponse({"error": "stt unavailable"}, status_code=503)
    return {"text": text, "provider": voice.PROVIDER}


@app.post("/api/tts")
async def api_tts(s: SpeakIn):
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


@app.get("/api/status")
def api_status():
    return {"model": llm.status(), "voice": {"enabled": voice.enabled(), "provider": voice.PROVIDER},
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
