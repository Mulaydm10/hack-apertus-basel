> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Event facts: the single source of truth

Every other doc **links here** and never restates a date, a time or a weight. If you find a copy
elsewhere, delete it and replace it with a link. All times carry a timezone: a bare time with no
timezone has caused real missed submissions. (Organizer files `README.md`, `challenge_description.md`
and `data/` are upstream originals and are left as they are.)

## Event
| Fact | Value | Source |
|---|---|---|
| Name | Hack Apertus Basel, CSS challenge: Voicebot for Swiss Health Insurance Customers | brief, `challenge_description.md` |
| Venue | FHNW Campus Dreispitz, Basel, 4–5 December 2026 | brief |
| **SUBMISSION DEADLINE** | **Saturday 5 December 2026, 14:30 CET (UTC+1)** | brief |
| Partner pitches | 5 Dec 15:00–17:00 CET | brief |
| Finals | 5 Dec 17:30 CET, top 8 | brief (conflicts with deck, see below) |
| Event links | https://hackapertus.ch/ · https://hackapertus.ch/faq · https://hackapertus.ch/terms-and-conditions | `README.md` |
| Model requirements | https://hackapertus.notion.site/basel-challenges-model-requirements | `README.md` |
| Template / upstream | https://github.com/HackApertus/basel-css | git remote `upstream` |
| Partner contact | Rea Wenk (CDO CSS) | CSS deck in `data/` |
| Support | Discord · hello@hackapertus.ch | `README.md` |

## Team: Team No Idea
| Member | GitHub | Role |
|---|---|---|
| Dhruv | Mulaydm10 | Main Agent authority (see `GOVERNANCE.md`) |
| TODO(Dhruv): second member name | TODO(Dhruv): handle | TODO(Dhruv): role |

## Deliverables
| # | Deliverable | Constraint |
|---|---|---|
| 1 | Public GitHub repo URL | Template layout kept; README has setup steps and a note on AI tools/templates used; must run end to end for judges |
| 2 | Demo video (URL) | ≤ 2 min, screen recording with voice; link also in the **Demo** field of `technical_report.md` |
| 3 | ZIP | Pitch deck PDF ≤ 10 slides + technical report PDF ≤ 6 pages (`README.md`: excluding references) |
| 4 | Report PDF in repo root | Named `TeamName_Report.pdf` per `README.md`; planned: `TeamNoIdea_Report.pdf` |
| 5 | sprintd description | Problem in the partner's words · solution · how it works, incl. what is real vs mocked · next 4 weeks |

TODO(Dhruv): sprintd URL, field length limits, ZIP file naming and upload location (Q-0011).

## Judging
No weights are published in anything in this repo. TODO(Dhruv): add weights if announced (Q-0002).

### A. Challenge evaluation criteria (`challenge_description.md`)
| ID | Criterion | Weight |
|---|---|---|
| C1 | Quality of the voice input experience | TODO(Dhruv) |
| C2 | Speech understanding, especially everyday language and Swiss German | TODO(Dhruv) |
| C3 | Accuracy, clarity and source grounding of answers | TODO(Dhruv) |
| C4 | Handling/robustness: uncertainty, unanswerable questions, recommendation requests (clarify, refuse, hand over) | TODO(Dhruv) |
| C5 | Purposeful and transparent use of Apertus | TODO(Dhruv) |
| C6 | Technical quality and potential for practical use | TODO(Dhruv) |
| C7 | Sovereign deployability; licensing and data-protection compliance | TODO(Dhruv) |

Correct calculation of the sample bill is a stated success criterion.

### B. Jury criteria, 0–5 points each (CSS deck, slide "How It Is Evaluated")
J1 Meaningful use of AI · J2 Technical depth · J3 Value, cost, scalability ·
J4 Sovereign deployability · J5 Feasibility · J6 Pitch and presentation.
**Live demo: 5–6 voice calls judged by the jury.**

### C. Test-set validation (same slide)
V1 Understanding (speech recognition) · V2 Answer relevance · V3 Source citation for answerable
questions · V4 Clarifying question for ambiguous questions · V5 Guardrail: no recommendation ·
V6 No invented answer, but a next step.

## Known conflicts: confirm with organizers, do not assume
- Finalists: brief says **top 8** at 17:30; the deck says **top 6** advance to the city final (Q-0003).
- Two criteria sets (A and B). Cover both until told otherwise (Q-0002).
- `challenge_description.md` links the *zurich* model-requirements page, `README.md` the *basel* one (Q-0007).
- `data/data_description.md` lists case 07 as `.mp4`; the file present is `.wav`.

## Hard rules
- Apertus **v1.5** model family (8B or 70B). Deck: "Runs in the sovereign Phönix environment, Apertus only".
- Planned access: Keera gateway `https://gateway.keera.ch/api/v1` (OpenAI-compatible).
- Env vars: `LLM_NAME`, `LLM_BASE_URL`, `LLM_API_KEY`. Never commit `.env` or a key.
- Open-weights tools are allowed for speech recognition, synthesis and inference.
- External services only with public or synthetic test data; document what is sent to them.
- No confidential CSS data, no real customer data, no personal health data. No binding insurance decisions.
- No personal legal, medical or insurance advice; never recommend an insurer, plan or deductible.
- Document every model, dataset and source: version, licence, dev vs runtime role, limitations.
- Publish freely as Open Commons. Repo licence file: Apache-2.0; report template states CC-BY-4.0.
- Target architecture must be declared: on-premise, air-gapped, or sovereign Swiss cloud.
- API rate limits / quota: TODO(Dhruv) (Q-0005)
- Rules on pre-built work and AI-generated code: TODO(Dhruv): check T&C (Q-0012)
