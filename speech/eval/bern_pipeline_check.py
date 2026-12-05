"""EXP-S018 end-to-end: stt_accent language ID -> dialect_id.bernese(wav, lang) on 10 official files x 6 conditions."""
import asyncio, collections, sys
from pathlib import Path
SPEECH = Path(__file__).resolve().parents[1]
sys.path += [str(SPEECH / "eval"), str(SPEECH / "src")]
from cases import CASES
import stt_accent as S, dialect_id as D
S.warmup()
tot = collections.Counter()
for v in ["clean", "phone8k", "noise", "slow", "fast", "phone_noise"]:
    cells = []
    for n, c in CASES.items():
        f = SPEECH.parent / "data" / f"{c[0]}.wav" if v == "clean" else next((SPEECH / "eval/augmented" / v).glob(f"{n:02d}_*"))
        wav = f.read_bytes()
        d = asyncio.run(S.stt_detail(wav)); lang = d["lang"] if d else None
        r = asyncio.run(D.bernese(wav, lang))
        isb = c[1] == "Bern"; ok = r["bernese"] == isb
        tot[(v, isb, ok)] += 1
        cells.append(f"{n:02d}{'B' if isb else ''}[{lang}]{r['p_bern']:.2f}{'' if ok else '!'}")
    print(f"{v:12s} " + " ".join(cells), flush=True)
for v in ["clean", "phone8k", "noise", "slow", "fast", "phone_noise"]:
    print(f"  {v:12s} Bern caught {tot[(v, True, True)]}/2   false Bern {tot[(v, False, False)]}/8")
print("TOTAL correct", sum(n for (v, b, ok), n in tot.items() if ok), "/ 60")
