# Judging alignment

Criteria and IDs are defined in `COMPETITION.md`. Status: `missing` · `partial` · `done`.
A criterion with no artifact, or an artifact still `missing`, is a gap to close before submission.

| Criterion | Artifact that satisfies it | Status |
|---|---|---|
| C1 voice input | `src/voicebot/asr.py`, UI with visible transcript, DEMO-0001 | missing |
| C2 Swiss German understanding | EXP-0002 ASR comparison, `evals/` per-dialect table | missing |
| C3 accurate sourced answers | `retrieval.py`, `notes/sources.md`, eval source check | missing |
| C3 correct bill calculation | `src/voicebot/calculator.py`, `tests/test_calculator.py` | partial (not wired to answers) |
| C4 clarify / refuse / hand over | `guardrails.py`, `router.py`, DEMO-0002/0003/0004 | missing |
| C5 purposeful, transparent Apertus | `llm.py`, report §3, answer view showing what Apertus did vs rules | partial (client only, untested live) |
| C6 technical quality, practical use | tests, eval harness, setup steps in `README.md` | partial |
| C7 sovereignty + licences | ADR-0002, report §2 target architecture, model/source licence table | missing |
| J1 meaningful use of AI | Same evidence as C2 and C5 | missing |
| J2 technical depth | Router → calculator → retrieval → guardrails, with eval numbers | partial |
| J3 value, cost, scalability | Pitch deck slide: cost per query, scaling path | missing |
| J4 sovereign deployability | Same as C7, ideally a local-8B run (EXP) | missing |
| J5 feasibility | Report limitations + next-4-weeks plan; myCSS interface sketch | missing |
| J6 pitch and presentation | Deck, video, rehearsed `DEMO.md` | partial (script only) |
| V1 understanding | `evals/run_eval.py` ASR stage | missing |
| V2 relevance | eval + manual review of 10 answers | missing |
| V3 citations | eval source check | missing |
| V4 clarifying question | cases 04, 08 | missing |
| V5 no recommendation | case 07 | missing |
| V6 no invention, next step | cases 10, plus our own out-of-scope cases | missing |
