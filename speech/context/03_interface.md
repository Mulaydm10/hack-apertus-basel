# Interface your module must honour (drop-in for src/voicebot/voice.py)

Current function in `src/voicebot/voice.py` (read it, do not edit it):
```python
async def stt(wav: bytes, lang: str | None = None) -> str | None
```
- Input: one utterance as WAV bytes (browser: 16 kHz mono PCM after the VAD cut; phone later: 8 kHz).
- `lang` is a hint ("de" | "fr" | "it" | "en") or None = auto-detect.
- Output: transcript text, or **None on any failure** (the caller then falls back; a call must never go silent).
- Must not raise. Must finish fast: the whole turn budget is ~1–2 s for speech.
- HTTP endpoint that calls it: `POST /api/stt?lang=de` with the WAV body → `{"text": ..., "provider": ...}`.

Deliver: `speech/src/stt_accent.py` exposing the same `async def stt(wav, lang=None) -> str | None`
plus `PROVIDER = "..."` (a human-readable label shown in the UI). Optional extras that the agent could use
if you provide them (return via a second function, keep `stt()` unchanged):
`async def stt_detail(wav, lang=None) -> dict | None` with `{"text", "lang", "dialect", "confidence", "numbers": [...], "words": [...]}`.

How to test end to end without touching main code: start the main server (another session may already run
it on 127.0.0.1:8077) and only CALL it, e.g. post your transcript to `/api/turn`
`{"text": ..., "session": "speech-test-1"}` and check the outcome. Never restart or kill that server.
