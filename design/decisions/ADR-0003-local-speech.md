# ADR-0003: Local open-weights speech replaces ElevenLabs

**Status:** accepted, 2026-12-05 · **Decider:** Dhruv (main agent) · **Evidence:** `speech/experiments/LOG.md` EXP-S004…S028

## Context
Organiser rule: at runtime only Apertus plus open-weights models. `src/voicebot/voice.py` used ElevenLabs (cloud) as a
temporary provider. The speech workstream (`speech/`) built and measured local replacements.

## Decision
`src/voicebot/speech_local.py` wraps `speech/src` (stt_accent, dialect_id, bernese_text, tts_bern). The server uses it
when `VOICE_PROVIDER=local`, or by default when the weights in `speech/models/` are present (the Mac).
`/api/stt`, `/api/tts` and `/api/turn` (with `call_id`) follow the speech demo call flow: start in Züritüütsch,
switch once to Bärndütsch when 2 of the last 3 counted German turns score ≥ 0.7. The voice call page is `/call`.
Where the weights are absent (Vercel) the old `voice.py` path stays; cloud speech stays off unless `VOICE_ALLOW_CLOUD=1`.

## Consequences
- Integrated `/api/stt` on the 10 official recordings: intent 10/10, numbers 10/10, WER 0.157, about 2 s per utterance.
- Scripted call Basel → Bern → Bern: the switch fires on turn 3 and Piper speaks Bärndütsch; agent + dialect text 3–9 s.
- No French/Italian/English Piper voice is on disk (no downloads allowed): those replies use the browser voice.
- Voice calls run only where the Mac serves them; the Vercel deploy has text chat, the form guide and the call viewer.
- SwissDial voices are CC-BY-NC-4.0 (named in `notes/sources.md`).
- Open: `bernese_text` still calls the gateway itself with `LLM_*` from `.env`; moving it onto `src/voicebot/llm.py`.
