"""EXP-S024: which live switch rule? Same held-out probabilities as EXP-S018 (variant a, l2 0.01, 5-fold speaker CV,
clean test clips). Simulated calls of 6 German turns per speaker (clips drawn at random, with replacement when a speaker
has fewer clips). Rule fires once (sticky). Reports: BE speakers switched by turn 3 / 4 / 6, and false switches on other
speakers over the whole call. Tester call 2438f4 (01:22) is replayed with its logged p values as a sanity check."""
import collections, sys
from pathlib import Path
import numpy as np
SPEECH = Path(__file__).resolve().parents[1]
src = open(SPEECH / "eval/bern_only.py").read().split("for v in (\"a\", \"b\"):")[0]
src = src.replace("    be = [v for s", "    return P, S\n    be = [v for s")
g = {"__file__": str(SPEECH / "eval/bern_only.py"), "__name__": "x"}
sys.argv = [sys.argv[0]]
exec(src, g)
P, S = g["run"]("a", 1e-2)
is_be, grey = g["is_be"], g["grey"]
by = collections.defaultdict(list)
for i, s in enumerate(S): by[s].append(i)

def mean2(ps, t=.6):  # current: mean of last 2 >= t
    return next((k for k in range(1, len(ps)) if np.mean(ps[k-1:k+1]) >= t), None)
def k_of_n(k, n, t):
    return lambda ps: next((j for j in range(len(ps)) if sum(p >= t for p in ps[max(0, j-n+1):j+1]) >= k), None)
def mean3(ps, t=.6):
    return next((k for k in range(2, len(ps)) if np.mean(ps[k-2:k+1]) >= t), None)
RULES = {"mean of last 2 >= .6 (current)": mean2, "2 of last 3 >= .6": k_of_n(2, 3, .6), "2 of last 3 >= .7": k_of_n(2, 3, .7),
         "2 of last 4 >= .6": k_of_n(2, 4, .6), "2 of last 4 >= .7": k_of_n(2, 4, .7), "mean of last 3 >= .5": lambda p: mean3(p, .5),
         "1 turn >= .9": k_of_n(1, 1, .9)}
rng = np.random.default_rng(1); N = 6; CALLS = 60
sims = {s: [P[rng.choice(ix, N, replace=len(ix) < N)] for _ in range(CALLS)] for s, ix in by.items()}
print(f"BE speakers {sum(is_be(s) for s in sims)}, other {sum(not is_be(s) and not grey(s) for s in sims)}, SO/FR grey {sum(grey(s) for s in sims)}")
tester = [0.015, 0.0, 0.195, 0.202, 0.871, 0.035, 1.0]  # call 2438f4 German turns before the two junk turns
for name, rule in RULES.items():
    res = {s: [rule(list(c)) for c in cs] for s, cs in sims.items()}
    by_t = lambda t, grp: np.mean([np.mean([r is not None and r < t for r in res[s]]) >= .5 for s in grp])
    be = [s for s in res if is_be(s)]; ot = [s for s in res if not is_be(s) and not grey(s)]; gr = [s for s in res if grey(s)]
    fa_calls = np.mean([r is not None for s in ot for r in res[s]])
    t = rule(tester)
    print(f"{name:32s} BE switched by turn 3: {100*by_t(3, be):3.0f}%  4: {100*by_t(4, be):3.0f}%  6: {100*by_t(6, be):3.0f}% | "
          f"false switch: {100*fa_calls:4.1f}% of other calls | SO/FR {100*np.mean([r is not None for s in gr for r in res[s]]):3.0f}% | "
          f"tester call: {'turn ' + str(t + 1) if t is not None else 'never'}")
