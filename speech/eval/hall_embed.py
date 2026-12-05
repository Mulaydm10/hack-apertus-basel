"""EXP-S028 step 1: "hall" augmentation + Flix layer-24 embeddings (MLX, same model/weights as live STT).

Live failure (EXP-S027): a Bernese tester in a noisy hackathon hall scored 0.0-0.5 on most turns. Training clips are
clean single-speaker read speech. This simulates the live room on every ASGDTS clip:
  room reverb (RT60 0.2-0.9 s) · babble of 1-3 other speakers (SNR 0-15 dB) · a bystander's segment inside the clip
  (30 %) · ambient noise · laptop-mic band limits / gain / clipping · then the runtime front-end `dialect_id.focus()`.
Two independent copies per clip: "train" (all clips) and "test" (10 clips per speaker, other seed, other babble).
Resumable; writes data_ext/hall_L24.npz. Usage: ../.venv/bin/python eval/hall_embed.py
"""
import csv, json, sys, time, zlib
from pathlib import Path
import numpy as np
import scipy.signal as ss
SP = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(SP / "src"))
import stt_accent as S, stt_whisper_hf as W, dialect_id as D

CLIPS = SP / "data_ext/asgdts/Clickworker_Test_Set/clips"
OUT = SP / "data_ext/hall_L24.npz"
SR = 16000


def rir(rng, rt60):
    n = int(SR * rt60 * 1.2); t = np.arange(n) / SR
    h = rng.standard_normal(n) * np.exp(-6.9 * t / rt60)
    h[0] = 1.0 / max(1e-3, rng.uniform(0.3, 1.0))  # direct path vs reverberant energy
    return (h / np.sqrt((h ** 2).sum())).astype(np.float32)


def rms(x):
    return float(np.sqrt(np.mean(x ** 2) + 1e-12))


def mix_at(x, n, snr_db):
    n = n[: len(x)] if len(n) >= len(x) else np.pad(n, (0, len(x) - len(n)))
    return x + n * (rms(x) / max(rms(n), 1e-9)) * 10 ** (-snr_db / 20)


def pink(rng, n):
    w = rng.standard_normal(n); f = np.fft.rfft(w); f /= np.sqrt(np.arange(1, len(f) + 1)); return np.fft.irfft(f, n)


def hall(x, rng, others):
    """others: list of (audio) from OTHER speakers."""
    x = x.copy()
    if rng.random() < 0.85:
        h = rir(rng, rng.uniform(0.2, 0.9)); x = ss.fftconvolve(x, h)[: len(x)]
    if rng.random() < 0.3 and others:  # bystander segment inside the clip (before or after the target)
        o = others[0]; seg = o[: int(SR * rng.uniform(1.5, 5))] * (rms(x) / max(rms(o), 1e-9)) * 10 ** (rng.uniform(-9, 0) / 20)
        x = np.concatenate([seg, np.zeros(int(SR * 0.3)), x] if rng.random() < 0.5 else [x, np.zeros(int(SR * 0.3)), seg])
    if rng.random() < 0.75 and others:  # babble
        k = int(rng.integers(1, 4)); b = np.zeros(len(x), np.float32)
        for o in others[1:1 + k] or others[:1]:
            st = int(rng.integers(0, max(1, len(o) - 1)))
            seg = np.resize(np.roll(o, -st), len(x)); b += ss.fftconvolve(seg, rir(rng, rng.uniform(0.4, 1.0)))[: len(x)]
        x = mix_at(x, b, rng.uniform(0, 15))
    if rng.random() < 0.6:
        x = mix_at(x, pink(rng, len(x)), rng.uniform(8, 25))
    if rng.random() < 0.8:
        lo, hi = rng.uniform(80, 250), rng.uniform(4500, 7800)
        x = ss.sosfilt(ss.butter(4, [lo, hi], btype="band", fs=SR, output="sos"), x)
    x = x * 10 ** (rng.uniform(-20, 6) / 20)
    if rng.random() < 0.1:
        x = np.tanh(3 * x) / 3
    return np.clip(x, -1, 1).astype(np.float32)


def main():
    meta = list(csv.DictReader(open(SP / "data_ext/asgdts/Clickworker_Test_Set/all.tsv"), delimiter="\t"))
    excl = set(json.load(open(SP / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])
    meta = [r for r in meta if r["client_id"] not in excl]
    by_spk = {}
    for r in meta: by_spk.setdefault(r["client_id"], []).append(r["path"])
    rng0 = np.random.default_rng(7)
    jobs = [(r["path"], "train") for r in meta]
    for s, ps in by_spk.items():
        jobs += [(p, "test") for p in rng0.permutation(ps)[:10]]
    done = {}
    if OUT.exists():
        z = np.load(OUT); done = {(p, k): i for i, (p, k) in enumerate(zip(z["path"], z["kind"]))}
        X, P, K = list(z["X"]), list(z["path"]), list(z["kind"])
    else:
        X, P, K = [], [], []
    spk_of = {r["path"]: r["client_id"] for r in meta}; allp = [r["path"] for r in meta]
    cache = {}
    def load(p):
        if p not in cache:
            if len(cache) > 400: cache.clear()
            cache[p] = W._decode_16k((CLIPS / p).read_bytes())
        return cache[p]
    todo = [j for j in jobs if j not in done]
    print(f"clips {len(meta)}, jobs {len(jobs)}, already {len(done)}, todo {len(todo)}", flush=True)
    assert S._use_mlx()
    t0 = time.time()
    for i, (p, kind) in enumerate(todo):
        rng = np.random.default_rng(zlib.crc32(f"{p}|{kind}".encode()))
        others = []
        while len(others) < 4:
            q = allp[int(rng.integers(len(allp)))]
            if spk_of[q] != spk_of[p]:
                a = load(q)
                if a is not None: others.append(a)
        x = load(p)
        if x is None: continue
        y = D.focus(hall(x, rng, others))
        v = D.embed_audio_mlx(y)
        if v is None: continue
        X.append(v.astype(np.float16)); P.append(p); K.append(kind)
        if (i + 1) % 250 == 0 or i + 1 == len(todo):
            np.savez(OUT, X=np.array(X), path=np.array(P), kind=np.array(K))
            el = time.time() - t0
            print(f"  {i + 1}/{len(todo)}  {el / 60:.1f} min, eta {el / (i + 1) * (len(todo) - i - 1) / 60:.0f} min", flush=True)


if __name__ == "__main__":
    main()
