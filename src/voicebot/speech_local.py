"""Local open-weights speech for the voicebot (replaces the temporary ElevenLabs provider).

Wraps the speech workstream (speech/src, built and measured separately, see speech/experiments/LOG.md):
  STT   stt_accent  : Flix Swiss-German Whisper large-v3 (MLX 8-bit), language ID, number normalisation
  Bern  dialect_id  : Bern detector on the same audio; switch on one turn >= 0.9, or 2 of the last 3 counted German turns >= 0.7
  Text  bernese_text: Apertus rewrites the Standard German answer into Züritüütsch / Bärndütsch (numbers locked)
  TTS   tts_bern    : Piper, local (bern voice LOCKED, EXP-S027; zh; hd = Standard German)
Call flow as in speech/demo/server.py: start in Züritüütsch, switch to Bärndütsch once per call.

Selected with VOICE_PROVIDER=local (default when the weights are present, i.e. on the Mac). On Vercel the weights
are absent, nothing here is imported, and voice.py keeps its behaviour. Every function returns None / falls back
instead of raising. No audio is stored; nothing here logs text either (the call log is server.py's, redacted).
"""
from __future__ import annotations

import asyncio
import io
import os
import re
import sys
import uuid
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEECH = ROOT / "speech"
MODELS = SPEECH / "models"

_want = (os.environ.get("VOICE_PROVIDER") or "").strip().lower()
ENABLED = _want == "local" or (_want == "" and (MODELS / "flix-large-v3-sg-mlx-q8").exists())
PROVIDER = "local open-weights (Flix Whisper + Piper, Apertus dialect text)"

MIN_SEC, MIN_WORDS = 1.5, 3
BACKCHANNEL = re.compile(r"^\W*(mhm|hm|ja|jo|okay|ok|genau|aha|ich verstehe|danke|merci|vielen dank)\W*$", re.I)
CALLS: dict[str, dict] = {}
_mods = None


def mods():
    """Import the speech modules lazily (heavy: MLX, torch, piper)."""
    global _mods
    if _mods is None:
        sys.path.insert(0, str(SPEECH / "src"))
        import bernese_text, dialect_id, stt_accent, tts_bern  # noqa: E401
        _mods = (stt_accent, dialect_id, tts_bern, bernese_text)
    return _mods


def warmup() -> None:
    if not ENABLED:
        return
    try:
        import numpy as np
        stt_accent, dialect_id, tts_bern, _ = mods()
        stt_accent.warmup()
        tts_bern.warmup()
        dialect_id.embed_audio(np.zeros(16000 * 2, dtype="float32"))
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- call state
BERN_ONE = float(os.environ.get("BERN_ONE", "0.9"))   # one-turn switch threshold


def new_call(start: str = "zh") -> dict:
    cid = uuid.uuid4().hex[:10]
    CALLS[cid] = {"p": [], "bern": False, "forced": False, "start": start if start in ("hd", "zh", "lu", "bs") else "zh", "announce": False}
    return {"call": cid, "start": CALLS[cid]["start"]}


def call(cid: str | None) -> dict:
    return CALLS.setdefault(cid or "anon", {"p": [], "bern": False, "forced": False, "start": "zh", "announce": False})


def voice_of(c: dict) -> str | None:
    return "bern" if c["bern"] else (c["start"] if c["start"] in ("zh", "lu", "bs") else None)


def force(cid: str, on: bool) -> dict:
    c = call(cid)
    c["forced"] = on
    if on and not c["bern"]:
        c["announce"] = True
    c["bern"] = on or c["bern"]
    return c


# ---------------------------------------------------------------- STT + Bern score (one request)
async def _bern(wav: bytes):
    _, dialect_id, _, _ = mods()

    def run():
        from stt_whisper_hf import _decode_16k
        a = _decode_16k(wav)
        if a is None:
            return None
        v = dialect_id.embed_audio(dialect_id.focus(a))
        return None if v is None else dialect_id.p_bern_vec(v)
    try:
        return await asyncio.to_thread(run)
    except Exception:  # noqa: BLE001
        return None


def _seconds(wav: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / w.getframerate()
    except Exception:  # noqa: BLE001
        return 0.0


async def stt(wav: bytes, call_id: str | None = None, lang: str | None = None) -> dict | None:
    stt_accent, dialect_id, _, _ = mods()
    if call_id is None:   # plain transcription (app page, no dialect logic)
        det = await stt_accent.stt_detail(wav, lang)
        return None if det is None else {"text": det["text"], "lang": det["lang"], "numbers_uncertain": det.get("numbers_uncertain")}
    det, p_raw = await asyncio.gather(stt_accent.stt_detail(wav, lang), _bern(wav))
    if det is None:
        return None
    c, sec = call(call_id), _seconds(wav)
    junk = sec < MIN_SEC or len(det["text"].split()) < MIN_WORDS or bool(BACKCHANNEL.match(det["text"]))
    p = p_raw if (p_raw is not None and det["lang"] == "de") else None
    if p is not None and not junk:
        c["p"].append(p)
    win = c["p"][-3:]
    hits = sum(x >= dialect_id.BERN_THR for x in win)
    switched = False
    # switch at once on one clearly Bernese turn (EXP-S014: 0 false "Bern" in 16 non-Bern clips, max p 0.25),
    # or on 2 of the last 3 turns >= threshold; the caller hears Bärndütsch from this answer on
    if not c["bern"] and c["start"] in ("zh", "hd") and (hits >= 2 or (p is not None and not junk and p >= BERN_ONE)):
        c["bern"] = switched = c["announce"] = True
    return {"text": det["text"], "lang": det["lang"], "p_bern": None if p is None else round(p, 3),
            "p_mean": round(sum(win) / len(win), 3) if win else 0.0, "turns": len(c["p"]), "hits": hits, "junk": junk,
            "bern": c["bern"], "switched_now": switched, "forced": c["forced"],
            "numbers_uncertain": det.get("numbers_uncertain"), "ms": {"stt": det["ms"]["total"]}}


# ---------------------------------------------------------------- answer text for the voice
VOICE_SPEED = 1.3


def _phone_digits(text: str) -> str:
    """Phone numbers are read digit by digit, group by group with a pause, so a caller can write them down."""
    return re.sub(r"\b0\d{2,3}(?:[ ]?\d{2,3}){2,3}\b",
                  lambda m: ", ".join(" ".join(g) for g in m[0].split()) + ",", text)


# dates are said as words ("31.12.2026" was read out as "31 dot 12 dot ..." on the phone)
MONTHS = {"de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
          "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
          "en": "January February March April May June July August September October November December",
          "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre"}
_ORD = ("ersten zweiten dritten vierten fünften sechsten siebten achten neunten zehnten elften zwölften dreizehnten vierzehnten "
        "fünfzehnten sechzehnten siebzehnten achtzehnten neunzehnten zwanzigsten einundzwanzigsten zweiundzwanzigsten "
        "dreiundzwanzigsten vierundzwanzigsten fünfundzwanzigsten sechsundzwanzigsten siebenundzwanzigsten achtundzwanzigsten "
        "neunundzwanzigsten dreissigsten einunddreissigsten").split()


def spoken_dates(text: str, lang: str = "de") -> str:
    mon = MONTHS.get(lang, MONTHS["de"]).split()

    def rep(m):
        d, mo, y = int(m[2]), int(m[3]), m[4]
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m[0]
        yy = f" {y}" if y else ""
        if lang == "en":
            return f"{m[1] or ''}{mon[mo - 1]} {d}{yy}"
        if lang in ("fr", "it"):
            return f"{m[1] or ''}{'1er' if (d == 1 and lang == 'fr') else d} {mon[mo - 1]}{yy}"
        pre = (m[1] or "").strip().lower()
        art = {"bis": "bis zum ", "ab": "ab dem ", "am": "am ", "vom": "vom ", "zum": "zum ", "per": "per "}.get(pre)
        return f"{art or (m[1] or '')}{_ORD[d - 1]} {mon[mo - 1]}{yy}"
    return re.sub(r"(\b(?:bis|ab|am|vom|zum|per)\s+)?\b(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4})\b)?", rep, text)


MORE = {"de": "Soll ich mehr dazu sagen?", "fr": "Voulez-vous plus de détails ?", "en": "Shall I say more?", "it": "Vuole più dettagli?"}


def for_voice(text: str, lang: str, limit: int = 340, offer: bool = True) -> str:
    """A voice reply is short: whole sentences up to about 340 characters, then offer more (the screen keeps it all).
    Calculations and task summaries are kept whole: their numbers belong together."""
    t = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", text or "").strip()
    t = spoken_dates(t, lang)
    # a calculation: say the short way (franchise first, then 10 %), then the result; the steps stay on screen
    m = re.search(r"\b3\.\s*((?:Insgesamt|Au total|In total|In totale|Overall)[^.]*\.)", t)
    if m and re.search(r"\b1\.\s", t):
        head = t[:t.find(re.search(r"(Rechnung|Facture|Bill|Fattura)\s*:", t).group(0))].strip() if re.search(r"(Rechnung|Facture|Bill|Fattura)\s*:", t) else ""
        f = re.search(r"\b1\.\s*([^.]*?:\s*[\d’',.]+ \w+)\.", t)
        p = re.search(r"\b2\.[^.]*\.\s*([^.]*?:\s*[\d’',.]+ \w+)\.", t)
        mid = " ".join(x.group(1) + "." for x in (f, p) if x)
        tail = t[m.end():]
        q = re.search(r"[^.?]*\?\s*$", tail)
        return " ".join(x for x in (head, mid, m.group(1), q.group(0).strip() if q else "") if x)
    if len(t) <= limit or re.search(r"\b(Rechnung|Facture|Bill|Fattura)\s*:", t):
        return t
    sents = re.split(r"(?<=[.!?])\s+(?=[A-ZÄÖÜÉÈ0-9«])", t)
    out = ""
    for x in sents:
        if out and len(out) + len(x) > limit:
            break
        out = (out + " " + x).strip()
    return (out + (" " + MORE.get(lang, MORE["de"]) if offer else "")) if out != t else t


async def shape(r: dict, call_id: str | None) -> dict:
    """Add r['spoken'] / r['dialect']: the agent's Standard German answer in the call's dialect."""
    has_q = bool(r.get("follow_up") and r.get("outcome") != "clarify")
    spoken = for_voice(r.get("text", ""), r.get("lang") or "de", offer=not has_q)
    if r.get("follow_up") and r.get("outcome") != "clarify":
        spoken += " " + r["follow_up"]
    r["spoken"], r["dialect"] = spoken, None
    if not call_id:
        r["spoken"] = _phone_digits(spoken)
        return r
    _, _, _, bernese_text = mods()
    c = call(call_id)
    target = voice_of(c)
    if target and spoken and (r.get("lang") or "de") == "de":
        jobs = [bernese_text.to_bernese_detail(spoken, target)]
        if target == "bern" and c["announce"]:
            jobs.append(bernese_text.phrase("switch", "bern"))
        try:
            res = await asyncio.gather(*jobs)
        except Exception:  # noqa: BLE001
            res = [{"text": None, "reason": "error"}]
        if res[0].get("text"):
            r["spoken"], r["dialect"] = res[0]["text"], target
            if len(res) > 1 and res[1].get("text"):
                r["spoken"] = res[1]["text"] + " " + r["spoken"]
                r["announcement"] = res[1]["text"]
                c["announce"] = False
        else:
            r["bern_rejected"] = res[0].get("reason")
    r["spoken"] = _phone_digits(r["spoken"])
    return r


async def phrase(kind: str, call_id: str | None, context: str = "") -> dict:
    _, _, _, bernese_text = mods()
    d = voice_of(call(call_id)) or "hd"
    out = await bernese_text.phrase(kind, d, context)
    out["dialect"] = None if d == "hd" else d
    return out


async def tts(text: str, lang: str = "de", dialect: str | None = None, speed: float | None = None) -> bytes | None:
    try:
        _, _, tts_bern, _ = mods()
        # native Bernese caller (5 Dec): "too quick, especially numbers" -> a bit slower than the speech default (1.15)
        return await tts_bern.tts(_phone_digits(spoken_dates(text, lang or "de")), lang or "de", dialect, speed or VOICE_SPEED)
    except Exception:  # noqa: BLE001
        return None
