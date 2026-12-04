> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Architecture and decisions

Planned flow (not yet built, except the calculator):

```
mic/file → local Swiss German ASR → Apertus intent router
        → { deterministic calculator | retrieval over public BAG/CSS sources }
        → rule guardrails → text answer + sources (→ optional local TTS)
```

Outcomes per turn: `answer` · `clarify` · `refuse_recommendation` · `handover`.

## Principles
- Code computes money; Apertus classifies and phrases.
- Guardrails are rules that run regardless of model output.
- Every component can run on-premise; anything remote is listed with the data it receives.
  Today's plan sends transcript text to the Keera gateway.

## ADR process
Copy `decisions/ADR-0000-template.md` to the next number. Status: Proposed → Accepted → Superseded.
Link the `Q-####` it closes and the `EXP-####` that informed it. Never rewrite an accepted ADR.
Diagrams for the report go in `docs/` (create when the first one exists).
