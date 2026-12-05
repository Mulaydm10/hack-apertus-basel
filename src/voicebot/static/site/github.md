repo: Mulaydm10/hack-apertus-basel
branch: main

## Last sync
date: 2026-12-05T08:40:00Z

### Updated in this project
- Atelier theme (paper, ink, clay; Instrument Serif headlines); added Knowledge graph + Go-to-market pages
- Split into an 8-page site (Autopsy-style tabs): Overview, Problem, Phone app, Extension, Agents, Console, Criteria, Sovereignty
- New live agent map (pattern from tech-europe-big-berlin-hack app/static/flow.js)

## Screen map
| Screen | Repo files |
|---|---|
| Voice Guide.dc.html (Overview) | README.md, VISION.md, speech/context/01_project.md |
| VG 01 Problem.dc.html | challenge_description.md, VISION.md, data/data_description.md, FEATURES.md |
| VG 02 Phone App.dc.html | src/voicebot/static/app.html |
| VG 03 Extension.dc.html | extension/*, src/voicebot/guide.py |
| VG 04 Agents.dc.html | src/voicebot/server.py, agent.py, router.py, guardrails.py, speech_local.py |
| VG 05 Knowledge.dc.html | src/voicebot/kb/*, facts.py |
| VG 06 Console.dc.html | src/voicebot/static/ops.html, calls.html |
| VG 07 Criteria.dc.html | COMPETITION.md, notes/judging_alignment.md, FEATURES.md, data/data_description.md |
| VG 08 Sovereignty.dc.html | design/decisions/ADR-0003-local-speech.md, src/voicebot/store.py, notes/sources.md |
| VG 09 Business.dc.html | FEATURES.md, COMPETITION.md (jury J3/J5) |
