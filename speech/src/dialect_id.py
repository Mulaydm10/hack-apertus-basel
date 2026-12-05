"""Swiss German dialect identification from audio. EXPERIMENT (EXP-S006, in progress).

Audio -> Flix (Whisper-large-v3 Swiss German) encoder -> mean+std pooled embedding -> small linear classifier.
Reuses the encoder already loaded by stt_whisper_hf, so at runtime it costs one extra encoder pass at most
(and none if wired to share the transcription pass later).

Regions follow STT4SG-350 / the ZHAW paper: Basel, Bern, Graubünden, Innerschweiz, Ostschweiz, Wallis, Zürich.
Honest evaluation = train on corpus speakers, test on unseen speakers (held-out speakers + the 10 official files).
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np

import stt_whisper_hf as _w  # same folder; shares the loaded Flix model

CANTON_TO_REGION = {
    "BS": "Basel", "BL": "Basel",
    "BE": "Bern", "FR": "Bern", "SO": "Bern",
    "VS": "Wallis",
    "LU": "Innerschweiz", "UR": "Innerschweiz", "SZ": "Innerschweiz", "OW": "Innerschweiz",
    "NW": "Innerschweiz", "ZG": "Innerschweiz",
    "ZH": "Zürich", "SH": "Zürich",
    "SG": "Ostschweiz", "TG": "Ostschweiz", "AR": "Ostschweiz", "AI": "Ostschweiz", "GL": "Ostschweiz",
    "GR": "Graubünden",
    "AG": "Aargau",  # mixed region; kept separate, may be dropped from training
}
CLASSIFIER = Path(__file__).resolve().parents[1] / "models" / "dialect_head.npz"
_head: dict = {}


def embed_audio(audio: np.ndarray) -> np.ndarray | None:
    """16 kHz float32 mono -> 2*d vector (mean+std over real frames of the encoder layer chosen in training)."""
    if audio is None or len(audio) < 8000:
        return None
    s = _w._load()
    torch = s["torch"]
    audio = audio[: 16000 * 30]
    feats = s["proc"](audio, sampling_rate=16000, return_tensors="pt").input_features.to(s["dev"], s["dtype"])
    layer = int(_load_head().get("layer", 32))
    with torch.inference_mode():
        h = s["model"].model.encoder(feats, output_hidden_states=True).hidden_states[layer][0]  # 50 frames/s
    n = max(1, min(h.shape[0], int(len(audio) / 16000 * 50)))
    h = h[:n].float()
    return torch.cat([h.mean(0), h.std(0)]).cpu().numpy()


def focus(audio: np.ndarray, max_sec: float = 20.0) -> np.ndarray:
    """Runtime front-end (EXP-S028): keep the loud, close-to-the-mic speech of the caller, drop pauses and quieter
    background talkers; cap the length. 20 ms frames above -12 dB of the 95th-percentile frame level, 150 ms hangover.
    Falls back to the input if less than 1 s would remain."""
    if audio is None or len(audio) < 8000:
        return audio
    f = 320
    n = len(audio) // f
    e = np.sqrt((audio[: n * f].reshape(n, f) ** 2).mean(1) + 1e-12)
    keep = e >= 0.25 * np.percentile(e, 95)
    keep = np.convolve(keep.astype(float), np.ones(15), "same") > 0  # hangover ~150 ms each side
    out = audio[: n * f].reshape(n, f)[keep].reshape(-1)
    if len(out) < 16000:
        out = audio
    return out[: int(16000 * max_sec)].astype(np.float32)


def embed_audio_mlx(audio: np.ndarray) -> np.ndarray | None:
    """Same features as embed_audio (Flix layer L mean+std; cos = 1.000 vs PyTorch) on the MLX 8-bit model that the
    live STT already holds in memory. Returns None if MLX is unavailable."""
    if audio is None or len(audio) < 8000:
        return None
    try:
        from . import stt_accent as _s
    except ImportError:
        import stt_accent as _s
    if not _s._use_mlx():
        return None
    import mlx.nn as nn
    from mlx_whisper.audio import N_SAMPLES, log_mel_spectrogram, pad_or_trim
    mx, m = _s._mlx["mx"], _s._mlx["model"]
    layer = int(_load_head().get("layer", 24))
    audio = audio[:N_SAMPLES]
    with _s._mlx_lock:
        mel = log_mel_spectrogram(pad_or_trim(mx.array(audio), N_SAMPLES), n_mels=m.dims.n_mels)[None].astype(mx.float16)
        enc = m.encoder
        x = nn.gelu(enc.conv1(mel)); x = nn.gelu(enc.conv2(x)); x = x + enc._positional_embedding
        for b in enc.blocks[:layer]:
            x, _, _ = b(x)
        n = max(1, min(x.shape[1], int(len(audio) / 16000 * 50)))
        h = x[0, :n].astype(mx.float32)
        mu = h.mean(0)
        sd = mx.sqrt(((h - mu) ** 2).sum(0) / max(1, n - 1))  # unbiased, as torch.std
        v = mx.concatenate([mu, sd]); mx.eval(v)
    return np.array(v)


def embed_wav(wav: bytes) -> np.ndarray | None:
    return embed_audio(_w._decode_16k(wav))


def _load_head():
    if not _head and CLASSIFIER.exists():
        z = np.load(CLASSIFIER, allow_pickle=False)
        _head.update(W=z["W"], b=z["b"], mu=z["mu"], sd=z["sd"], labels=[str(x) for x in z["labels"]],
                     layer=int(z["layer"]) if "layer" in z else 32)
    return _head


def predict_vec(v: np.ndarray) -> dict | None:
    h = _load_head()
    if not h:
        return None
    logits = ((v - h["mu"]) / h["sd"]) @ h["W"] + h["b"]
    p = np.exp(logits - logits.max()); p /= p.sum()
    i = int(p.argmax())
    return {"dialect": h["labels"][i], "confidence": round(float(p[i]), 3),
            "scores": {l: round(float(x), 3) for l, x in zip(h["labels"], p)}}


async def dialect(wav: bytes) -> dict | None:
    """{"dialect", "confidence", "scores"} or None. Never raises."""
    try:
        v = await asyncio.to_thread(embed_wav, wav)
        return predict_vec(v) if v is not None else None
    except Exception:  # noqa: BLE001
        return None


# ---- Bern detector (EXP-S014): the shipped dialect feature. The 6-way head above stays a hint only (~67 %). ----
BERN_HEAD = Path(__file__).resolve().parents[1] / "models" / "dialect_bern.npz"
# EXP-S028: second head trained with simulated hall audio (reverb, babble, bystanders, laptop mic). Score = max of the
# two heads, threshold 0.7. Held-out speakers, 6-turn calls, 2-of-3 rule: clean BE by turn 3 87 %, false switch 9.2 %
# (v3 alone: 87 %, 9.8 %); hall BE by turn 3/4/6 65/74/87 %, false 9.0 % (v3 alone: 32/42/65 %, 2.9 %).
BERN_HALL_HEAD = BERN_HEAD.with_name("dialect_bern_hall.npz")
BERN_THR = 0.7
_bern_heads: list = []


def p_bern_vec(v) -> float | None:
    """p(Bern) for one layer-24 embedding: max over the clean (v3) and hall (v4) heads."""
    if not _bern_heads:
        for f in (BERN_HEAD, BERN_HALL_HEAD):
            if f.exists():
                z = np.load(f, allow_pickle=False)
                _bern_heads.append({k: z[k] for k in ("W", "b", "mu", "sd")})
    if not _bern_heads or v is None:
        return None
    ps = []
    for z in _bern_heads:
        lg = ((v - z["mu"]) / z["sd"]) @ z["W"] + z["b"]
        ps.append(float(np.exp(lg[1] - np.logaddexp(lg[0], lg[1]))))
    return max(ps)


async def bernese(wav: bytes, lang: str | None = None) -> dict | None:
    """{"bernese": bool, "p_bern": float, "threshold": float} or None. Never raises.
    Pass `lang` from stt_accent.stt_detail(): the detector is trained on Swiss German only, so for any lang other than
    "de" it returns bernese=False without scoring (French audio can score high, EXP-S018).
    EXP-S028: focus() front-end (near-mic speech, <= 20 s) + max(v3 clean head, hall head) at thr 0.7. Use per turn
    with the 2-of-3 rule (switch when 2 of the last 3 German turns >= thr). A miss = Standard German."""
    if lang and lang != "de":
        return {"bernese": False, "p_bern": 0.0, "threshold": BERN_THR, "skipped": f"lang={lang}"}
    try:
        def run():
            a = _w._decode_16k(wav)
            return None if a is None else p_bern_vec(embed_audio(focus(a)))
        p = await asyncio.to_thread(run)
        if p is None:
            return None
        return {"bernese": p >= BERN_THR, "p_bern": round(p, 3), "threshold": BERN_THR}
    except Exception:  # noqa: BLE001
        return None