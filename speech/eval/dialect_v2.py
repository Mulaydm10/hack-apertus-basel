"""EXP-S008 analysis: pick the best encoder/layer for dialect ID from the HF-job embeddings, with channel augmentation.

Input : private HF dataset Mulaydm10/swiss-dialect-id-emb, files emb_<encoder>.npz
        (X: (N, L, 2d) float16, layers, path, spk, region, aug: 0 = clean, 1..3 = channel-augmented copies).
Method: 5-fold CV grouped by speaker. Train on clean + augmented copies of the training speakers, test on CLEAN
        clips of the held-out speakers (and separately on their augmented copies = robustness to mic/room).
        Metrics: clip acc, macro-F1, per-region F1, speaker-level acc (mean softmax over a speaker's clips).
        Selection uses these validation numbers only. The official recordings are NOT touched here.
Usage : ../.venv/bin/python eval/dialect_v2.py [--encoders flix,whisper_turbo,xlsr300m,xlsr_phoneme]
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sys
import time
from pathlib import Path

import numpy as np

SPEECH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SPEECH / "eval"))
from dialect_train import REGIONS, report  # noqa: E402

REPO = "Mulaydm10/swiss-dialect-id-emb"
CACHE = SPEECH / "data_ext/hf_emb"


def fetch(enc: str) -> Path | None:
    from huggingface_hub import hf_hub_download
    try:
        return Path(hf_hub_download(REPO, f"emb_{enc}.npz", repo_type="dataset", local_dir=CACHE))
    except Exception as e:  # noqa: BLE001
        print(f"  {enc}: not available yet ({type(e).__name__})")
        return None


def train_head(X, y, n_cls, l2=1e-3, epochs=300, seed=0):
    import torch
    torch.manual_seed(seed)
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Xt = torch.tensor((X - mu) / sd, dtype=torch.float32)
    yt = torch.tensor(y)
    w = torch.tensor(len(y) / (n_cls * np.bincount(y, minlength=n_cls).clip(1)), dtype=torch.float32)
    lin = torch.nn.Linear(X.shape[1], n_cls)
    opt = torch.optim.Adam(lin.parameters(), lr=1e-2, weight_decay=l2)
    for _ in range(epochs):
        opt.zero_grad()
        torch.nn.functional.cross_entropy(lin(Xt), yt, weight=w).backward()
        opt.step()
    return lin.weight.detach().numpy().T, lin.bias.detach().numpy(), mu, sd


def proba(head, X):
    W, b, mu, sd = head
    z = ((X - mu) / sd) @ W + b
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


def speaker_folds(spk, region, k=5, seed=0):
    by = collections.defaultdict(set)
    for s, r in zip(spk, region):
        by[r].add(s)
    fold, rnd = {}, random.Random(seed)
    for r, ss in sorted(by.items()):
        ss = sorted(ss); rnd.shuffle(ss)
        for i, s in enumerate(ss):
            fold[s] = i % k
    return np.array([fold[s] for s in spk])


def evaluate(X, y, spk, aug, folds, l2):
    P_clean = np.zeros((len(y), len(REGIONS)))
    for f in range(5):
        tr, te = folds != f, folds == f
        head = train_head(X[tr], y[tr], len(REGIONS), l2=l2)
        P_clean[te] = proba(head, X[te])
    clean = aug == 0
    acc, mf1, f1s, cm = report(y[clean], P_clean[clean].argmax(1), REGIONS)
    acc_aug, mf1_aug, _, _ = report(y[~clean], P_clean[~clean].argmax(1), REGIONS)
    # speaker level (clean clips): mean probability over a speaker's clips
    sp = collections.defaultdict(list)
    for i in np.where(clean)[0]:
        sp[spk[i]].append(i)
    sp_ok = [int(P_clean[ix].mean(0).argmax() == y[ix[0]]) for ix in sp.values()]
    return {"acc": acc, "macro_f1": mf1, "f1": dict(zip(REGIONS, f1s)), "acc_aug": acc_aug, "macro_f1_aug": mf1_aug,
            "speaker_acc": float(np.mean(sp_ok)), "n_speakers": len(sp_ok), "confusion": cm.tolist()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoders", default="flix,whisper_turbo,xlsr300m,xlsr_phoneme")
    ap.add_argument("--l2", default="1e-3,1e-2")
    a = ap.parse_args()
    excl = set(json.load(open(SPEECH / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])
    results, t0 = {}, time.time()
    for enc in a.encoders.split(","):
        p = fetch(enc)
        if not p:
            continue
        z = np.load(p, allow_pickle=False)
        keep = np.array([s not in excl for s in z["spk"]])  # listening-test speakers never used
        X, layers = z["X"][keep].astype(np.float32), z["layers"].tolist()
        spk, region, aug = z["spk"][keep], z["region"][keep], z["aug"][keep]
        y = np.array([REGIONS.index(r) for r in region])
        folds = speaker_folds(spk, region)
        for li, L in enumerate(layers):
            for l2 in [float(x) for x in a.l2.split(",")]:
                r = evaluate(X[:, li], y, spk, aug, folds, l2)
                results[f"{enc}/L{L}/l2={l2:g}"] = r
                print(f"{enc:13s} L{L:2d} l2={l2:<5g} clean acc {r['acc']:.3f} mF1 {r['macro_f1']:.3f} | "
                      f"spk-acc {r['speaker_acc']:.3f} | aug acc {r['acc_aug']:.3f} | "
                      + " ".join(f"{k[:4]}={v:.2f}" for k, v in r["f1"].items()), flush=True)
    if not results:
        print("no embeddings available yet"); return
    best = max(results, key=lambda k: (results[k]["speaker_acc"] + results[k]["macro_f1"]))
    r = results[best]
    print(f"\nBEST (validation only): {best}  speaker-acc {r['speaker_acc']:.3f}  clip mF1 {r['macro_f1']:.3f}  "
          f"clip acc {r['acc']:.3f}  aug acc {r['acc_aug']:.3f}  ({time.time() - t0:.0f}s)")
    print("confusion (rows=true, cols=pred):\n" + " " * 13 + " ".join(f"{x[:5]:>6s}" for x in REGIONS))
    for name, row in zip(REGIONS, r["confusion"]):
        print(f"{name:12s} " + " ".join(f"{v:6d}" for v in row))
    out = SPEECH / "eval/results" / f"dialect_v2_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({"best": best, "results": results}, ensure_ascii=False, indent=1))
    print(f"-> {out.relative_to(SPEECH)}")


if __name__ == "__main__":
    main()
