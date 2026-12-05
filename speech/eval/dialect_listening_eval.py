"""Eval run of the existing dialect head: 10-clip listening test + speaker-held-out validation."""
import collections, json, random, sys, time
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SPEECH / "src")); sys.path.insert(0, str(SPEECH / "eval"))
import dialect_train as T

LAY = [8, 16, 24, 32]; LI = 2
man = json.load(open(SPEECH / "eval/listening/manifest.json"))
excl = set(map(str, man["exclude_asgdts_speakers"]))
clips = [c for c in T.select_clips(12) if str(c["client_id"]) not in excl]
X = T.get_embeddings(clips, LAY)[:, LI]
R = T.REGIONS; ri = {r: i for i, r in enumerate(R)}
y = np.array([ri[c["region"]] for c in clips]); spk = np.array([str(c["client_id"]) for c in clips])

def softmax_probs(head, Xs):
    W_, b, mu, sd = head
    z = ((Xs - mu) / sd) @ W_ + b
    z = z - z.max(1, keepdims=True); e = np.exp(z)
    return e / e.sum(1, keepdims=True)

# Task 1
head = T.train_head(X, y, len(R))
audios = [T.load_audio(SPEECH / "eval/listening" / c["file"]) for c in man["clips"]]
XL = T.embed_layers(audios, [24])[:, 0]
P = softmax_probs(head, XL)
preds = {}; rows = []
for c, p in zip(man["clips"], P):
    k = int(p.argmax()); preds[c["clip_id"]] = {"pred": R[k], "conf": float(p[k])}
    rows.append({"clip": c["clip_id"], "true": c["true_region"], "pred": R[k], "conf": float(p[k]), "correct": R[k] == c["true_region"]})
json.dump(preds, open(SPEECH / "eval/listening/predictions.json", "w"), ensure_ascii=False, indent=1)
lacc = sum(r["correct"] for r in rows) / len(rows)

# Task 2
rnd = random.Random(7); val_spk = set()
for r in R:
    s = sorted({c for c, g in zip(spk, y) if g == ri[r]}); rnd.shuffle(s)
    n = 1 if r == "Wallis" else max(1, round(0.2 * len(s)))
    val_spk |= set(s[:n])
vm = np.array([s in val_spk for s in spk])
h2 = T.train_head(X[~vm], y[~vm], len(R))
Pv = softmax_probs(h2, X[vm]); yv = y[vm]; pv = Pv.argmax(1)
acc, mf1, f1s, cm = T.report(yv, pv, R)
sv = spk[vm]; ys, ps = [], []
for s in sorted(set(sv)):
    m = sv == s; ys.append(yv[m][0]); ps.append(int(Pv[m].mean(0).argmax()))
sacc = float(np.mean(np.array(ys) == np.array(ps)))
cnt = {r: {"speakers": len({s for s, g in zip(sv, yv) if g == ri[r]}), "clips": int((yv == ri[r]).sum())} for r in R}
trn = {r: len({s for s, g in zip(spk[~vm], y[~vm]) if g == ri[r]}) for r in R}
out = {"listening": {"rows": rows, "acc": lacc, "train_clips": int((~np.ones(len(y), bool)).sum() + len(y)), "layer": 24},
       "val": {"clip_acc": float(acc), "macro_f1": mf1, "per_region_f1": dict(zip(R, map(float, f1s))), "confusion_rows_true_cols_pred": cm.tolist(),
               "labels": R, "val_counts": cnt, "train_speakers": trn, "speaker_acc": sacc, "n_val_speakers": len(ys),
               "val_speakers": sorted(val_spk), "speaker_level": [{"spk": s, "true": R[a], "pred": R[b]} for s, a, b in zip(sorted(set(sv)), ys, ps)]}}
fn = SPEECH / f"eval/results/dialect_val_{time.strftime('%Y%m%d_%H%M%S')}.json"
json.dump(out, open(fn, "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False, indent=1)); print(fn)
