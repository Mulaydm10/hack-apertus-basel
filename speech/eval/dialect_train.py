"""EXP-S006: train + evaluate the dialect classifier (src/dialect_id.py) on the All Swiss German Dialects Test Set.

Data: data_ext/asgdts/Clickworker_Test_Set (MIT, 5,750 clips, 178 speakers, accent = canton of origin).
Honest evaluation: 5-fold cross-validation GROUPED BY SPEAKER (test speakers never seen in training),
then a final head trained on all speakers is applied to the 10 official recordings (new speakers, new mics).
The official recordings are never used for training or for choosing settings.

Usage (from speech/): ../.venv/bin/python eval/dialect_train.py [--cap 12] [--layers 8,16,24,32]
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

SPEECH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SPEECH / "src"))
sys.path.insert(0, str(SPEECH / "eval"))
import dialect_id as D  # noqa: E402
import stt_whisper_hf as W  # noqa: E402
from cases import CASES  # noqa: E402

ASG = SPEECH / "data_ext/asgdts/Clickworker_Test_Set"
CACHE = SPEECH / "data_ext/asgdts_emb.npz"
REGIONS = ["Basel", "Bern", "Innerschweiz", "Ostschweiz", "Wallis", "Zürich"]
OFFICIAL_REGION = {"Basel": "Basel", "Bern": "Bern", "Wallis": "Wallis", "Innerschweiz": "Innerschweiz"}


def load_audio(path: Path) -> np.ndarray:
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, dtype=np.float32)


def embed_layers(audios: list[np.ndarray], layers: list[int]) -> np.ndarray:
    """Batch of 16 kHz clips -> (n, len(layers), 2*d) mean+std pooled over real frames."""
    s = W._load()
    torch = s["torch"]
    feats = s["proc"]([a[: 16000 * 30] for a in audios], sampling_rate=16000,
                      return_tensors="pt").input_features.to(s["dev"], s["dtype"])
    with torch.inference_mode():
        hs = s["model"].model.encoder(feats, output_hidden_states=True).hidden_states
    out = []
    for i, a in enumerate(audios):
        n = max(1, min(1500, int(len(a) / 16000 * 50)))
        per = []
        for L in layers:
            h = hs[L][i, :n].float()
            per.append(torch.cat([h.mean(0), h.std(0)]).cpu().numpy())
        out.append(np.stack(per))
    return np.stack(out)


def select_clips(cap: int, seed: int = 0) -> list[dict]:
    rows = list(csv.DictReader(open(ASG / "all.tsv", encoding="utf-8"), delimiter="\t"))
    by_spk = collections.defaultdict(list)
    for r in rows:
        reg = D.CANTON_TO_REGION.get(r["accent"])
        if reg in REGIONS:
            by_spk[r["client_id"]].append({**r, "region": reg})
    rnd = random.Random(seed)
    out = []
    for spk, rs in sorted(by_spk.items()):
        rnd.shuffle(rs)
        k = cap * 4 if rs[0]["region"] == "Wallis" else cap  # Wallis has only 3 speakers: keep more of each
        out += rs[:k]
    return out


def get_embeddings(clips: list[dict], layers: list[int], bs: int = 8) -> np.ndarray:
    key = f"L{'-'.join(map(str, layers))}"
    cache = dict(np.load(CACHE, allow_pickle=False)) if CACHE.exists() else {}
    have = dict(zip(cache.get(f"{key}_paths", np.array([])).tolist(), cache.get(f"{key}_X", np.zeros((0,)))))
    todo = [c for c in clips if c["path"] not in have]
    t0 = time.time()
    for i in range(0, len(todo), bs):
        batch = todo[i:i + bs]
        E = embed_layers([load_audio(ASG / "clips" / c["path"]) for c in batch], layers)
        for c, e in zip(batch, E):
            have[c["path"]] = e
        if (i // bs) % 25 == 0:
            print(f"  embedded {i + len(batch)}/{len(todo)} ({time.time() - t0:.0f}s)", flush=True)
    paths = list(have)
    np.savez(CACHE, **{f"{key}_paths": np.array(paths), f"{key}_X": np.stack([have[p] for p in paths])})
    return np.stack([have[c["path"]] for c in clips])


def train_head(X: np.ndarray, y: np.ndarray, n_cls: int, l2: float = 1e-3, epochs: int = 300):
    import torch
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Xt = torch.tensor((X - mu) / sd, dtype=torch.float32)
    yt = torch.tensor(y)
    w = torch.tensor(len(y) / (n_cls * np.bincount(y, minlength=n_cls).clip(1)), dtype=torch.float32)
    lin = torch.nn.Linear(X.shape[1], n_cls)
    opt = torch.optim.Adam(lin.parameters(), lr=1e-2, weight_decay=l2)
    for _ in range(epochs):
        opt.zero_grad()
        loss = torch.nn.functional.cross_entropy(lin(Xt), yt, weight=w)
        loss.backward()
        opt.step()
    return lin.weight.detach().numpy().T, lin.bias.detach().numpy(), mu, sd


def predict(head, X):
    W_, b, mu, sd = head
    return (((X - mu) / sd) @ W_ + b).argmax(1)


def speaker_folds(clips, k=5, seed=0):
    by_reg = collections.defaultdict(set)
    for c in clips:
        by_reg[c["region"]].add(c["client_id"])
    fold_of, rnd = {}, random.Random(seed)
    for reg, spks in by_reg.items():
        spks = sorted(spks); rnd.shuffle(spks)
        for i, s in enumerate(spks):
            fold_of[s] = i % k
    return np.array([fold_of[c["client_id"]] for c in clips])


def report(y, p, labels):
    n = len(labels)
    cm = np.zeros((n, n), int)
    for a, b in zip(y, p):
        cm[a, b] += 1
    f1s = []
    for i in range(n):
        tp = cm[i, i]; prec = tp / max(1, cm[:, i].sum()); rec = tp / max(1, cm[i].sum())
        f1s.append(0 if tp == 0 else 2 * prec * rec / (prec + rec))
    acc = np.trace(cm) / cm.sum()
    return acc, float(np.mean(f1s)), f1s, cm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cap", type=int, default=12, help="clips per speaker (Wallis: 4x)")
    ap.add_argument("--layers", default="8,16,24,32")
    a = ap.parse_args()
    layers = [int(x) for x in a.layers.split(",")]
    clips = select_clips(a.cap)
    cnt = collections.Counter(c["region"] for c in clips)
    spk = {r: len({c['client_id'] for c in clips if c['region'] == r}) for r in REGIONS}
    print("clips per region:", dict(cnt), "| speakers:", spk)
    W._load()
    X = get_embeddings(clips, layers)  # (n, L, 2d)
    y = np.array([REGIONS.index(c["region"]) for c in clips])
    folds = speaker_folds(clips)
    results = {}
    for li, L in enumerate(layers):
        ps = np.zeros_like(y)
        for f in range(5):
            tr, te = folds != f, folds == f
            ps[te] = predict(train_head(X[tr, li], y[tr], len(REGIONS)), X[te, li])
        acc, mf1, f1s, cm = report(y, ps, REGIONS)
        results[L] = (acc, mf1, f1s, cm)
        print(f"layer {L:2d}: speaker-held-out acc {acc:.3f} | macro-F1 {mf1:.3f} | "
              + " ".join(f"{r[:5]}={x:.2f}" for r, x in zip(REGIONS, f1s)))
    best = max(results, key=lambda L: results[L][1])
    acc, mf1, f1s, cm = results[best]
    print(f"\nbest layer {best} (chosen by speaker-held-out macro-F1, not on official files)")
    print("confusion (rows=true, cols=pred):\n" + " " * 13 + " ".join(f"{r[:5]:>6s}" for r in REGIONS))
    for r, row in zip(REGIONS, cm):
        print(f"{r:12s} " + " ".join(f"{x:6d}" for x in row))
    head = train_head(X[:, layers.index(best)], y, len(REGIONS))
    D.CLASSIFIER.parent.mkdir(exist_ok=True)
    np.savez(D.CLASSIFIER, W=head[0], b=head[1], mu=head[2], sd=head[3], labels=np.array(REGIONS),
             layer=np.array(best))
    print(f"saved head -> {D.CLASSIFIER.relative_to(SPEECH)}")
    print("\nofficial recordings (unseen speakers; never used above):")
    off = []
    for case, (stem, dial, lang, *_r) in CASES.items():
        if dial not in OFFICIAL_REGION:
            continue
        e = embed_layers([load_audio(SPEECH.parent / "data" / f"{stem}.wav")], [best])[0, 0]
        logits = ((e - head[2]) / head[3]) @ head[0] + head[1]
        p = np.exp(logits - logits.max()); p /= p.sum()
        pred = REGIONS[int(p.argmax())]
        off.append({"case": case, "true": dial, "pred": pred, "conf": round(float(p.max()), 2),
                    "ok": pred == OFFICIAL_REGION[dial]})
        print(f"  #{case:2d} true {dial:12s} pred {pred:12s} conf {p.max():.2f} {'OK' if pred == dial else 'MISS'}")
    print(f"official: {sum(o['ok'] for o in off)}/{len(off)} correct")
    out = SPEECH / "eval/results" / f"dialect_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({"layers": {str(L): {"acc": r[0], "macro_f1": r[1], "f1": dict(zip(REGIONS, r[2]))}
                                          for L, r in results.items()},
                               "best_layer": best, "confusion": cm.tolist(), "labels": REGIONS,
                               "clips": dict(cnt), "speakers": spk, "official": off}, ensure_ascii=False, indent=1))
    print(f"-> {out.relative_to(SPEECH)}")


if __name__ == "__main__":
    main()
