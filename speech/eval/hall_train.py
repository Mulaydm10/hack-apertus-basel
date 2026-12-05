"""EXP-S028 step 2: does hall augmentation make the Bern detector robust? Same speakers, labels and 5 speaker-grouped
folds as EXP-S018 (variant a: pure-BE positives; SO/FR/mixed speakers out). Heads trained on train-fold speakers only.
Tests on held-out speakers, two conditions: CLEAN clips, and HALL-TEST copies (independent augmentation seed + other
babble, never used for training). Per clip: recall of BE clips, false alarms on others. Per call: 6 German turns, live
rule (2 of last 3 >= thr): BE speakers switched by turn 3/4/6, % of other-speaker calls that switch.
--save NAME L2 THR writes the hall head to models/dialect_bern_hall.npz. models/dialect_bern.npz (v3, clean) is kept:
runtime score = max(v3, hall) at thr 0.7 (EXP-S028)."""
import collections, csv, shutil, sys
from pathlib import Path
import numpy as np
SP = Path(__file__).resolve().parents[1]
src = open(SP / "eval/bern_only.py").read().split("THR = 0.7")[0]
g = {"__file__": str(SP / "eval/bern_only.py"), "__name__": "x"}
argv = sys.argv; sys.argv = [argv[0]]
exec(src, g)
sys.argv = argv
Xo, spk_o, aug_o, folds_o, Xn, spk_n, folds_n = (g[k] for k in ("Xo", "spk_o", "aug_o", "folds_o", "Xn", "spk_n", "folds_n"))
is_be, grey, train_head, proba = g["is_be"], g["grey"], g["g"]["train_head"], g["g"]["proba"]
meta = {r["path"]: r["client_id"] for r in csv.DictReader(open(SP / "data_ext/asgdts/Clickworker_Test_Set/all.tsv"), delimiter="\t")}
h = np.load(SP / "data_ext/hall_L24.npz")
Xh, kind = h["X"].astype(np.float32), h["kind"]
spk_h = np.array([meta[p] for p in h["path"]])
fold_of = {**dict(zip(spk_o, folds_o)), **{s: f for s, f in zip(spk_n, folds_n) if f >= 0}}
folds_h = np.array([fold_of.get(s, -1) for s in spk_h])
y = lambda S: np.array([is_be(s) for s in S], int)
ok = lambda S: np.array([not grey(s) for s in S])
yo, yn, yh = y(spk_o), y(spk_n), y(spk_h)
ko, kn, kh = ok(spk_o), ok(spk_n), ok(spk_h)
print(f"hall copies: train {np.sum(kind == 'train')}, test {np.sum(kind == 'test')}; BE speakers {len({s for s in spk_h if is_be(s)})}")


def heads(use_hall, use_chan, l2):
    P_clean, P_hall = {}, {}
    for f in range(5):
        to = ko & (folds_o != f) & ((aug_o == 0) | use_chan)
        tn = kn & (folds_n != f) & (folds_n >= 0)
        parts = [(Xo[to], yo[to]), (Xn[tn], yn[tn])]
        if use_hall:
            th = kh & (folds_h != f) & (folds_h >= 0) & (kind == "train")
            parts.append((Xh[th], yh[th]))
        hd = train_head(np.concatenate([a for a, _ in parts]), np.concatenate([b for _, b in parts]), 2, l2=l2)
        mo = ko & (folds_o == f) & (aug_o == 0); mn = kn & (folds_n == f)
        mh = kh & (folds_h == f) & (kind == "test")
        for i, p in zip(np.where(mo)[0], proba(hd, Xo[mo])[:, 1]): P_clean[("o", i)] = (spk_o[i], p)
        for i, p in zip(np.where(mn)[0], proba(hd, Xn[mn])[:, 1]): P_clean[("n", i)] = (spk_n[i], p)
        for i, p in zip(np.where(mh)[0], proba(hd, Xh[mh])[:, 1]): P_hall[i] = (spk_h[i], p)
    return P_clean, P_hall


def rule(ps, thr):
    return next((j for j in range(len(ps)) if sum(p >= thr for p in ps[max(0, j - 2):j + 1]) >= 2), None)


def report(name, P, thr, rng):
    by = collections.defaultdict(list)
    for s, p in P.values(): by[s].append(p)
    be = [s for s in by if is_be(s)]; ot = [s for s in by if not is_be(s)]
    clip_be = np.mean([p >= thr for s in be for p in by[s]]); clip_ot = np.mean([p >= thr for s in ot for p in by[s]])
    sims = {s: [rule(list(rng.choice(by[s], 6, replace=len(by[s]) < 6)), thr) for _ in range(60)] for s in by}
    det = lambda t: np.mean([np.mean([r is not None and r < t for r in sims[s]]) >= .5 for s in be])
    fa = np.mean([r is not None for s in ot for r in sims[s]])
    return (f"{name:5s} clips: BE {100 * clip_be:3.0f}% caught, others {100 * clip_ot:4.1f}% flagged | calls: BE by turn 3 "
            f"{100 * det(3):3.0f}%, 4 {100 * det(4):3.0f}%, 6 {100 * det(6):3.0f}% | false switch {100 * fa:4.1f}%"), det(4), fa


if __name__ == "__main__":
    if "--save" not in sys.argv:
        for use_hall, use_chan, l2 in [(False, True, 1e-2), (True, True, 1e-2), (True, True, 1e-1), (True, False, 1e-2), (True, True, 1.0)]:
            Pc, Ph = heads(use_hall, use_chan, l2)
            tag = f"{'hall+' if use_hall else ''}{'chan+' if use_chan else ''}clean l2={l2:g}" + ("   <- current" if not use_hall else "")
            print(f"== {tag}")
            for thr in (0.5, 0.6, 0.7):
                print(f"   thr {thr}: " + report("clean", Pc, thr, np.random.default_rng(1))[0])
                print(f"            " + report("HALL", Ph, thr, np.random.default_rng(1))[0])
    else:
        i = sys.argv.index("--save"); name, l2, thr = sys.argv[i + 1], float(sys.argv[i + 2]), float(sys.argv[i + 3])
        parts = [(Xo[ko], yo[ko]), (Xn[kn], yn[kn]), (Xh[kh & (kind == "train")], yh[kh & (kind == "train")])]
        W, b, mu, sd = train_head(np.concatenate([a for a, _ in parts]), np.concatenate([c for _, c in parts]), 2, l2=l2)
        out = SP / "models/dialect_bern_hall.npz"
        np.savez(out, W=W, b=b, mu=mu, sd=sd, labels=np.array(["andere", "Bern"]), layer=24, threshold=thr, version=name)
        print("saved", out.relative_to(SP), name, "l2", l2, "thr", thr)
