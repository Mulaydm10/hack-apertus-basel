"""EXP-S015: does using ALL ASGDTS clips help? Embed the 2,938 unused clips with Flix encoder layer 24 locally (clean
only), add them to training, keep the TEST set identical to EXP-S008 (clean clips of the held-out speakers from
the original selection) so numbers are comparable. Usage: ../.venv/bin/python eval/dialect_more.py"""
import collections, csv, json, sys, time
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
from dialect_train import REGIONS, report
from dialect_v2 import train_head, proba, speaker_folds
from dialect_id import CANTON_TO_REGION
import stt_whisper_hf as W
D = SPEECH / "data_ext/asgdts/Clickworker_Test_Set"
CACHE = SPEECH / "data_ext/asgdts_more_L24.npz"
z = np.load(SPEECH / "data_ext/hf_emb/emb_flix.npz")
used = set(z["path"].tolist())
excl = set(json.load(open(SPEECH / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])
new = [r for r in csv.DictReader(open(D / "all.tsv"), delimiter="\t")
       if CANTON_TO_REGION.get(r["accent"]) in REGIONS and r["path"] not in used and r["client_id"] not in excl]
if CACHE.exists():
    c = np.load(CACHE); Xn, pn = c["X"], c["path"].tolist()
else:
    s = W._load(); torch = s["torch"]; Xn, pn, t0 = [], [], time.time()
    for i, r in enumerate(new):
        a = W._decode_16k((D / "clips" / r["path"]).read_bytes())
        if a is None or len(a) < 8000: continue
        a = a[:16000 * 30]
        f = s["proc"](a, sampling_rate=16000, return_tensors="pt").input_features.to(s["dev"], s["dtype"])
        with torch.inference_mode():
            h = s["model"].model.encoder(f, output_hidden_states=True).hidden_states[24][0]
        h = h[:max(1, min(1500, int(len(a) / 16000 * 50)))].float()
        Xn.append(torch.cat([h.mean(0), h.std(0)]).cpu().numpy().astype(np.float16)); pn.append(r["path"])
        if i % 250 == 0: print(f"  embedded {i}/{len(new)} ({time.time() - t0:.0f}s)", flush=True)
    Xn = np.stack(Xn); np.savez(CACHE, X=Xn, path=np.array(pn))
meta = {r["path"]: r for r in new}
spk_n = np.array([meta[p]["client_id"] for p in pn]); reg_n = np.array([CANTON_TO_REGION[meta[p]["accent"]] for p in pn])

k = np.array([s not in excl for s in z["spk"]])
Xo = z["X"][k][:, z["layers"].tolist().index(24)].astype(np.float32)
spk_o, reg_o, aug_o = z["spk"][k], z["region"][k], z["aug"][k]
folds_o = speaker_folds(spk_o, reg_o)
fold_of = dict(zip(spk_o, folds_o))
folds_n = np.array([fold_of.get(s, -1) for s in spk_n])  # same speaker -> same fold (no leakage)
y_o = np.array([REGIONS.index(r) for r in reg_o]); y_n = np.array([REGIONS.index(r) for r in reg_n])
Xn = Xn.astype(np.float32)

def evaluate(use_new, l2):
    P = np.zeros((len(y_o), len(REGIONS)))
    for f in range(5):
        tr = folds_o != f
        Xtr, ytr = Xo[tr], y_o[tr]
        if use_new:
            m = (folds_n != f) & (folds_n != -1)
            Xtr, ytr = np.concatenate([Xtr, Xn[m]]), np.concatenate([ytr, y_n[m]])
        P[folds_o == f] = proba(train_head(Xtr, ytr, len(REGIONS), l2=l2), Xo[folds_o == f])
    c = aug_o == 0
    acc, mf1, f1s, _ = report(y_o[c], P[c].argmax(1), REGIONS)
    sp = collections.defaultdict(list)
    for i in np.where(c)[0]: sp[spk_o[i]].append(i)
    sacc = np.mean([P[ix].mean(0).argmax() == y_o[ix[0]] for ix in sp.values()])
    print(f"{'with all clips' if use_new else 'S008 data   '} l2={l2:<5g} spk-acc {sacc:.3f} clip acc {acc:.3f} mF1 {mf1:.3f} | "
          + " ".join(f"{r[:4]}={v:.2f}" for r, v in zip(REGIONS, f1s)), flush=True)

print(f"new clips used: {len(pn)} (speakers not in S008 set: {(folds_n == -1).sum()} clips skipped)")
for l2 in (1e-2, 1e-1):
    evaluate(False, l2); evaluate(True, l2)
