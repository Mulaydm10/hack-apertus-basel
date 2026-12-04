"""Speech in and out. Interface ported from FixFlow (app/voice.py): stt(wav, lang) / tts(text, lang).

TEMPORARY provider: ElevenLabs (Scribe STT, multilingual TTS). It is a cloud service, so it is
labelled as such in the UI and the report; the Swiss-German open-weights ASR replaces `stt()` later
without touching any caller. Both functions return None on any failure, and the browser then uses
its own speech engine, so a call never goes silent.
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx

_KEY_FILE = Path.home() / ".config" / "elevenlabs" / "api_key"
PROVIDER = "elevenlabs (temporary, cloud)"
VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
LANG_CODE = {"de": "deu", "fr": "fra", "en": "eng", "it": "ita"}


STT_URL = os.environ.get("STT_URL", "").strip()   # open-weights Whisper on our own machine (tunnel)
# Organiser rule: only Apertus + open-weights models at runtime. Cloud speech only when explicitly allowed (dev).
CLOUD_OK = os.environ.get("VOICE_ALLOW_CLOUD", "") == "1"
if STT_URL:
    PROVIDER = "open-weights Whisper (own server)"


def _key() -> str | None:
    if not CLOUD_OK:
        return None
    k = os.environ.get("ELEVENLABS_API_KEY")
    if not k and _KEY_FILE.exists():
        k = _KEY_FILE.read_text().strip()
    return k or None


def enabled() -> bool:
    return bool(STT_URL or _key())


async def stt(wav: bytes, lang: str | None = None) -> str | None:
    """Speech to text. Language is auto-detected unless given (Swiss German comes out as German text)."""
    if STT_URL and len(wav) >= 2000:
        # contract: POST multipart "file" (16 kHz mono wav) [+ "lang"] -> JSON {"text": "..."}
        try:
            tok = os.environ.get("STT_TOKEN", "")
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.post(STT_URL, headers={"Authorization": f"Bearer {tok}"} if tok else {},
                                 data={"lang": lang or ""}, files={"file": ("utt.wav", wav, "audio/wav")})
            if r.status_code == 200:
                return (r.json().get("text") or "").strip() or None
        except Exception:  # noqa: BLE001
            pass
        return None
    key = _key()
    if not key or len(wav) < 2000:
        return None
    data = {"model_id": "scribe_v1", "tag_audio_events": "false"}
    if lang in LANG_CODE and os.environ.get("STT_FORCE_LANG"):
        data["language_code"] = LANG_CODE[lang]
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": key},
                             data=data, files={"file": ("utt.wav", wav, "audio/wav")})
        if r.status_code != 200:
            return None
        return (r.json().get("text") or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


async def tts(text: str, lang: str = "de") -> bytes | None:
    key = _key()
    if not key or not text.strip():
        return None
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}?output_format=mp3_44100_64",
                             headers={"xi-api-key": key, "Content-Type": "application/json"},
                             json={"text": text[:1500], "model_id": "eleven_flash_v2_5",
                                   "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}})
        return r.content if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None
