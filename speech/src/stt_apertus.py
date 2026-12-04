"""Speech to text with Apertus v1.5 (audio input) via the Swiss-hosted Keera gateway. EXPERIMENT (EXP-S003).

Same contract as src/voicebot/voice.stt: async stt(wav, lang=None) -> str | None, never raises.
Env knobs (for the eval only): APERTUS_STT_MODEL (default apertus-v1-5-70b), APERTUS_STT_PROMPT (plain|domain).
The key is read at runtime from ../.env or the environment and never printed.
"""
from __future__ import annotations

import asyncio
import base64
import os
import shutil
from pathlib import Path

import httpx

_ENV = Path(__file__).resolve().parents[2] / ".env"
MODEL = os.environ.get("APERTUS_STT_MODEL", "apertus-v1-5-70b")
PROMPT_KIND = os.environ.get("APERTUS_STT_PROMPT", "plain")
PROVIDER = f"apertus v1.5 audio ({MODEL}, Swiss-hosted, prompt={PROMPT_KIND})"

_PLAIN = ("Transcribe this audio exactly. If the speaker uses Swiss German dialect, write it in Standard German. "
          "If the speaker speaks French, write French. Write numbers as digits. Output only the transcript.")
_DOMAIN = (_PLAIN + " Context: a caller asks a Swiss health insurer about costs. Likely terms: Franchise, "
           "Selbstbehalt, Kostenbeteiligung, Prämie, Rechnung, Arztrechnung, Arztpraxis, Versicherung, "
           "Versichertennummer, CSS, Franken, quote-part, franchise, facture.")


def _cfg() -> tuple[str, str | None]:
    env = dict(os.environ)
    if _ENV.exists():
        for line in _ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env.get("LLM_BASE_URL", "https://gateway.keera.ch/api/v1").rstrip("/"), env.get("LLM_API_KEY")


async def _to_16k_mono(wav: bytes) -> bytes:
    if not shutil.which("ffmpeg"):
        return wav
    p = await asyncio.create_subprocess_exec("ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                                             "-f", "wav", "pipe:1", stdin=asyncio.subprocess.PIPE,
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await p.communicate(wav)
    return out if p.returncode == 0 and out else wav


async def stt(wav: bytes, lang: str | None = None) -> str | None:
    base, key = _cfg()
    if not key or len(wav) < 2000:
        return None
    try:
        audio = base64.b64encode(await _to_16k_mono(wav)).decode()
        body = {"model": MODEL, "temperature": 0, "max_tokens": 400, "messages": [{"role": "user", "content": [
            {"type": "text", "text": _DOMAIN if PROMPT_KIND == "domain" else _PLAIN},
            {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}]}]}
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key}"}, json=body)
        if r.status_code != 200:
            return None
        return (r.json()["choices"][0]["message"].get("content") or "").strip() or None
    except Exception:  # noqa: BLE001
        return None
