# Worklog: append-only history

Never edit past entries; correct by appending. Every entry is dated **and timestamped** (CET):
hackathon history moves hourly. Current truth lives in `STATE.md`.

Format: `## YYYY-MM-DD HH:MM CET | who | headline`, then bullets with IDs.

## 2026-12-04 14:09 CET | hackathon-setup agent | repo scaffolded
- ADR-0001 accepted (scaffold), ADR-0002 proposed (stack details)
- Open questions Q-0001 to Q-0013 registered
- Added calculator, tests, eval case file; nothing committed or pushed

## 2026-12-05 09:10 CET | main session | speech integrated
- speech_local.py wraps speech/src; /api/stt, /api/tts, /api/turn (call_id), /api/call/*, /api/phrase, /call
- score.py via the server: intent 10/10, numbers 10/10, WER 0.157; scripted call switches to Bern on turn 3
- 'Vielen Dank' / 'Mhm' get a polite reply; phone numbers are spoken digit by digit

## 2026-12-05 12:32 CET: submission PDFs restyled
Followed submissions/RESTYLE_BRIEF.md. Site theme applied (submissions/theme.py); report 6 pages, deck 10 slides, summary 1 page; demo video link added to technical_report.md, SPRINTD.md, deck. /calls screenshot left out: live viewer showed 0 calls. STATE.md not rewritten. Nothing committed.
