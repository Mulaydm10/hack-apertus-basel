# AGENTS.md: concurrency rules (any framework)

Non-Claude agents: start with this file, then follow the read order, ID scheme, commands and hard
rules in `CLAUDE.md`. They apply to every agent and are kept only there.

## Surfaces and ownership
| Surface | Paths | Default owner |
|---|---|---|
| Speech in (and optional out) | `src/voicebot/asr.py` | TODO(Dhruv) |
| Router + LLM client | `src/voicebot/router.py`, `llm.py` | TODO(Dhruv) |
| Calculator | `src/voicebot/calculator.py`, `tests/` | TODO(Dhruv) |
| Retrieval + sources | `src/voicebot/retrieval.py`, `notes/sources.md` | TODO(Dhruv) |
| Guardrails | `src/voicebot/guardrails.py` | TODO(Dhruv) |
| Integration + UI | `src/voicebot/pipeline.py`, UI | TODO(Dhruv) |
| Eval | `evals/` | TODO(Dhruv) |
| Submission | `README.md`, `technical_report.md`, `DEMO.md`, `submissions/` | TODO(Dhruv) |

## Claiming work
1. Add a row to the claims table in `STATE.md` **before** editing a surface.
2. One claimant per surface. Do not edit a surface someone else holds.
3. Release the row the moment you stop. A stale claim blocks others worse than no claim.

## The one hard rule
**Any agent finishing a unit of work updates `STATE.md` before yielding.** "Finishing" includes
getting blocked and running out of turn or context budget.

## Interfaces
`pipeline.py` defines the shared result shape. Changing it requires telling the other claimants and
noting it in `worklog.md`.

## Conflicts
Never silently pick a winner. Record the conflict under **Blocked** in `STATE.md`, keep both
versions discoverable (branch, or a copy under `scratch/` with its path noted), and ask Dhruv.
