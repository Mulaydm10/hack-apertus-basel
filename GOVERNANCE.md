> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Governance

**Main Agent:** Dhruv (Mulaydm10): sole authority over LOCKED files. Others propose a change via
`research/open_questions.md` or by asking him.

## File categories
| Category | Files | Rule |
|---|---|---|
| **LOCKED** | `COMPETITION.md`, `VISION.md`, `GOVERNANCE.md`, `design/README.md`, `experiments/README.md`, `research/README.md`, `notes/ai_onboarding_prompt.md`, `logs/README.md`, `tests/README.md` | Edit only with Main Agent approval; add an audit row |
| **Organizer-owned** | `challenge_description.md`, `data/` | Never edit |
| **Organizer layout** | `README.md`, `technical_report.md`, `LICENSE`, `src/` | Never rename or move; README and report may be filled in |
| **Append-only** | `worklog.md`, `experiments/experiment_log.md`, `research/prior_art.md`, `research/open_questions.md` | Add only; correct by appending |
| **Deliberately not locked** | see below | Keep current |

## Deliberately NOT locked
`CLAUDE.md`, `STATE.md`, `AGENTS.md` and `DEMO.md` are intentionally absent from the LOCKED list.
Their whole value is staying current, which locking would defeat.

Accepted ADRs are not rewritten; supersede them with a new ADR.

## Audit table (every LOCKED-file edit, including initial authorship)
| Date (CET) | File(s) | Change | By | Approved by |
|---|---|---|---|---|
| 2026-12-04 | all LOCKED files listed above | Initial authorship by scaffold (ADR-0001) | hackathon-setup agent | requested by Dhruv |
