# ADR-0001: scaffold around the official template
- **Status:** Accepted
- **Date:** 2026-12-04 14:09 CET

## Context
The repo is a clone of the organizer template, whose layout must be kept. Humans and agents work it
at the same time under a short deadline.

## Decision
- Add cold-start files (`CLAUDE.md`, `STATE.md`, `worklog.md`), `AGENTS.md`, `DEMO.md`, governance.
- Keep the template's Apache-2.0 `LICENSE`; add no second license.
- No `ideas/` (idea chosen), no `models/` or new `data/` content (`data/` is organizer-owned).
- `evals/` because the subject is agentic; our references live there, never in `data/`.
- Python with `uv`; the calculator is plain standard library.

## Consequences
`README.md` gets a team section above the template text. Commits are left to the humans.
