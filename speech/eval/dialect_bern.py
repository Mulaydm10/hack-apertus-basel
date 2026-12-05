"""EXP-S014: final Bern vs not-Bern head (flix encoder layer 24, mean+std, train clean + augmented, all ASGDTS speakers
except the listening-test ones). Saves models/dialect_bern.npz, then scores ONCE on the official 10 and the
10 listening clips (never used for training or selection). Usage: ../.venv/bin/python eval/dialect_bern.py"""
import json, sys
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
from dialect_v2 import train_head
from cases import CASES
THR = 0.7  # chosen on validation (EXP-S008: speaker precision 0.93, recall 0.67)
z = np.load(SPEECH / "data_ext/hf_emb/emb_flix.npz")
excl = set(json.load(open(SPEECH / "eval/listening/manifest.json"))["exclude_asgdts_speakers"])
k = np.array([s not in excl for s in z["spk"]])
X = z["X"][k][:, z["layers"].tolist().index(24)].astype(np.float32)
y = (z["region"][k] == "Bern").astype(int)
W, b, mu, sd = train_head(X, y, 2, l2=1e-2)
out = SPEECH / "models/dialect_bern.npz"
np.savez(out, W=W, b=b, mu=mu, sd=sd, labels=np.array(["andere", "Bern"]), layer=24, threshold=THR)
print(f"saved {out.relative_to(SPEECH)} (n={len(y)}, Bern={y.sum()})")

import dialect_id as D
D.CLASSIFIER = out; D._head.clear()
import stt_whisper_hf as W_
def p_bern(path):
    v = D.embed_audio(W_._decode_16k(Path(path).read_bytes()))
    return D.predict_vec(v)["scores"]["Bern"]
rows = []
for n, c in CASES.items():
    f = next((SPEECH.parent / "data").glob(f"{n:02d}_*.wav"))
    rows.append(("official", f.name, c[1], p_bern(f)))
man = json.load(open(SPEECH / "eval/listening/manifest.json"))
for c in man["clips"]:
    rows.append(("listening", c["clip_id"], c["true_region"], p_bern(SPEECH / "eval/listening" / c["file"])))
ok = 0
for s, f, d, p in rows:
    pred = p >= THR; good = pred == (d == "Bern"); ok += good
    print(f"{s:9s} {f:32s} true={d:13s} p(Bern)={p:.2f} -> {'Bern ' if pred else 'other'} {'OK' if good else 'WRONG'}")
print(f"correct {ok}/{len(rows)}")
json.dump([dict(set=s, file=f, true=d, p_bern=round(p, 3)) for s, f, d, p in rows],
          open(SPEECH / "eval/results/dialect_bern_check.json", "w"), ensure_ascii=False, indent=1)
