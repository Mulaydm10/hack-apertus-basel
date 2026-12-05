"""Accent-robust Swiss speech-to-text — drop-in for src/voicebot/voice.stt (see speech/context/03_interface.md).

Pipeline (all open-weights, runs locally / self-hosted — organiser runtime rule):
  WAV -> 16 kHz mono -> Flix-AI/flix-swissgerman-full (Whisper-large-v3 fine-tuned on ~1,367 h Swiss German,
  Apache-2.0) encoder pass -> language ID from the same pass (de / fr / it / en) -> decode in that language
  (Swiss German comes out as Standard German; French stays French) -> normalize.py (dialect/French number words
  -> digits, Swiss thousands, self-corrections).

Contract: `async stt(wav, lang=None) -> str | None` never raises, returns None on any failure.
Extra:    `async stt_detail(wav, lang=None) -> dict | None` with text, lang, confidence, numbers, uncertain
          numbers (for "Habe ich richtig verstanden: 300 Franken?"), corrections, timings.
Measured: speech/experiments/LOG.md (EXP-S004, S010, S011).
Env: WHISPER_MODEL_DIR (default speech/models/flix-large-v3-sg), WHISPER_DEVICE (mps|cuda|cpu).
"""
from __future__ import annotations

import asyncio
import math
import re
import time

try:  # inside a package (after merge)
    from . import normalize as _norm, stt_whisper_hf as _w
except ImportError:  # loaded as a plain file (speech/eval/score.py)
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import normalize as _norm
    import stt_whisper_hf as _w

PROVIDER = "Flix Swiss German Whisper (open-weights, local; MLX 8-bit on Apple GPU, PyTorch fallback)"
_LANGS = ("de", "fr", "it", "en")
FR_THRESHOLD = 0.35  # German audio scores ~1.0 'de'; French 0.57-0.83 'fr' even on phone+noise (EXP-S011)
FRANCHISES = {300, 500, 1000, 1500, 2000, 2500}  # adult deductibles (children: 0-600); used only to FLAG, never to change


import os
import threading
from pathlib import Path

# Runtime: MLX (Apple GPU, 8-bit weights of the same Flix model, EXP-S012) if available, else PyTorch.
_MLX_DIR = os.environ.get("STT_MLX_DIR", str(Path(__file__).resolve().parents[1] / "models/flix-large-v3-sg-mlx-q8"))
_BACKEND = os.environ.get("STT_BACKEND", "auto")  # auto | mlx | torch
_mlx: dict = {}
_mlx_lock = threading.Lock()


def _use_mlx() -> bool:
    if _BACKEND == "torch":
        return False
    if not _mlx:
        with _mlx_lock:
            if not _mlx:
                try:
                    import mlx.core as mx
                    from mlx_whisper.load_models import load_model
                    from mlx_whisper.tokenizer import get_tokenizer
                    m = load_model(_MLX_DIR, dtype=mx.float16)
                    _mlx.update(mx=mx, model=m, tok=get_tokenizer(True, num_languages=m.num_languages,
                                                                  language="de", task="transcribe"), ok=True)
                except Exception:  # noqa: BLE001  (no Apple GPU / package / weights -> PyTorch path)
                    _mlx["ok"] = False
    return bool(_mlx.get("ok"))


def warmup() -> None:
    if _use_mlx():
        _detect_and_transcribe_mlx(b"", None, audio=__import__("numpy").zeros(16000 * 3, dtype="float32"))
    else:
        _w.warmup()


def _detect_and_transcribe_mlx(wav: bytes, lang: str | None, audio=None) -> dict | None:
    from mlx_whisper.audio import N_SAMPLES, log_mel_spectrogram, pad_or_trim
    from mlx_whisper.decoding import DecodingOptions, decode, detect_language
    if audio is None:
        audio = _w._decode_16k(wav)
    if audio is None or len(audio) < 1600:
        return None
    mx, model = _mlx["mx"], _mlx["model"]
    t0 = time.perf_counter()
    with _mlx_lock:  # one GPU stream; calls are serialised
        mel = log_mel_spectrogram(pad_or_trim(mx.array(audio[:N_SAMPLES]), N_SAMPLES), n_mels=model.dims.n_mels)
        enc = model.embed_audio(mel[None].astype(mx.float16))
        probs = {}
        if lang not in _LANGS:
            _, lp = detect_language(model, enc, _mlx["tok"])
            lp = lp[0] if isinstance(lp, list) else lp
            tot = sum(lp.get(l, 0.0) for l in _LANGS) or 1.0
            probs = {l: round(lp.get(l, 0.0) / tot, 3) for l in _LANGS}
            lang = "fr" if probs["fr"] >= FR_THRESHOLD else max(probs, key=probs.get)
        t_lid = time.perf_counter()
        r = decode(model, enc, DecodingOptions(language=lang, task="transcribe", temperature=0.0,
                                               without_timestamps=True, fp16=True))[0]
    return {"raw": r.text.strip(), "lang": lang, "lang_probs": probs, "confidence": round(math.exp(r.avg_logprob), 3),
            "ms_lid": round((t_lid - t0) * 1000), "ms_total": round((time.perf_counter() - t0) * 1000)}


def _detect_and_transcribe(wav: bytes, lang: str | None) -> dict | None:
    if _use_mlx():
        return _detect_and_transcribe_mlx(wav, lang)
    return _detect_and_transcribe_torch(wav, lang)


def _detect_and_transcribe_torch(wav: bytes, lang: str | None) -> dict | None:
    audio = _w._decode_16k(wav)
    if audio is None or len(audio) < 1600:
        return None
    s = _w._load()
    torch, model, proc = s["torch"], s["model"], s["proc"]
    tok = proc.tokenizer
    t0 = time.perf_counter()
    feats = proc(audio[: 16000 * 30], sampling_rate=16000, return_tensors="pt").input_features.to(s["dev"], s["dtype"])
    with torch.inference_mode():
        enc = model.model.encoder(feats)
        probs = {}
        if lang not in _LANGS:
            sot = torch.tensor([[tok.convert_tokens_to_ids("<|startoftranscript|>")]], device=s["dev"])
            logits = model(encoder_outputs=enc, decoder_input_ids=sot).logits[0, -1].float()
            ids = [tok.convert_tokens_to_ids(f"<|{l}|>") for l in _LANGS]
            p = torch.softmax(logits[ids], 0).tolist()
            probs = {l: round(x, 3) for l, x in zip(_LANGS, p)}
            lang = "fr" if probs["fr"] >= FR_THRESHOLD else max(probs, key=probs.get)
        t_lid = time.perf_counter()
        out = model.generate(encoder_outputs=enc, language={"de": "german", "fr": "french", "it": "italian",
                                                            "en": "english"}[lang],
                             task="transcribe", num_beams=1, max_new_tokens=220,
                             return_dict_in_generate=True, output_scores=True)
    text = proc.batch_decode(out.sequences, skip_special_tokens=True)[0].strip()
    lp = model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)[0].float()
    conf = math.exp(float(lp.mean())) if lp.numel() else 0.0
    return {"raw": text, "lang": lang, "lang_probs": probs, "confidence": round(conf, 3),
            "ms_lid": round((t_lid - t0) * 1000), "ms_total": round((time.perf_counter() - t0) * 1000)}


_REPEAT = re.compile(r"\b(\S+(?:\s+\S+){0,3}?)(?:[\s,.…]+\1\b){3,}[,.…]?", re.I)


def _collapse_repeats(text: str) -> tuple[str, bool]:
    """Whisper loops on hesitation/noise ("äh, äh, äh, …" x80, seen in a live demo call). A 1-4 word unit repeated 4+
    times in a row is kept once; the turn is flagged so the agent can ask again."""
    out = _REPEAT.sub(lambda m: m.group(1), text)
    out = re.sub(r"\b(äh|ähm|ehm|hm|mhm)\b[,.]?\s*", "", out, flags=re.I).strip(" ,") if out != text else out
    return re.sub(r"\s{2,}", " ", out).strip(), out != text


# Whisper invents subtitle credits on silence/noise (live demo 2026-12-05: "SWISS TXT AG – 2020"). Whole turn dropped
# -> None, so the caller is asked to repeat. Only credit-like strings; normal sentences never match.
_HALLU = re.compile(r"swiss\s*txt|untertitel|©|copyright\W*\d{4}|amara\.org|f(ü|ue)rs\s+zuschauen|sous-titr|"
                    r"^\W*(srf|zdf|ard|swr)\W*(\d{4})?\W*$", re.I)


def is_hallucination(text: str) -> bool:
    return bool(_HALLU.search(text or ""))


def _uncertain_numbers(text: str) -> list[str]:
    """Amounts a voicebot should read back before calculating. Never edits the text."""
    flags = []
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(Franken|francs|CHF)", text, re.I):
        v = float(m.group(1).replace(",", "."))
        if not v.is_integer() and v < 10:  # "3,5 Franken" where "300" was said (EXP-S005, S010)
            flags.append(m.group(0))
    fm = re.search(r"(franchise)\D{0,25}?(\d+(?:[.,]\d+)?)", text, re.I)
    if fm:
        v = float(fm.group(2).replace(",", "."))
        if v not in FRANCHISES and not (v.is_integer() and 0 <= v <= 600 and v % 100 == 0):
            flags.append(f"{fm.group(1)} {fm.group(2)}")
    return sorted(set(flags))


async def stt_detail(wav: bytes, lang: str | None = None) -> dict | None:
    if not wav or len(wav) < 2000:
        return None
    try:
        r = await asyncio.to_thread(_detect_and_transcribe, wav, lang)
        if not r or not r["raw"]:
            return None
        raw, looped = _collapse_repeats(r["raw"])
        if not raw or is_hallucination(raw):
            return None
        n = _norm.normalize_detail(raw, r["lang"])
        return {"text": n["text"], "raw": r["raw"], "lang": r["lang"], "lang_probs": r["lang_probs"],
                "confidence": round(r["confidence"] * (0.5 if looped else 1), 3), "numbers": n["numbers"], "corrections": n["corrections"],
                "numbers_uncertain": _uncertain_numbers(n["text"]), "dialect": None, "repetition_collapsed": looped,
                "ms": {"lid": r["ms_lid"], "total": r["ms_total"]}, "provider": PROVIDER}
    except Exception:  # noqa: BLE001
        return None


async def stt(wav: bytes, lang: str | None = None) -> str | None:
    d = await stt_detail(wav, lang)
    return d["text"] if d else None
