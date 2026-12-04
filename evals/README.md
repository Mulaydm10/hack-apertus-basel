# Evals

`uv run python evals/run_eval.py` (exit code 1 until all 10 pass). Results go to `evals/results/`
(gitignored); record headline numbers as an `EXP-####` row.

- `cases.json`: copied from `data/data_description.md`. `expected_outcome` and
  `expected_calculation` are **our** labels; check them. Case 04 also allows a general example.
- Checked automatically today: outcome type, and that answers carry a source.
- Not yet checked: amounts in the answer text, source correctness, transcription quality.
- The `data/*.txt` verbatim transcripts are blank and `data/` is not ours to edit. For word error
  rate, put verbatim references in `evals/references/<id>.txt`. `question` is not verbatim dialect.
- These 10 cases are what we tune on, so they overstate quality. Add our own held-out questions.
