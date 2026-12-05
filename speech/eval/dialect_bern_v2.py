"""EXP-S016: Bern detector v2. Binary Bern vs not-Bern on Flix encoder layer 24 (mean+std).
Train: S008 clips (clean + 3 channel-augmented copies) + all unused ASGDTS clips (clean, EXP-S015 cache).
Test : speaker-grouped 5-fold; scored on CLEAN clips of held-out speakers. Reports per clip, and per simulated CALL
       (mean p(Bern) over k random clips of one speaker, k = 1, 2, 3), precision / recall at several thresholds.
Threshold choice: highest recall at call level (k=2) with precision >= 0.90. Saves models/dialect_bern.npz only with
--save, then checks the official + listening files once.
Usage: ../.venv/bin/python eval/dialect_bern_v2.py [--save]"""
import collections, csv, json, sys
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
from dialect_v2 import train_head, proba, speaker_folds
from dialect_id import CANTON_TO_REGION

z = np.load(SPEECH / "data_ext/hf_emb/emb_flix.npz")
excl = set(json.load(open(SPEECH / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])
k = np.array([s not in excl for s in z["spk"]])
Xo = z["X"][k][:, z["layers"].tolist().index(24)].astype(np.float32)
spk_o, reg_o, aug_o = z["spk"][k], z["region"][k], z["aug"][k]
c = np.load(SPEECH / "data_ext/asgdts_more_L24.npz")
meta = {r["path"]: r for r in csv.DictReader(open(SPEECH / "data_ext/asgdts/Clickworker_Test_Set/all.tsv"), delimiter="\t")}
pn = c["path"].tolist()
Xn = c["X"].astype(np.float32)
spk_n = np.array([meta[p]["client_id"] for p in pn]); reg_n = np.array([CANTON_TO_REGION[meta[p]["accent"]] for p in pn])
folds_o = speaker_folds(spk_o, reg_o); fold_of = dict(zip(spk_o, folds_o))
folds_n = np.array([fold_of.get(s, -1) for s in spk_n])
TARGET = next((a.split("=")[1] for a in sys.argv if a.startswith("--target=")), "bern")
TARGETS = {"bern": {"BE", "FR", "SO"}, "luzern": {"LU"}, "innerschweiz": {"LU", "UR", "SZ", "OW", "NW", "ZG"}}
cant_o = np.array([meta[p]["accent"] for p in z["path"][k]]); cant_n = np.array([meta[p]["accent"] for p in pn])
yo, yn = np.isin(cant_o, list(TARGETS[TARGET])).astype(int), np.isin(cant_n, list(TARGETS[TARGET])).astype(int)
print(f"target={TARGET}: positive speakers {len(set(spk_o[yo == 1]) | set(spk_n[yn == 1]))}")
rng = np.random.default_rng(0)

def cv(use_new, l2):
    # test = clean clips of held-out speakers, old AND new (more test clips per speaker = realistic calls)
    tX = np.concatenate([Xo[aug_o == 0], Xn[folds_n >= 0]]); ty = np.concatenate([yo[aug_o == 0], yn[folds_n >= 0]])
    ts = np.concatenate([spk_o[aug_o == 0], spk_n[folds_n >= 0]]); tf = np.concatenate([folds_o[aug_o == 0], folds_n[folds_n >= 0]])
    P = np.zeros(len(ty))
    for f in range(5):
        Xtr, ytr = Xo[folds_o != f], yo[folds_o != f]
        if use_new:
            m = (folds_n != f) & (folds_n >= 0)
            Xtr, ytr = np.concatenate([Xtr, Xn[m]]), np.concatenate([ytr, yn[m]])
        P[tf == f] = proba(train_head(Xtr, ytr, 2, l2=l2), tX[tf == f])[:, 1]
    return P, ty, ts

def calls(P, y, s, kk, n_per_spk=20):
    by = collections.defaultdict(list)
    for i, sp in enumerate(s): by[sp].append(i)
    out = []
    for sp, ix in by.items():
        for _ in range(n_per_spk):
            pick = rng.choice(ix, size=min(kk, len(ix)), replace=False)
            out.append((P[pick].mean(), y[ix[0]], sp))
    return out

def pr(items, thr):
    tp = sum(p >= thr and t for p, t, _ in items); fp = sum(p >= thr and not t for p, t, _ in items)
    pos = sum(t for _, t, _ in items)
    return tp / max(tp + fp, 1), tp / max(pos, 1)

best = None
for use_new in (False, True):
    for l2 in (1e-2, 1e-1):
        P, y, s = cv(use_new, l2)
        tag = f"{'S008+all clips' if use_new else 'S008 clips   '} l2={l2:<4g}"
        for kk in (1, 2, 3):
            items = calls(P, y, s, kk)
            cells = []
            for thr in (0.5, 0.6, 0.7, 0.8):
                p, r = pr(items, thr); cells.append(f"t{thr}: P{p:.2f} R{r:.2f}")
                if kk == 2 and p >= 0.90 and (best is None or r > best[0]): best = (r, p, use_new, l2, thr)
            print(f"{tag} call={kk} turn(s) | " + " | ".join(cells), flush=True)
print("CHOSEN (validation, 2-turn call, precision>=0.90):", best)

if "--save" in sys.argv and best:
    _, _, use_new, l2, thr = best
    X, y = Xo, yo
    if use_new: X, y = np.concatenate([Xo, Xn]), np.concatenate([yo, yn])
    W, b, mu, sd = train_head(X, y, 2, l2=l2)
    out = SPEECH / f"models/dialect_{TARGET}.npz"
    np.savez(out, W=W, b=b, mu=mu, sd=sd, labels=np.array(["andere", TARGET]), layer=24, threshold=thr)
    print("saved", out.relative_to(SPEECH), "threshold", thr)
