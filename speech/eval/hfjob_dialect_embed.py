# /// script
# requires-python = ">=3.11"
# dependencies = ["torch", "transformers>=4.45", "soundfile", "scipy", "numpy", "huggingface_hub", "requests"]
# ///
"""EXP-S008 (HF Job): dialect-ID embeddings for several encoders, clean + 3 channel-augmented copies per clip.

Input : /inputs/clips.json (ASGDTS clip list: path, spk, region) — public MIT metadata only.
Audio : downloaded inside the job from the official i4ds Dropbox link (ASGDTS, MIT). No organiser data is used here.
Output: npz per encoder uploaded to the private dataset repo given as argv[1].
"""
import io, json, math, os, sys, tarfile, time, zipfile
from pathlib import Path

import numpy as np
import requests
import soundfile as sf
import torch
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

REPO = sys.argv[1]
ZIP = "https://www.dropbox.com/s/rfmjqkdjox7xstq/clickworker_collection_1.zip?dl=1"
ENCODERS = [  # (name, hf id, kind, layers)
    ("flix", "Flix-AI/flix-swissgerman-full", "whisper", [8, 12, 16, 20, 24, 28, 32]),
    ("whisper_turbo", "openai/whisper-large-v3-turbo", "whisper", [8, 12, 16, 20, 24, 28, 32]),
    ("xlsr300m", "facebook/wav2vec2-xls-r-300m", "w2v", [6, 9, 12, 15, 18, 21, 24]),
    ("xlsr_phoneme", "facebook/wav2vec2-xlsr-53-espeak-cv-ft", "w2v", [6, 9, 12, 15, 18, 21, 24]),
]
N_AUG = 3
T0 = time.time()
log = lambda *a: print(f"[{time.time() - T0:6.0f}s]", *a, flush=True)


def fetch_audio(paths):
    log("downloading ASGDTS zip")
    buf = io.BytesIO()
    with requests.get(ZIP, stream=True, timeout=120) as r:
        r.raise_for_status()
        for ch in r.iter_content(1 << 22):
            buf.write(ch)
    z = zipfile.ZipFile(buf)
    tar = tarfile.open(fileobj=z.open("Clickworker_Test_Set/clips.tar"))
    want, out = set(paths), {}
    for m in tar:
        name = Path(m.name).name
        if name in want:
            a, sr = sf.read(io.BytesIO(tar.extractfile(m).read()), dtype="float32")
            if a.ndim > 1:
                a = a.mean(1)
            out[name] = resample_poly(a, 16000, sr).astype(np.float32) if sr != 16000 else a
    log(f"decoded {len(out)}/{len(want)} clips")
    return out


def pink(n, rng):
    w = rng.standard_normal(n)
    f = np.fft.rfft(w); f /= np.sqrt(np.arange(1, len(f) + 1)); x = np.fft.irfft(f, n)
    return x / (np.std(x) + 1e-9)


def augment(a, rng):
    """Random channel chain: 2-3 of phone band+mu-law, reverb, pink noise, cheap-mic EQ, gain."""
    ops = rng.choice(["phone", "reverb", "noise", "eq", "gain"], size=rng.integers(2, 4), replace=False)
    x = a.copy()
    for op in ops:
        if op == "phone":
            x = sosfilt(butter(6, [300, 3400], btype="band", fs=16000, output="sos"), x)
            x = resample_poly(resample_poly(x, 1, 2), 2, 1)[: len(a)]
            m = np.clip(x / (np.abs(x).max() + 1e-9), -1, 1); mu = 255
            q = np.round((np.sign(m) * np.log1p(mu * np.abs(m)) / np.log1p(mu) + 1) / 2 * mu) / mu * 2 - 1
            x = np.sign(q) * ((1 + mu) ** np.abs(q) - 1) / mu * (np.abs(x).max() + 1e-9)
        elif op == "reverb":
            rt = rng.uniform(0.2, 0.7); n = int(rt * 16000)
            ir = rng.standard_normal(n) * np.exp(-6.9 * np.arange(n) / n); ir[0] = 1
            x = fftconvolve(x, ir)[: len(a)]
        elif op == "noise":
            snr = rng.uniform(8, 20)
            x = x + pink(len(x), rng) * np.std(x) / (10 ** (snr / 20))
        elif op == "eq":
            lo, hi = rng.uniform(80, 250), rng.uniform(4000, 7500)
            x = sosfilt(butter(2, [lo, hi], btype="band", fs=16000, output="sos"), x)
        elif op == "gain":
            x = x * 10 ** (rng.uniform(-8, 8) / 20)
    x = x / max(1.0, np.abs(x).max())
    return x.astype(np.float32)


@torch.inference_mode()
def embed(enc, items, dev):
    name, hf_id, kind, layers = enc
    from transformers import AutoFeatureExtractor
    fe = AutoFeatureExtractor.from_pretrained(hf_id)
    if kind == "whisper":
        from transformers import WhisperModel
        model = WhisperModel.from_pretrained(hf_id, torch_dtype=torch.float16).encoder.to(dev).eval()
        bs = 24
    else:
        from transformers import Wav2Vec2Model
        model = Wav2Vec2Model.from_pretrained(hf_id, torch_dtype=torch.float16).to(dev).eval()
        bs = 32
    out = np.zeros((len(items), len(layers), 2 * model.config.hidden_size if hasattr(model.config, "hidden_size")
                    else 2 * model.config.d_model), np.float16)
    order = np.argsort([len(a) for a in items])  # length-sorted batches
    for s in range(0, len(items), bs):
        idx = order[s:s + bs]
        batch = [items[i][: 16000 * 30] for i in idx]
        if kind == "whisper":
            feats = fe(batch, sampling_rate=16000, return_tensors="pt").input_features.to(dev, torch.float16)
            hs = model(feats, output_hidden_states=True).hidden_states
            lens = [max(1, min(1500, int(len(a) / 16000 * 50))) for a in batch]
        else:
            enc_in = fe(batch, sampling_rate=16000, return_tensors="pt", padding=True, return_attention_mask=True)
            iv = enc_in.input_values.to(dev, torch.float16); am = enc_in.attention_mask.to(dev)
            hs = model(iv, attention_mask=am, output_hidden_states=True).hidden_states
            lens = model._get_feat_extract_output_lengths(am.sum(1)).tolist()
        for j, i in enumerate(idx):
            n = int(lens[j])
            v = [torch.cat([hs[L][j, :n].float().mean(0), hs[L][j, :n].float().std(0)]) for L in layers]
            out[i] = torch.stack(v).cpu().numpy().astype(np.float16)
        if (s // bs) % 40 == 0:
            log(f"  {name}: {s + len(idx)}/{len(items)}")
    del model; torch.cuda.empty_cache()
    return out


def main():
    from huggingface_hub import HfApi
    api = HfApi()
    clips = json.load(open("/inputs/clips.json"))
    audio = fetch_audio([c["path"] for c in clips])
    clips = [c for c in clips if c["path"] in audio]
    items, meta = [], []
    for ci, c in enumerate(clips):
        a = audio[c["path"]]
        items.append(a); meta.append((c["path"], c["spk"], c["region"], 0))
        for k in range(1, N_AUG + 1):
            items.append(augment(a, np.random.default_rng(ci * 10 + k))); meta.append((c["path"], c["spk"], c["region"], k))
    log(f"{len(items)} inputs ({len(clips)} clips x {N_AUG + 1})")
    dev = "cuda"
    for enc in ENCODERS:
        t = time.time()
        X = embed(enc, items, dev)
        buf = io.BytesIO()
        np.savez(buf, X=X, layers=np.array(enc[3]), path=np.array([m[0] for m in meta]),
                 spk=np.array([m[1] for m in meta]), region=np.array([m[2] for m in meta]),
                 aug=np.array([m[3] for m in meta]))
        api.upload_file(path_or_fileobj=buf.getvalue(), path_in_repo=f"emb_{enc[0]}.npz", repo_id=REPO,
                        repo_type="dataset")
        log(f"done {enc[0]} in {time.time() - t:.0f}s -> uploaded emb_{enc[0]}.npz")
    log("ALL DONE")


if __name__ == "__main__":
    main()
