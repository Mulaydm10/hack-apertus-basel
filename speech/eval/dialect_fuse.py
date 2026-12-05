"""EXP-S013: last free upgrade for dialect ID. Fuse best layers of several encoders (HF-job embeddings, EXP-S008)
and compare linear vs small MLP head. Same protocol as dialect_v2 (speaker-grouped 5-fold, train clean+aug, test clean).
Usage: ../.venv/bin/python eval/dialect_fuse.py"""
import collections, json, sys
from pathlib import Path
import numpy as np, torch
SPEECH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SPEECH / "eval"))
from dialect_train import REGIONS, report
from dialect_v2 import speaker_folds, train_head, proba

E = SPEECH / "data_ext/hf_emb"
excl = set(json.load(open(SPEECH / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])

def feats(spec):
    blocks, meta = [], None
    for enc, L in spec:
        z = np.load(E / f"emb_{enc}.npz")
        key = (z["path"].tolist(), z["aug"].tolist())
        if meta is None: meta = (key, z["spk"], z["region"], z["aug"])
        assert key == meta[0], f"row order differs for {enc}"
        blocks.append(z["X"][:, z["layers"].tolist().index(L)].astype(np.float32))
    return np.concatenate(blocks, 1), meta[1], meta[2], meta[3]

def train_mlp(X, y, n, seed=0, hid=256, epochs=200, wd=1e-2, drop=0.5):
    torch.manual_seed(seed)
    mu, sd = X.mean(0), X.std(0) + 1e-6
    Xt, yt = torch.tensor((X - mu) / sd), torch.tensor(y)
    w = torch.tensor(len(y) / (n * np.bincount(y, minlength=n).clip(1)), dtype=torch.float32)
    net = torch.nn.Sequential(torch.nn.Dropout(0.2), torch.nn.Linear(X.shape[1], hid), torch.nn.GELU(),
                              torch.nn.Dropout(drop), torch.nn.Linear(hid, n))
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=wd)
    for _ in range(epochs):
        for idx in torch.randperm(len(yt)).split(256):
            opt.zero_grad(); torch.nn.functional.cross_entropy(net(Xt[idx]), yt[idx], weight=w).backward(); opt.step()
    net.eval()
    return lambda Z: torch.softmax(net(torch.tensor((Z - mu) / sd)), 1).detach().numpy()

def run(name, spec, head):
    X, spk, reg, aug = feats(spec)
    k = np.array([s not in excl for s in spk]); X, spk, reg, aug = X[k], spk[k], reg[k], aug[k]
    y = np.array([REGIONS.index(r) for r in reg]); folds = speaker_folds(spk, reg)
    P = np.zeros((len(y), len(REGIONS)))
    for f in range(5):
        tr, te = folds != f, folds == f
        if head == "linear":
            h = train_head(X[tr], y[tr], len(REGIONS), l2=1e-2); P[te] = proba(h, X[te])
        else:
            P[te] = train_mlp(X[tr], y[tr], len(REGIONS))(X[te])
    c = aug == 0
    acc, mf1, f1s, _ = report(y[c], P[c].argmax(1), REGIONS)
    sp = collections.defaultdict(list)
    for i in np.where(c)[0]: sp[spk[i]].append(i)
    sacc = np.mean([P[ix].mean(0).argmax() == y[ix[0]] for ix in sp.values()])
    print(f"{name:34s} {head:6s} spk-acc {sacc:.3f} clip acc {acc:.3f} mF1 {mf1:.3f} | "
          + " ".join(f"{r[:4]}={v:.2f}" for r, v in zip(REGIONS, f1s)), flush=True)
    return sacc

CFG = {
    "flix L24 (v2 best, reference)": [("flix", 24)],
    "flix L20+24+28": [("flix", 20), ("flix", 24), ("flix", 28)],
    "flix24+turbo20": [("flix", 24), ("whisper_turbo", 20)],
    "flix24+turbo20+phon24": [("flix", 24), ("whisper_turbo", 20), ("xlsr_phoneme", 24)],
}
for n, s in CFG.items():
    for head in ("linear", "mlp"):
        run(n, s, head)
