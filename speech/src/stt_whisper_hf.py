"""Open-weights Whisper speech-to-text (Hugging Face transformers, local, self-hosted). EXPERIMENT (EXP-S004).

Same contract as src/voicebot/voice.stt: async stt(wav, lang=None) -> str | None, never raises.
Env knobs (for the eval): WHISPER_MODEL_DIR (default speech/models/flix-large-v3-sg),
WHISPER_DEVICE (mps|cpu, default mps if available). The model is loaded once, on first use.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import threading
from pathlib import Path

_SPEECH = Path(__file__).resolve().parents[1]
MODEL_DIR = Path(os.environ.get("WHISPER_MODEL_DIR", _SPEECH / "models" / "flix-large-v3-sg"))
PROVIDER = f"whisper open-weights ({MODEL_DIR.name}, local)"
_LANG = {"de": "german", "fr": "french", "it": "italian", "en": "english"}
_lock = threading.Lock()
_state: dict = {}


def _load():
    with _lock:
        if "model" not in _state:
            import torch
            from transformers import WhisperForConditionalGeneration, WhisperProcessor
            dev = os.environ.get("WHISPER_DEVICE") or ("mps" if torch.backends.mps.is_available() else "cpu")
            dtype = torch.float16 if dev != "cpu" else torch.float32
            proc = WhisperProcessor.from_pretrained(MODEL_DIR)
            model = WhisperForConditionalGeneration.from_pretrained(MODEL_DIR, torch_dtype=dtype).to(dev).eval()
            _state.update(model=model, proc=proc, dev=dev, dtype=dtype, torch=torch)
    return _state


def _decode_16k(wav: bytes):
    import numpy as np
    if not shutil.which("ffmpeg"):
        return None
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000", "-f", "f32le", "pipe:1"],
                       input=wav, capture_output=True)
    if p.returncode != 0 or not p.stdout:
        return None
    return np.frombuffer(p.stdout, dtype=np.float32)


def _transcribe(wav: bytes, lang: str | None) -> str | None:
    audio = _decode_16k(wav)
    if audio is None or len(audio) < 1600:
        return None
    s = _load()
    torch = s["torch"]
    feats = s["proc"](audio, sampling_rate=16000, return_tensors="pt").input_features.to(s["dev"], s["dtype"])
    kw = {"task": "transcribe", "num_beams": 1, "max_new_tokens": 220}
    if lang in _LANG:
        kw["language"] = _LANG[lang]
    with torch.inference_mode():
        ids = s["model"].generate(feats, **kw)
    return s["proc"].batch_decode(ids, skip_special_tokens=True)[0].strip() or None


def warmup() -> None:
    """Load weights ahead of the first call (first load takes several seconds)."""
    try:
        _load()
    except Exception:  # noqa: BLE001
        pass


async def stt(wav: bytes, lang: str | None = None) -> str | None:
    if len(wav) < 2000:
        return None
    try:
        return await asyncio.to_thread(_transcribe, wav, lang)
    except Exception:  # noqa: BLE001
        return None
