"""Open-weights voices for the voicebot (EXP-S020/S022). Piper/VITS ONNX on CPU, no cloud. Nothing trained by us.

LOCKED 2026-12-05 (EXP-S027): the Bern voice (de_CH-swissdial_be-medium, speed 1.15, 0.25 s sentence pause, Bernese
number words) was approved by a native Bernese listener. Do not change model, speed or text preprocessing for "bern"
without a new listening check.

Voices
  "bern" de_CH-swissdial_be-medium  Bärndütsch, female   d41k4n/piper-swissdial (SwissDial v1.1, ETH Zürich MTC)
  "zh"   de_CH-swissdial_zh-medium  Züritüütsch, female  same repo                                 CC-BY-NC-4.0
  "lu"   de_CH-swissdial_lu-medium  Luzern, male         same repo                                 CC-BY-NC-4.0
  "hd"   de_DE-thorsten-medium      Standard German      rhasspy/piper-voices (Thorsten-Voice)     CC0
Dialect voices expect dialect text (see bernese_text.py); "hd" reads the normal Standard German answer.
Numbers: dialect text -> Swiss number words (bernese_text.speak_numbers); "hd" -> German reading.
Speed: `speed` 1.0 = model default; > 1 slower (testers found 1.0 a little fast; default 1.15). A short pause is
inserted between sentences. French / Italian / English: no voice -> None (caller falls back to browser speech).

API: `async tts(text, lang="de", dialect=None, speed=None) -> bytes | None` (WAV, never raises).
"""
from __future__ import annotations

import asyncio
import io
import re
import threading
import wave
from pathlib import Path

try:
    from . import bernese_text as _bt
except ImportError:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import bernese_text as _bt

_M = Path(__file__).resolve().parents[1] / "models"
_CH = _M / "piper-swissdial/de/de_CH"
VOICES = {"bern": _CH / "swissdial_be/medium/de_CH-swissdial_be-medium.onnx",
          "zh": _CH / "swissdial_zh/medium/de_CH-swissdial_zh-medium.onnx",
          "lu": _CH / "swissdial_lu/medium/de_CH-swissdial_lu-medium.onnx",
          "hd": _M / "piper-voices/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx"}
DIALECT_VOICES = {"bern", "zh", "lu"}
DEFAULT_SPEED = 1.15
SENTENCE_PAUSE = 0.25  # seconds
PROVIDER = "Piper voices: SwissDial (Bern/Zürich/Luzern) + Thorsten (Standard German), open-weights, local CPU"
_loaded: dict = {}
_lock = threading.Lock()


def _voice(name: str):
    with _lock:
        if name not in _loaded:
            from piper_tts import PiperVoice
            _loaded[name] = PiperVoice.load(VOICES[name])
        return _loaded[name]


def synth(text: str, voice: str, speed: float = DEFAULT_SPEED) -> bytes:
    from piper_tts.config import SynthesisConfig
    v = _voice(voice)
    cfg = SynthesisConfig(length_scale=max(0.7, min(1.8, speed)), sentence_silence=SENTENCE_PAUSE)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        v.synthesize_wav(text, wf, syn_config=cfg)
    return buf.getvalue()


def voice_text(text: str, dialect: str | None) -> str:
    """What the voice reads: no citation marks, no list markers, Swiss thousands merged, dialect number words."""
    t = re.sub(r"\[\d+\]", "", text)
    t = re.sub(r"(?<![\d.,])(\d{1,3})(?:[’'.’  ](\d{3}))+(?!\d)", lambda m: re.sub(r"\D", "", m.group(0)), t)
    t = re.sub(r"(^|(?<=[\s.:]))\d{1,2}\.\s+(?=[A-ZÄÖÜ])", "", t)
    return _bt.speak_numbers(t) if dialect in DIALECT_VOICES else t


async def tts(text: str, lang: str = "de", dialect: str | None = None, speed: float | None = None) -> bytes | None:
    if not text or (lang or "de") != "de":
        return None
    try:
        name = dialect if dialect in VOICES else "hd"
        return await asyncio.to_thread(synth, voice_text(text, name), name, speed or DEFAULT_SPEED)
    except Exception:  # noqa: BLE001
        return None


def warmup() -> None:
    for n in VOICES:
        try:
            synth("Grüessech.", n)
        except Exception:  # noqa: BLE001
            pass
