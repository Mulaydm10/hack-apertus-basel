"""Run the 10 organizer test audios through the pipeline. Unbuilt stages report NOT_RUN, never pass."""

import json
import sys
from datetime import datetime
from pathlib import Path

from voicebot.pipeline import run_audio

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
    rows = []
    for case in cases:
        row = {"id": case["id"], "variety": case["variety"], "expected": case["expected_outcome"]}
        try:
            turn = run_audio(ROOT / case["audio"])
        except NotImplementedError:
            row["status"] = "NOT_RUN"
        except Exception as error:  # one failing case must not hide the others
            row |= {"status": "ERROR", "error": f"{type(error).__name__}: {error}"}
        else:
            ok = turn.outcome == case["expected_outcome"]
            if case["expected_outcome"] == "answer":
                ok = ok and bool(turn.sources)
            row |= {
                "status": "PASS" if ok else "FAIL",
                "got": turn.outcome,
                "transcript": turn.transcript,
                "text": turn.text,  # amounts and content need manual review
                "sources": turn.sources,
            }
        rows.append(row)
        print(f"{row['id']}  {row['variety']:<14} expected={row['expected']:<22} {row['status']}")
    out = ROOT / "evals" / "results"
    out.mkdir(exist_ok=True)
    (out / f"{datetime.now():%Y-%m-%d_%H%M%S}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    passed = sum(r["status"] == "PASS" for r in rows)
    print(f"{passed}/{len(rows)} passed outcome and source-presence checks")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
