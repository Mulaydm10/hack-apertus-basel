"""EXP-S017: Bern detector stress test.
Part 1: shipped head (models/dialect_bern.npz) on the 10 official files x 5 degradations (eval/augmented/*).
Part 2: every ASGDTS Bern speaker scored by a head that never saw that speaker (5-fold speaker CV, same recipe as the
        shipped head), clean and channel-augmented clips; per-speaker p(Bern) over 1 clip and 3-clip calls.
Usage: ../.venv/bin/python eval/bern_stress.py"""
import asyncio, collections, json, sys
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
from cases import CASES
import dialect_id as D
THR = 0.7
print("== Part 1: official files under degradation (shipped head, thr 0.7)")
tot = collections.Counter()
for v in ["clean", "phone8k", "noise", "slow", "fast", "phone_noise"]:
    cells = []
    for n, c in CASES.items():
        f = SPEECH.parent / "data" / f"{c[0]}.wav" if v == "clean" else next((SPEECH / "eval/augmented" / v).glob(f"{n:02d}_*"))
        r = asyncio.run(D.bernese(f.read_bytes()))
        isb = c[1] == "Bern"
        ok = r["bernese"] == isb
        tot[(v, "bern" if isb else "other", ok)] += 1
        cells.append(f"{n:02d}{'B' if isb else ''}:{r['p_bern']:.2f}{'' if ok else '!'}")
    print(f"{v:12s} " + " ".join(cells))
for v in ["clean", "phone8k", "noise", "slow", "fast", "phone_noise"]:
    print(f"  {v:12s} Bern caught {tot[(v,'bern',True)]}/2   false Bern {tot[(v,'other',False)]}/8")

print("\n== Part 2: all ASGDTS Bern speakers, each scored by a head that never saw them")
g = {"__file__": str(SPEECH / "eval/dialect_bern_v2.py"), "__name__": "x"}
sys.argv = ["x", "--target=bern"]
exec(open(SPEECH / "eval/dialect_bern_v2.py").read().split("rng = np.random")[0], g)
Xo, yo, spk_o, aug_o, folds_o = g["Xo"], g["yo"], g["spk_o"], g["aug_o"], g["folds_o"]
Xn, yn, spk_n, folds_n = g["Xn"], g["yn"], g["spk_n"], g["folds_n"]
Po = np.zeros(len(yo)); Pn = np.zeros(len(yn))
for f in range(5):
    m = (folds_n != f) & (folds_n >= 0)
    h = g["train_head"](np.concatenate([Xo[folds_o != f], Xn[m]]), np.concatenate([yo[folds_o != f], yn[m]]), 2, l2=1e-2)
    Po[folds_o == f] = g["proba"](h, Xo[folds_o == f])[:, 1]
    Pn[folds_n == f] = g["proba"](h, Xn[folds_n == f])[:, 1]
rng = np.random.default_rng(0)
def per_speaker(P, y, s, mask):
    by = collections.defaultdict(list)
    for i in np.where(mask)[0]: by[s[i]].append(i)
    rows = []
    for sp, ix in by.items():
        p = P[ix]
        calls3 = [P[rng.choice(ix, min(3, len(ix)), replace=False)].mean() for _ in range(50)]
        rows.append((sp, y[ix[0]], len(ix), np.mean(p >= THR), np.mean(np.array(calls3) >= THR), np.median(p)))
    return rows
for label, P, y, s, mask in [("clean clips", np.concatenate([Po, Pn[folds_n >= 0]]), np.concatenate([yo, yn[folds_n >= 0]]),
                              np.concatenate([spk_o, spk_n[folds_n >= 0]]), np.concatenate([aug_o == 0, np.ones((folds_n >= 0).sum(), bool)])),
                             ("degraded (phone/reverb/noise/EQ)", Po, yo, spk_o, aug_o > 0)]:
    rows = per_speaker(P, y, s, mask)
    b = [r for r in rows if r[1] == 1]; o = [r for r in rows if r[1] == 0]
    print(f"-- {label}: {len(b)} Bern speakers, {len(o)} other speakers")
    print(f"   Bern speakers detected (3-turn call, >=50% of calls): {sum(r[4] >= .5 for r in b)}/{len(b)}"
          f" | always (100% of calls): {sum(r[4] == 1 for r in b)}/{len(b)} | never: {sum(r[4] == 0 for r in b)}/{len(b)}")
    print(f"   per single clip: Bern caught {np.mean([r[3] for r in b]):.2f} | other speakers wrongly 'Bern' {np.mean([r[3] for r in o]):.2f}")
    print(f"   other speakers flagged Bern in >=50% of 3-turn calls: {sum(r[4] >= .5 for r in o)}/{len(o)}")
    if label == "clean clips":
        worst = sorted(b, key=lambda r: r[4])[:8]
        print("   hardest Bern speakers (spk, clips, call-detect rate, median p):", [(r[0], r[2], round(r[4], 2), round(r[5], 2)) for r in worst])

print("\n== Part 3: Bern-group speakers split by canton (clean clips, 3-turn calls)")
import csv
canton = {}
for r in csv.DictReader(open(SPEECH / "data_ext/asgdts/Clickworker_Test_Set/all.tsv"), delimiter="\t"):
    canton.setdefault(r["client_id"], collections.Counter())[r["accent"]] += 1
rows = per_speaker(np.concatenate([Po, Pn[folds_n >= 0]]), np.concatenate([yo, yn[folds_n >= 0]]),
                   np.concatenate([spk_o, spk_n[folds_n >= 0]]), np.concatenate([aug_o == 0, np.ones((folds_n >= 0).sum(), bool)]))
by = collections.defaultdict(list)
for r in rows:
    if r[1] == 1: by[canton[r[0]].most_common(1)[0][0]].append(r)
for c, rs in sorted(by.items()):
    print(f"  {c}: {len(rs)} speakers | detected in >=50% of calls {sum(r[4] >= .5 for r in rs)}/{len(rs)} | "
          f"mean call-detect rate {np.mean([r[4] for r in rs]):.2f} | per clip {np.mean([r[3] for r in rs]):.2f}")
