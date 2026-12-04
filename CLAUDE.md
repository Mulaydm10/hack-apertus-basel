# CLAUDE.md: cold-start entry point

**What:** Team No Idea's entry for Hack Apertus Basel, CSS challenge: a Swiss German / French
voice-input assistant that explains Swiss health-insurance cost sharing, with sources.
Event facts and deadline: `COMPETITION.md`.

## Read order
`CLAUDE.md` → `STATE.md` → `VISION.md` → `COMPETITION.md` → `GOVERNANCE.md` → `AGENTS.md` →
tail of `worklog.md` → `experiments/experiment_log.md`

## Three files, three jobs
- `CLAUDE.md` (this): how to work here. Points outward.
- `STATE.md`: what is true **now**. Overwritten every session.
- `worklog.md`: how we got here. Append-only, never edited.

## Governance
Main Agent is Dhruv (Mulaydm10). LOCKED files need his approval and an audit row in `GOVERNANCE.md`.
`challenge_description.md` and `data/` are never edited. `README.md`, `technical_report.md`,
`LICENSE`, `src/` are never renamed or moved. Concurrency and work claims: `AGENTS.md`.

## IDs
`ADR-####` decisions · `Q-####` open questions · `EXP-####` experiments · `DEMO-####` demo scenarios.
Put the ID in logs, tables, directory names and commit messages, so `grep -rn '<ID>' .` gives the trace.

## Map
| Need | Go to |
|---|---|
| Judge-facing script and reset | `DEMO.md` |
| Rubric → evidence | `notes/judging_alignment.md` |
| What to hand in | `submissions/README.md` |
| Architecture and decisions | `design/README.md`, `design/decisions/` |
| Test cases and eval | `evals/README.md` |
| Public sources + licences | `notes/sources.md` |
| Terms | `notes/glossary.md` |

## Canonical commands
```sh
uv sync                              # set up
uv run pytest -q                     # tests (keep green)
uv run python evals/run_eval.py      # 10-case harness; unimplemented stages report NOT_RUN
cp .env.example .env                 # then fill in LLM_* ; load: set -a; source .env; set +a
```
App launch command: TODO(Dhruv): add when the first UI/CLI lands (ADR-0002).

## Hard rules
1. Money is computed only by `src/voicebot/calculator.py`. The LLM never does arithmetic.
2. No claim without a source from `notes/sources.md`; no source means clarify or hand over.
3. Never recommend a deductible, insurer or plan. No medical advice.
4. Never take, log or store insured numbers or real personal data.
5. Runtime LLM is Apertus v1.5 only. ASR/TTS must be open-weights and licence-checked.
6. Never commit `.env`, keys, model weights or live-caller audio.
7. Do not present mocked parts as real. Label them in `DEMO.md` and the report.
8. Once a demo path works, keeping it working outranks new features.
9. If a doc still says `TODO(Dhruv)`, say so. Never invent the value.
10. Do not commit or push unless a human asks.

## End-of-session checklist
- [ ] Overwrite `STATE.md`
- [ ] Append a dated **and timestamped** `worklog.md` entry
- [ ] Append any new `EXP-####` row
- [ ] Log any LOCKED-file edit in the `GOVERNANCE.md` audit table
- [ ] Release any finished or abandoned work claim
