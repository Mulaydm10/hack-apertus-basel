# STATE: live snapshot (overwrite every session)

If this file and `worklog.md` disagree about what is true **now**, STATE wins; the worklog explains
how we got here.

**Last updated:** 2026-12-06, main session (wrap-up after submission)
**Status:** submitted on sprintd (5 Dec 2026). Repo public. Demo services on the team Mac are stopped.

## Done
- Product "Grüezi": phone web app, voice call page, real phone line (Vonage audio only), Chrome form guide on css.ch,
  calls viewer, advisor console, presentation site (Vercel)
- Apertus v1.5 70B/8B as the only runtime LLM; evidence gate per sentence; calculator and deadlines in code
- Local speech: Flix Whisper STT, Bern detector, dialect text rewrite, SwissDial voices ZH/BE/LU/BS (+ Thorsten HD)
- Agent: presence checks, goodbyes, why-questions handled in DE/FR/IT/EN; no task loop on repeated amounts
- Native Bernese caller test (5 Dec): slower voice, phone numbers with pauses, dates as words, clearer ID wording
- Submission: video https://youtu.be/3BGeTppFWb0, TeamNoIdea_Report.pdf (6 p), pitch deck (10 slides), sprintd form

## Running now
- Vercel site: up (text, calculator, tasks, extension, browser voice)
- Team Mac: uvicorn :8077 stopped, Tailscale Funnel :8443 off. Swiss German speech and the phone line need a local run.

## Known limits
- Phone turn latency ~4–16 s; Bernese melody of the voice model; Luzern/Basel voices not native-reviewed
- SwissDial voices are CC-BY-NC-4.0 (non-commercial)

## Next (if continued)
Streaming STT/TTS, Swiss GPU host, native-speaker review per region, French/Italian phone voices, myCSS integration with CSS.
