# STATE: live snapshot (overwrite every session)

If this file and `worklog.md` disagree about what is true **now**, STATE wins; the worklog explains
how we got here.

**Last updated:** 2026-12-05 09:10 CET, main session (speech integration)
**Deadline:** see `COMPETITION.md`. **Time remaining at last update: about 24 h.**

## Done
- Local speech integrated (ADR-0003): /call on the Mac = Flix STT + Bern switch + Apertus dialect text + Piper voice; official 10: intent 10/10, numbers 10/10
- Calls viewer /calls; form-guide overlay + phone mode; task agent about 78 % on simulated calls, 0 leaks
- Scaffold around the official template (ADR-0001)
- Deterministic calculator for the simplified adult case, with tests
- Eval case file for the 10 test audios; harness skeleton

## In flight
- nothing

## Blocked
- Gateway calls: need `LLM_API_KEY` and exact model id (Q-0005)

## Not built yet
ASR, router, retrieval, guardrails, pipeline, UI, TTS. All demo scenarios are not runnable.

## Next intended step (proposed order)
1. Gateway hello-world with Apertus (EXP-0001)
2. ASR candidates on the 10 audios (EXP-0002, Q-0004)
3. Thin end-to-end path for DEMO-0001 using typed text, then plug in ASR
4. Freeze features about 5 h before the deadline; the rest is video, report, deck, ZIP

## Latest experiment
none yet

## Work claims
| Surface | Claimed by | Since (CET) | Note |
|---|---|---|---|
| _(none)_ | | | |
