import json
from pathlib import Path

from voicebot.pipeline import Outcome

ROOT = Path(__file__).resolve().parents[1]


def test_cases_cover_all_test_audio():
    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
    assert len(cases) == 10
    assert {c["audio"] for c in cases} == {f"data/{p.name}" for p in (ROOT / "data").glob("*.wav")}
    for case in cases:
        Outcome(case["expected_outcome"])
        assert case["question"] and case["expected_behaviour"]
