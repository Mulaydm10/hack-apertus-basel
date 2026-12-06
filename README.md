# Hack Apertus Basel — Challenge Partner: CSS

**Team No Idea**

Template repository for [Hack Apertus](https://hackapertus.ch/) submissions.
Every project keeps the same layout, so organizers and judges find the same
things in the same place.

Submissions must use the v1.5 Apertus model family.
The submission must comply with the [HackApertus T&C](https://hackapertus.ch/terms-and-conditions) and the [model and challenge requirements](https://hackapertus.notion.site/basel-challenges-model-requirements)

## Team No Idea: Grüezi

A voice assistant for CSS customers that understands spoken Swiss German (and French, Italian, English),
answers questions about the basic insurance with sources, calculates costs, guides callers through self-service
forms without ever taking their identifiers, and hands over to a human with a summary. At runtime it uses only
Apertus v1.5 and open-weights models; it can answer in Züritüütsch, Bärndütsch, Luzärndütsch or Baseldytsch.

**Live:** https://hack-apertus-basel.vercel.app · phone app [/phone](https://hack-apertus-basel.vercel.app/phone) ·
presentation [/site](https://hack-apertus-basel.vercel.app/site) · voice call [/call](https://hack-apertus-basel.vercel.app/call) ·
calls viewer [/calls](https://hack-apertus-basel.vercel.app/calls) · advisor console [/ops](https://hack-apertus-basel.vercel.app/ops) ·
Chrome extension [/extension.zip](https://hack-apertus-basel.vercel.app/extension.zip).
Swiss German speech (STT, dialect voices, phone line) runs on the team Mac; the Vercel site reaches it only while that
machine is online. Since the event ended the Mac is offline: the site, chat, calculator, tasks, extension and browser voice
still work; Swiss German speech and the phone line need a local run (see Setup).

### Submission
| | |
|---|---|
| Demo video (2 min) | https://youtu.be/3BGeTppFWb0 |
| Technical report | [TeamNoIdea_Report.pdf](TeamNoIdea_Report.pdf) · source [technical_report.md](technical_report.md) |
| Pitch deck | [TeamNoIdea_PitchDeck.pdf](https://hack-apertus-basel.vercel.app/site/TeamNoIdea_PitchDeck.pdf) |
| Presentation site | https://hack-apertus-basel.vercel.app/site (criteria checked one by one on page 07) |

### What it does
- **Understands** spoken Swiss German (Zürich, Bern, Basel, Luzern, Wallis), French, Italian, English (Flix Whisper large-v3, local).
- **Answers with sources** from BAG and css.ch; every sentence must be found in its cited passage by code (evidence gate).
- **Calculates** bills in code (sample bill: CHF 1,000 with Franchise 300 → customer pays CHF 370, insurer CHF 630).
- **Asks back** when a question is ambiguous, **never recommends** a Franchise or plan (factors + next step instead),
  **hands over** to an advisor with a summary, sends emergencies to 144.
- **Self-service tasks** (change Franchise, report a move or accident, order documents) without ever taking a customer
  number, birth date or IBAN; the customer always submits. A Chrome extension guides them field by field on css.ch.
- **Speaks back** in Züritüütsch, Bärndütsch, Luzärndütsch or Baseldytsch (SwissDial Piper voices), on the web or over a
  real phone line. Tested with a native Bernese caller on 5 Dec 2026; his fixes are in.

### Results (team-run, see `evals/` and the report)
Official speech set: intent 10/10, numbers 10/10, WER 0.157 · voice end-to-end 58/60 turns (clean, 8 kHz phone, noise,
slow, fast) · held-out questions 13–14/15 (3 sets) · hard multi-turn 9/10 · out-of-bounds 9/10 · task agent 34/40 and
30/39 on simulated callers · 0 personal-data leaks · `pytest` 16/16.

**Current state:** submitted. See [STATE.md](STATE.md), [technical_report.md](technical_report.md) and `evals/`.

### Setup
Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest -q
cp .env.example .env              # set LLM_BASE_URL, LLM_API_KEY, LLM_NAME (Apertus v1.5), then: set -a; source .env; set +a
uv run python evals/run_heldout.py   # also run_hard.py, run_oob.py, run_tasks.py, run_bag10.py
```

Launch (text + browser voice; works without the speech models):
```sh
set -a; source .env; set +a
uv run uvicorn voicebot.server:app --app-dir src --port 8077   # then open http://localhost:8077/phone
```
Swiss German speech is optional and local: put the models in `speech/models/` (Flix Whisper large-v3 converted to MLX 8-bit, SwissDial Piper voices; sources and
licences in `notes/sources.md`, design in `design/decisions/ADR-0003-local-speech.md`); the server switches to them automatically.

### AI tools and templates used
- Template: [HackApertus/basel-css](https://github.com/HackApertus/basel-css).
- Claude Code (Anthropic), development time only: generated the repository scaffold, documentation,
  initial calculator, tests and eval harness on 2026-12-04.
- Claude Code also wrote most of the application code, the presentation site integration, the evals and the
  submission documents during the event, under the team's direction and review.
- Development time only, never at runtime: GLM-5.3-Flash on CSCS as the simulated caller in the task evals;
  ElevenLabs for early voice tests and for transcribing the tester's voice review; macOS speech for the demo video voice-over.
- Product runtime LLM: Apertus v1.5 70B and 8B only. Speech: Flix Whisper large-v3 (Apache-2.0), SwissDial Piper voices
  (CC-BY-NC-4.0), Thorsten (Hochdeutsch). Full list with versions and licences: [notes/sources.md](notes/sources.md).

### Working in this repo
Cold-agent read order: `CLAUDE.md` (or `AGENTS.md`) → `STATE.md` → `VISION.md` → `COMPETITION.md` →
`GOVERNANCE.md` → `AGENTS.md` → tail of `worklog.md` → `experiments/experiment_log.md`.

End of session: overwrite `STATE.md` · append a dated+timestamped `worklog.md` entry · append new
`EXP-####` rows · log LOCKED-file edits in `GOVERNANCE.md` · release work claims.
If a doc still says `TODO(Dhruv)`, say so rather than invent. Deadline and rules: [COMPETITION.md](COMPETITION.md).

---

*Organizer template text follows.*

## 🎯 The Challenge

Voicebot for Swiss Health Insurance Customers

The voicebot that helps customers understand the Swiss health insurance system, with sources and clarifying questions.

## 🔧 Resources & Tools

Check our resources & tools page for detailed information:
[Resources & Tools](https://hackapertus.notion.site/basel-resources-tools)

| Models           | URL                                      |
|------------------|------------------------------------------|
| Apertus v1.5 8B  | [huggingface.co/swiss-ai/Apertus-v1.5-8B](https://huggingface.co/swiss-ai/Apertus-v1.5-8B)  |
| Apertus v1.5 70B | [huggingface.co/swiss-ai/Apertus-v1.5-70B](https://huggingface.co/swiss-ai/Apertus-v1.5-70B) |

## The structure

Keep the files and directories as shown below — don't rename or move them.

| Path | What it is |
| --- | --- |
| `README.md` | The submission requirements |
| `technical_report.md` | The deeper write-up: architecture, evaluation, limitations |
| `challenge_description.md` | Complete Challenge description incl. deliverables 
| `LICENSE` | Apache-2.0 |
| `src/` | Your code |

## Environment

- Include instructions for running the project in your technical report.
- Use the following environment variables:
```
LLM_NAME — name and version of the model
LLM_BASE_URL — endpoint base URL
LLM_API_KEY — your API key
```

## 📦 Submission Requirements & Deliverables

The submission must:
1. follow the template repo and include all prerequisite files and definitions
2. run end-to-end when judges try to run it

### Git repo (URL)
- Create your repo from this template (**Use this template**).
- Keep the layout as it is: don't rename or move its files.
- Set the repo to PUBLIC (Settings --> Collaborators --> Manage Visibility)
- Submit the URL of YOUR Git repo.

### Technical Report (pdf)
- Update [technical_report.md](technical_report.md) in this repository with all the details for your submission.
- Upload a pdf of your technical report to the root of the repo, named as `TeamName_Report.pdf`.
- Format: pdf, max. 6 pages w/o references
- Submit the pdf of the technical report.

### Demo video (URL)
- Max. 2 min demo video of your prototype
- Add the link to the **Demo** field at the top of [technical_report.md](technical_report.md)
- Submit the URL of the video.

### Pitch deck (pdf)
- Max. 10 slides

## Getting started

1. Click **Use this template** to create your own repository.

## License

All Hack Apertus projects are open-sourced. Please check our Terms & Conditions for specific licensing details (6. What you build is open source): https://hackapertus.ch/terms-and-conditions

## Support

### FAQ
💡 https://hackapertus.ch/faq

### Contact

💬 In case you have questions, join the conversation on Discord. Alternatively, send an email to “hello@hackapertus.ch”.
