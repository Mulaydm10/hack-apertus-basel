"""EXP-S018: Bern-canton-only detector. Positives = speakers whose majority canton is BE.
Variant a: SO/FR/mixed-label Bern-group speakers removed from training and test. Variant b: they are negatives.
Same protocol as EXP-S017 part 2 (5-fold speaker CV, clean test clips, 3-turn calls, thr 0.7).
--save VARIANT writes models/dialect_bern.npz (old head kept as models/dialect_bern_v2_beso.npz)."""
import collections, csv, shutil, sys
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
g = {"__file__": str(SPEECH / "eval/dialect_bern_v2.py"), "__name__": "x"}
sys.argv = [sys.argv[0], "--target=bern"] + sys.argv[1:]
exec(open(SPEECH / "eval/dialect_bern_v2.py").read().split("rng = np.random")[0], g)
Xo, spk_o, aug_o, folds_o = g["Xo"], g["spk_o"], g["aug_o"], g["folds_o"]
Xn, spk_n, folds_n = g["Xn"], g["spk_n"], g["folds_n"]
cc = {}
for r in csv.DictReader(open(SPEECH / "data_ext/asgdts/Clickworker_Test_Set/all.tsv"), delimiter="\t"):
    cc.setdefault(r["client_id"], collections.Counter())[r["accent"]] += 1
maj = {s: c.most_common(1)[0][0] for s, c in cc.items()}
pure = {s: len(c) == 1 for s, c in cc.items()}
is_be = lambda s: maj[s] == "BE" and pure[s]
grey = lambda s: (maj[s] in ("BE", "SO", "FR") or any(k in ("BE", "SO", "FR") for k in cc[s])) and not is_be(s)
yo = np.array([is_be(s) for s in spk_o], int); yn = np.array([is_be(s) for s in spk_n], int)
go = np.array([grey(s) for s in spk_o]); gn = np.array([grey(s) for s in spk_n])
THR = 0.7
rng = np.random.default_rng(0)

def run(variant, l2=1e-2):
    keep_o = ~go if variant == "a" else np.ones(len(yo), bool)
    keep_n = ~gn if variant == "a" else np.ones(len(yn), bool)
    Po, Pn = np.full(len(yo), np.nan), np.full(len(yn), np.nan)
    for f in range(5):
        to, tn = keep_o & (folds_o != f), keep_n & (folds_n != f) & (folds_n >= 0)
        h = g["train_head"](np.concatenate([Xo[to], Xn[tn]]), np.concatenate([yo[to], yn[tn]]), 2, l2=l2)
        Po[folds_o == f] = g["proba"](h, Xo[folds_o == f])[:, 1]
        Pn[folds_n == f] = g["proba"](h, Xn[folds_n == f])[:, 1]
    P = np.concatenate([Po[aug_o == 0], Pn[folds_n >= 0]]); S = np.concatenate([spk_o[aug_o == 0], spk_n[folds_n >= 0]])
    by = collections.defaultdict(list)
    for i, s in enumerate(S): by[s].append(i)
    stat = {}
    for s, ix in by.items():
        calls = [P[rng.choice(ix, min(3, len(ix)), replace=False)].mean() for _ in range(50)]
        stat[s] = (np.mean(np.array(calls) >= THR), np.mean(P[ix] >= THR))
    be = [v for s, v in stat.items() if is_be(s)]; gr = [v for s, v in stat.items() if grey(s)]
    ot = [v for s, v in stat.items() if not is_be(s) and not grey(s)]
    print(f"variant {variant} l2={l2:g}: BE speakers detected {sum(c >= .5 for c, _ in be)}/{len(be)} "
          f"({100 * np.mean([c >= .5 for c, _ in be]):.0f}%), always {sum(c == 1 for c, _ in be)}, never {sum(c == 0 for c, _ in be)} | "
          f"per clip {np.mean([p for _, p in be]):.2f} || other flagged {sum(c >= .5 for c, _ in ot)}/{len(ot)} "
          f"({100 * np.mean([c >= .5 for c, _ in ot]):.1f}%), per clip {np.mean([p for _, p in ot]):.2f} || "
          f"SO/FR flagged {sum(c >= .5 for c, _ in gr)}/{len(gr)}", flush=True)

for v in ("a", "b"):
    for l2 in (1e-2, 1e-1):
        run(v, l2)

if "--save" in sys.argv:
    v = sys.argv[sys.argv.index("--save") + 1]; l2 = float(sys.argv[sys.argv.index("--save") + 2])
    keep_o = ~go if v == "a" else np.ones(len(yo), bool); keep_n = ~gn if v == "a" else np.ones(len(yn), bool)
    W, b, mu, sd = g["train_head"](np.concatenate([Xo[keep_o], Xn[keep_n]]), np.concatenate([yo[keep_o], yn[keep_n]]), 2, l2=l2)
    out = SPEECH / "models/dialect_bern.npz"
    if not (SPEECH / "models/dialect_bern_v2_beso.npz").exists():
        shutil.copy(out, SPEECH / "models/dialect_bern_v2_beso.npz")
    thr = float(sys.argv[sys.argv.index("--save") + 3]) if len(sys.argv) > sys.argv.index("--save") + 3 else THR
    np.savez(out, W=W, b=b, mu=mu, sd=sd, labels=np.array(["andere", "Bern"]), layer=24, threshold=thr)
    print("saved", out.relative_to(SPEECH), "variant", v, "l2", l2)
