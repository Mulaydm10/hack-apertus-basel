"""Phone line for testing: Vonage only carries the call; hearing, agent and Swiss voice are ours (team Mac).

POST /api/phone/call {"to": "+41...", "dialect": "zh|bern|lu|bs"} -> Vonage outbound call whose NCCO connects the audio
to our websocket /api/phone/ws (16 kHz, 16-bit mono PCM, 20 ms frames). On the socket: energy VAD -> speech_local.stt
(Flix + Bern detector) -> agent.turn -> speech_local.shape (dialect text) -> speech_local.tts (SwissDial voice) -> PCM back.
Half-duplex (the bot does not listen while it speaks: a phone has no echo cancellation for us). No audio is stored.
Vonage trial accounts can only call numbers verified on that account.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import subprocess
import time
import wave

import httpx

from . import agent, speech_local

RATE, FRAME = 16000, 640                     # 20 ms of 16-bit mono at 16 kHz
PUBLIC_WS = os.environ.get("PHONE_PUBLIC_WS", "wss://dhruvs-mac-mini.tailaf7ebe.ts.net:8443/api/phone/ws")
LINES: dict[str, dict] = {}                  # call id -> {to (masked), started, turns, state}


def configured() -> bool:
    return bool(os.environ.get("VONAGE_APPLICATION_ID") and os.path.exists(os.environ.get("VONAGE_PRIVATE_KEY_PATH", "")))


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _jwt() -> str:
    """Vonage application JWT (RS256), signed with the system openssl (no extra Python packages)."""
    now = int(time.time())
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"application_id": os.environ["VONAGE_APPLICATION_ID"], "iat": now, "exp": now + 600,
                            "jti": os.urandom(8).hex()}).encode())
    msg = f"{head}.{body}".encode()
    sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", os.environ["VONAGE_PRIVATE_KEY_PATH"]],
                         input=msg, capture_output=True, check=True).stdout
    return f"{head}.{body}.{_b64(sig)}"


async def place(to: str, dialect: str = "zh") -> dict:
    num = "".join(ch for ch in to if ch.isdigit())
    if len(num) < 8:
        return {"ok": False, "error": "number?"}
    start = dialect if dialect in ("zh", "lu", "bs") else "zh"
    cid = speech_local.new_call(start)["call"]
    if dialect in ("lu", "bs"):
        speech_local.call(cid)["preset"] = dialect
    if dialect == "bern":
        speech_local.force(cid, True)
        speech_local.call(cid)["announce"] = False
    ncco = [{"action": "connect", "endpoint": [{"type": "websocket", "content-type": "audio/l16;rate=16000",
                                                "uri": f"{PUBLIC_WS}?cid={cid}"}]}]
    body = {"to": [{"type": "phone", "number": num}], "ncco": ncco}
    frm = "".join(ch for ch in os.environ.get("VONAGE_FROM_NUMBER", "") if ch.isdigit())
    body["from"] = {"type": "phone", "number": frm} if frm else None
    if not frm:
        body.pop("from"); body["random_from_number"] = True
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://api.nexmo.com/v1/calls", headers={"Authorization": "Bearer " + _jwt()}, json=body)
    LINES[cid] = {"to": "***" + num[-3:], "started": time.time(), "turns": 0, "state": "ringing", "status": r.status_code}
    if r.status_code not in (200, 201):
        LINES[cid]["state"] = "failed"
        return {"ok": False, "status": r.status_code, "error": r.text[:300], "call": cid}
    return {"ok": True, "call": cid, "uuid": r.json().get("uuid"), "to": LINES[cid]["to"]}


# ---------------------------------------------------------------- audio helpers
def _wav(pcm: bytes, rate: int = RATE) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


def _pcm16k(wav_bytes: bytes) -> bytes:
    import numpy as np
    with wave.open(io.BytesIO(wav_bytes)) as w:
        ch, rate, raw = w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if rate != RATE:
        n = int(len(x) * RATE / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return np.clip(x, -32768, 32767).astype("<i2").tobytes()


def _rms(frame: bytes) -> float:
    import numpy as np
    x = np.frombuffer(frame, dtype="<i2").astype(np.float32) / 32768
    return float(np.sqrt((x * x).mean())) if len(x) else 0.0


# ---------------------------------------------------------------- customer-service opening: ask the caller's language
import re as _re

GREETING = ("Grüezi, Sie sind bim Kundedienscht vo Ihrer Krankekasse. Ich bi de digital Assistänt, kei persönlichi Berootig. "
            "Welli Sprach isch Ihne am liebschte: Züritüütsch, Bärndütsch, Luzärndütsch, Baseldytsch oder Hochdeutsch?")
PICK = [("bern", r"b[äae]rn|bernd|berner|bärndü|berndü|bernese|bernisch|b[äae]ndü|bandütsch|bandage|bärner|bärnerisch"), ("lu", r"luz[äae]rn|luzern"), ("bs", r"basel|basl|baseldy"),
        ("hd", r"hoch\s*deutsch|hochdütsch|standard|schriftdeutsch"), ("zh", r"z[üu]ri|z[üu]rich|zürcher"),
        ("other", r"fran[zç]|french|italien|italiano|english|englisch")]
CONFIRM = {"zh": "Guet, denn red ich Züritüütsch mit Ihne. Wie chan ich Ihne hälfe?",
           "bern": "Guet, de reden i Bärndütsch mit Öich. Wie cha n i Öich hälfe?",
           "lu": "Guet, denn redi Luzärndütsch met Ehne. Wie chan ech Ehne hälfe?",
           "bs": "Guet, denn redi Baseldytsch mit Ihne. Wie kaa n ich Ihne hälfe?",
           "hd": "Gut, dann spreche ich Hochdeutsch mit Ihnen. Wie kann ich Ihnen helfen?",
           "other": ("Am Telefon kann ich im Moment nur Deutsch und Schweizerdeutsch. Auf Französisch, Italienisch "
                     "oder Englisch hilft Ihnen die App. Ich spreche jetzt Hochdeutsch mit Ihnen. Wie kann ich helfen?")}
DISCLAIMER = _re.compile(r"^\s*Ich bin ein KI-Assistent und gebe allgemeine Informationen, keine persönliche Beratung\.\s*")


PRESET_GREET = {
    "bs": "Grüezi, Si sin bim Kundedienscht vo Ihrer Chrankekasse. I bi dr digitali Assistänt, kei persönligi Beratig. Wie kaa n i Ihne hälfe?",
    "lu": "Grüessech, Si sind bim Chundedienscht vo Ihrer Chrankekasse. Ich be de digitali Assistänt, kei persönlechi Beratig. Wie chan ich Ihne hälfe?"}


def pick_dialect(text: str, bern_detected: bool) -> str | None:
    t = text.lower()
    for d, rx in PICK:
        if _re.search(rx, t):
            return d
    return "bern" if bern_detected else None


def set_voice(cid: str, d: str) -> str:
    c = speech_local.call(cid)
    if d == "bern":
        c["bern"], c["forced"], c["announce"] = True, True, False
    else:
        c["bern"], c["forced"], c["announce"] = False, False, False
        c["start"] = d if d in ("zh", "lu", "bs") else "hd"
    return "hd" if d == "other" else d


# ---------------------------------------------------------------- the call itself
async def serve(ws, cid: str) -> None:
    """One phone call on the Vonage websocket."""
    from .server import _log  # same calls log as the app (/calls)
    line = LINES.setdefault(cid, {"to": "?", "started": time.time(), "turns": 0})
    line["state"] = "live"
    sid = None
    speaking = asyncio.Event()
    stage = "pick"                           # first answer = the caller's language / dialect
    voice = {"d": "zh"}

    async def say(text: str, dialect: str | None):
        if not text:
            return
        speaking.set()
        try:
            audio = await speech_local.tts(text, "de", dialect or voice["d"])
            if not audio:
                return
            pcm = _pcm16k(audio)
            t0 = time.perf_counter()
            for i in range(0, len(pcm), FRAME):
                chunk = pcm[i:i + FRAME]
                await ws.send_bytes(chunk.ljust(FRAME, b"\x00"))
                ahead = (i // FRAME + 1) * 0.02 - (time.perf_counter() - t0)
                if ahead > 0.2:          # stay ~200 ms ahead of real time
                    await asyncio.sleep(ahead - 0.2)
            await asyncio.sleep(max(0.0, len(pcm) / (2 * RATE) - (time.perf_counter() - t0)) + 0.3)
        finally:
            speaking.clear()

    async def answer(pcm: bytes):
        nonlocal sid, stage
        t_turn = time.perf_counter()
        r = await speech_local.stt(_wav(pcm), cid, None)
        text = (r or {}).get("text", "").strip()
        if not text:
            return
        line["turns"] += 1
        if stage == "pick":
            d = pick_dialect(text, ((r or {}).get("p_bern") or 0) >= 0.9)
            if d is None and len(text.split()) <= 6:      # unclear: ask once more, shorter
                await say("Entschuldigung. Lieber Züritüütsch, Bärndütsch, Luzärndütsch, Baseldytsch oder Hochdeutsch?", voice["d"])
                stage = "pick2"
                return
            voice["d"] = set_voice(cid, d or "zh")
            line["dialect"] = voice["d"]
            stage = "talk"
            await say(CONFIRM[d or "zh"], voice["d"])
            if len(text.split()) <= 8:                      # only the choice was said
                return
        elif stage == "pick2":
            voice["d"] = set_voice(cid, pick_dialect(text, False) or "zh"); line["dialect"] = voice["d"]; stage = "talk"
            await say(CONFIRM.get(pick_dialect(text, False) or "zh"), voice["d"])
            return
        if (r or {}).get("junk"):
            return
        if stage == "talk" and len(text.split()) <= 14:     # "lieber Bärndütsch", "chönd Sie Luzärndütsch": switch any time
            want = pick_dialect(text, False)
            if want and want != "other" and want != voice["d"]:
                voice["d"] = set_voice(cid, want); line["dialect"] = voice["d"]
                await say(CONFIRM[want], voice["d"])
                return
        low = text.lower()
        if _re.search(r"\b(bist|sind|bisch|sit|isch) (du|sie|dir|öpper)\b.*\b(da|dra|no)\b|^\W*hallo\W*$|hörst du mich|ghörsch", low) and len(text.split()) <= 7:
            await say({"bern": "Jo, i bi no da. Was weit Dir wüsse?", "hd": "Ja, ich bin noch da. Was möchten Sie wissen?"}.get(voice["d"], "Jo, ich bi no da. Was wänd Sie wüsse?"), voice["d"])
            return
        if _re.search(r"tsch[üu]ss|ade\b|uf widerluege|auf wiedersehen|adieu|merci.{0,12}(tsch|ade)|danke.{0,12}tsch", low) and len(text.split()) <= 8:
            await say({"bern": "Merci viumau für Öie Aaruef. Ade u e schöne Tag!", "hd": "Vielen Dank für Ihren Anruf. Auf Wiederhören!"}.get(voice["d"], "Merci vielmal für Ihre Aaruef. Uf Widerhöre!"), voice["d"])
            return
        turn_text, turn_sid = text, sid
        work = asyncio.create_task(asyncio.to_thread(agent.turn, turn_text, turn_sid))
        try:                                                # quick answer: no filler
            out = await asyncio.wait_for(asyncio.shield(work), 2.5)
        except asyncio.TimeoutError:
            try:
                f = await asyncio.wait_for(speech_local.phrase("filler", cid, text), 3)
                if not work.done() and f.get("text"):
                    await say(f["text"], f.get("dialect") or voice["d"])
            except Exception:  # noqa: BLE001
                pass
            out = await work
        sid = out["session"]
        spoken_src = dict(out, text=DISCLAIMER.sub("", out["text"]) or out["text"])   # said once in the greeting
        out = {**out, **{k: v for k, v in (await speech_local.shape(spoken_src, cid)).items() if k in ("spoken", "dialect", "announcement")}}
        _log(sid, "user", agent.redact(text), channel="phone")
        _log(sid, "bot", out["text"], outcome=out["outcome"], sources=out["sources"], handover=out.get("handover"),
             lang=out.get("lang"), intent=out.get("intent"), guardrail=out.get("guardrail"))
        line.setdefault("timing", []).append({"answer_s": round(time.perf_counter() - t_turn, 1), "spoken_chars": len(out.get("spoken") or "")})
        await say(out.get("spoken") or out["text"], out.get("dialect") or voice["d"])

    try:
        c0 = speech_local.call(cid)
        if c0.get("forced"):                                 # called with Bärndütsch preset: no language question
            stage = "talk"; voice["d"] = "bern"; line["dialect"] = "bern"
            await say("Grüessech, Dir sit bim Kundedienscht vo Öier Chrankekasse. I bi dr digitau Assistänt, "
                      "kei persönlechi Beratig. Wie cha n i Öich hälfe?", "bern")
        elif c0.get("preset") in PRESET_GREET:              # called with a Basel / Luzern preset: greet in that dialect
            d0 = c0["preset"]; stage = "talk"; voice["d"] = d0; line["dialect"] = d0
            await say(PRESET_GREET[d0], d0)
        else:
            await say(GREETING, "zh")
        buf, voiced, silence, pre, nf = bytearray(), 0.0, 0.0, [], 0.005
        busy: asyncio.Task | None = None
        while True:
            m = await ws.receive()
            if m.get("type") == "websocket.disconnect":
                break
            frame = m.get("bytes")
            if not frame:
                continue                                    # first message is JSON metadata
            if speaking.is_set() or (busy and not busy.done()):
                buf.clear(); voiced = silence = 0.0; pre.clear()
                continue
            e = _rms(frame)
            if e < nf * 1.5:
                nf = nf * 0.95 + e * 0.05
            thr = max(0.012, nf * 3)
            if e > thr:
                if voiced == 0 and pre:
                    buf.extend(b"".join(pre)); pre.clear()
                buf.extend(frame); voiced += 0.02; silence = 0.0
            elif voiced > 0:
                buf.extend(frame); silence += 0.02
                if silence > 1.2 or voiced + silence > 20:
                    pcm = bytes(buf); buf.clear(); ok = voiced > 0.4; voiced = silence = 0.0
                    if ok:
                        busy = asyncio.create_task(answer(pcm))
            else:
                pre.append(frame)
                if len(pre) > 18:                            # ~0.35 s pre-roll
                    pre.pop(0)
    finally:
        line["state"] = "ended"
        line["ended"] = time.time()
