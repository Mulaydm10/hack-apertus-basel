# ADR-0002: stack details
- **Status:** Proposed
- **Date:** 2026-12-04 14:09 CET
- **Closes:** Q-0004, Q-0008, Q-0009, Q-0010 · **Evidence:** EXP-0001, EXP-0002 (planned)

## Context
Settled: Python core, deterministic calculator, Apertus v1.5 as the only runtime LLM.
Everything below is open. Verify licences before choosing; none has been checked yet.

## Options
| Layer | Candidates | Criteria |
|---|---|---|
| ASR | Whisper large-v3 / turbo; a Swiss German fine-tune (TODO(Dhruv): identify) | dialect accuracy on the 10 audios incl. Wallis, French, latency on demo laptop, licence |
| LLM | Apertus v1.5 8B vs 70B via Keera; local 8B | routing accuracy, latency, offline story |
| Retrieval | keyword/BM25 over curated snippets; embeddings with an open model | traceable citations, setup time |
| UI | CLI; minimal web page with mic; a Python UI library | live-call reliability, transcript and sources visible |
| TTS (stretch) | an open-weights local voice; none | licence, effort |
| Target architecture | on-premise; air-gapped; Swiss cloud | what we can honestly demonstrate |

## Decision
TODO(Dhruv)

## Consequences
Whoever accepts this adds dependencies, fills the launch command in `CLAUDE.md`, `README.md` and
`DEMO.md`, and keeps tests green in the same change.
