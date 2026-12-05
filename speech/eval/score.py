"""Score any `async def stt(wav, lang=None) -> str | None` on the 10 official recordings.

Per file: WER vs the official standard-language question, numbers correct (as digits, i.e. what the
agent's parser can read), intent kept (POST the transcript to the running server's /api/turn and compare
the outcome; for cases 2 and 9 also the calculated CHF 370), and STT latency.

Usage (from speech/):
  ../.venv/bin/python eval/score.py                                  # baseline: ../src/voicebot/voice.py (imported, not edited)
  ../.venv/bin/python eval/score.py --stt src/stt_accent.py --runs 2
  ../.venv/bin/python eval/score.py --stt server                     # through POST /api/stt of the running server
  ../.venv/bin/python eval/score.py --audio-dir eval/augmented/phone8k --label phone8k
Files are matched by their first two digits (NN_...), so augmented copies like 02_basel_frage02__noise.wav work.
Results: eval/results/<label>_<YYYYmmdd_HHMMSS>.json. Never restarts or edits the server; only calls it.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import re
import statistics
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEECH = HERE.parent
ROOT = SPEECH.parent
sys.path.insert(0, str(HERE))
from cases import CALC_EXPECT, CASES  # noqa: E402

SERVER = "http://127.0.0.1:8077"
# second reference: what ElevenLabs Scribe heard on the clean originals (run 1 of EXP-S002). Dialect-faithful,
# so WER vs it measures "hears the same words as the cloud baseline", independent of dialect->Standard rewriting.
ELEVEN_REF = HERE / "results" / "baseline_elevenlabs_20261204_155249.json"


def load_eleven_ref(path: Path) -> dict[int, str]:
    if not path.exists():
        return {}
    import json as _j
    rows = _j.loads(path.read_text())["rows"]
    return {r["case"]: r["heard"] for r in rows if r["run"] == 1 and r["heard"]}


# ---------- text normalisation for scoring (scorer only; independent of any recogniser) ----------
_THOUSANDS = re.compile(r"(?<!\d)(\d{1,3})(?:[’'.’  ](\d{3}))+(?![\d])")
_REF_WORDS = {"dix": "10", "zehn": "10"}  # number words that occur in the official questions


def fold_thousands(text: str) -> str:
    """1’000 / 1'000 / 1.000 / 1 000 -> 1000 (only when every group after the first has 3 digits)."""
    return _THOUSANDS.sub(lambda m: re.sub(r"\D", "", m.group(0)), text)


def wer_tokens(text: str, lang: str) -> list[str]:
    t = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    t = fold_thousands(t)
    t = t.replace("%", " pour cent " if lang == "fr" else " prozent ")
    t = re.sub(r"[^\w']+", " ", t).replace("'", " ")
    return [_REF_WORDS.get(w, w) for w in t.split()]


def wer(ref: str, hyp: str, lang: str) -> float:
    r, h = wer_tokens(ref, lang), wer_tokens(hyp, lang)
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hw in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw))
        prev = cur
    return prev[-1] / max(1, len(r))


def digit_numbers(text: str) -> set[float]:
    t = fold_thousands(unicodedata.normalize("NFC", text))
    return {float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", t)}


# ---------- systems under test ----------
def load_stt(spec: str):
    if spec == "server":
        async def stt(wav: bytes, lang: str | None = None) -> str | None:
            q = f"?lang={lang}" if lang else ""
            req = urllib.request.Request(f"{SERVER}/api/stt{q}", data=wav, headers={"Content-Type": "audio/wav"})
            try:
                r = await asyncio.to_thread(lambda: json.load(urllib.request.urlopen(req, timeout=60)))
                return r.get("text")
            except Exception:  # noqa: BLE001
                return None
        return stt, "server /api/stt"
    path = Path(spec).resolve()
    mod_spec = importlib.util.spec_from_file_location(f"stt_under_test_{path.stem}", path)
    mod = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(mod)
    if hasattr(mod, "warmup"):  # load local weights before timing starts
        t0 = time.perf_counter()
        mod.warmup()
        print(f"== warmup {time.perf_counter() - t0:.1f}s")
    return mod.stt, getattr(mod, "PROVIDER", path.name)


def agent_turn(text: str, session: str) -> dict:
    body = json.dumps({"text": text, "session": session, "channel": "voice"}).encode()
    req = urllib.request.Request(f"{SERVER}/api/turn", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


# ---------- run ----------
async def run_once(stt, files: list[Path], run: int, tag: str, use_agent: bool, pass_lang: bool,
                   eleven: dict[int, str]) -> list[dict]:
    rows = []
    for f in files:
        case = int(f.name[:2])
        stem, dialect, lang, expect, want_nums, ref = CASES[case]
        wav = f.read_bytes()
        t0 = time.perf_counter()
        try:
            heard = await stt(wav, lang if pass_lang else None)
        except Exception as e:  # noqa: BLE001  (the contract says stt must not raise: record it)
            heard, raised = None, repr(e)
        else:
            raised = None
        stt_s = time.perf_counter() - t0
        row = {"run": run, "case": case, "file": f.name, "dialect": dialect, "heard": heard,
               "stt_s": round(stt_s, 2), "raised": raised, "expected": expect}
        if heard:
            got = digit_numbers(heard)
            row.update(wer=round(wer(ref, heard, lang), 3), numbers=sorted(got),
                       numbers_ok=got == {float(n) for n in want_nums})
        else:
            row.update(wer=1.0, numbers=[], numbers_ok=False)
        if case in eleven:
            row["wer_vs_11l"] = round(wer(eleven[case], heard, lang), 3) if heard else 1.0
        if use_agent:
            if heard:
                try:
                    r = agent_turn(heard, f"speech-eval-{tag}-r{run}-c{case:02d}")
                    calc = r.get("calc") and r["calc"].get("insured_pays")
                    ok = r.get("outcome") == expect
                    if case in CALC_EXPECT:
                        ok = ok and calc is not None and abs(calc - CALC_EXPECT[case]) < 0.01
                    row.update(outcome=r.get("outcome"), calc=calc, intent_ok=ok, agent_ms=r.get("ms"))
                except Exception as e:  # noqa: BLE001
                    row.update(outcome=f"agent error: {e}", intent_ok=False)
            else:
                row.update(outcome="no transcript", intent_ok=False)
        rows.append(row)
        mark = "" if not use_agent else ("PASS" if row["intent_ok"] else "FAIL")
        print(f" r{run} #{case:2d} {mark:4s} num={'ok ' if row['numbers_ok'] else 'BAD'} wer={row['wer']:.2f} "
              f"w11={row.get('wer_vs_11l', float('nan')):.2f} stt={stt_s:4.1f}s {row.get('outcome', ''):14s} | {(heard or '<None>')[:90]}", flush=True)
    return rows


def summarise(rows: list[dict], runs: int, use_agent: bool) -> dict:
    out = {"per_run": []}
    for r in range(1, runs + 1):
        rr = [x for x in rows if x["run"] == r]
        lat = [x["stt_s"] for x in rr if x["heard"]]
        s = {"run": r, "n": len(rr), "numbers_ok": sum(x["numbers_ok"] for x in rr),
             "mean_wer": round(statistics.mean(x["wer"] for x in rr), 3),
             "mean_wer_vs_11l": round(statistics.mean(x["wer_vs_11l"] for x in rr), 3) if all("wer_vs_11l" in x for x in rr) else None,
             "none": sum(x["heard"] is None for x in rr), "raised": sum(bool(x["raised"]) for x in rr),
             "stt_min": min(lat, default=None), "stt_median": round(statistics.median(lat), 2) if lat else None,
             "stt_max": max(lat, default=None)}
        if use_agent:
            s["intent_ok"] = sum(x["intent_ok"] for x in rr)
        out["per_run"].append(s)
    # files whose transcript changed between runs (non-determinism)
    by_case: dict[int, set] = {}
    for x in rows:
        by_case.setdefault((x["file"]), set()).add(x["heard"])
    out["unstable_files"] = sorted(k for k, v in by_case.items() if len(v) > 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stt", default=str(ROOT / "src/voicebot/voice.py"),
                    help="path to a module with async stt(), or 'server' for POST /api/stt")
    ap.add_argument("--audio-dir", default=str(ROOT / "data"))
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--label", default=None)
    ap.add_argument("--no-agent", action="store_true", help="skip /api/turn (STT-only metrics)")
    ap.add_argument("--eleven-ref", default=str(ELEVEN_REF), help="ElevenLabs transcripts used as a 2nd reference")
    ap.add_argument("--lang-hint", action="store_true", help="pass the case language as `lang` to stt()")
    a = ap.parse_args()

    stt, provider = load_stt(a.stt)
    eleven = load_eleven_ref(Path(a.eleven_ref))
    files = sorted(p for p in Path(a.audio_dir).glob("[0-9][0-9]_*.wav") if int(p.name[:2]) in CASES)
    label = a.label or Path(a.stt).stem
    tag = f"{label}-{time.strftime('%H%M%S')}"
    print(f"== {provider} | {len(files)} files from {a.audio_dir} | runs={a.runs} | agent={'off' if a.no_agent else SERVER}")
    rows = []
    for r in range(1, a.runs + 1):
        rows += asyncio.run(run_once(stt, files, r, tag, not a.no_agent, a.lang_hint, eleven))
    summ = summarise(rows, a.runs, not a.no_agent)
    print("\n== summary")
    for s in summ["per_run"]:
        intent = f"intent {s['intent_ok']}/{s['n']} | " if "intent_ok" in s else ""
        print(f" run {s['run']}: {intent}numbers {s['numbers_ok']}/{s['n']} | WER official {s['mean_wer']:.3f} vs-11L {s['mean_wer_vs_11l']} | "
              f"stt min/med/max {s['stt_min']}/{s['stt_median']}/{s['stt_max']}s | None={s['none']} raised={s['raised']}")
    print(f" transcript changed between runs: {summ['unstable_files'] or 'none'}")
    res_dir = HERE / "results"
    res_dir.mkdir(exist_ok=True)
    out = res_dir / f"{label}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({"provider": provider, "stt": a.stt, "audio_dir": a.audio_dir, "runs": a.runs,
                               "summary": summ, "rows": rows}, ensure_ascii=False, indent=1))
    print(f" -> {out.relative_to(SPEECH)}")


if __name__ == "__main__":
    main()
