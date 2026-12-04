> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Tests

`uv sync && uv run pytest -q`. Tests run offline: no key, gateway or model download. Keep them green.
Baseline covers the calculator and the integrity of the eval case file. It says nothing about ASR,
answers or guardrails; those are measured by `evals/`.
