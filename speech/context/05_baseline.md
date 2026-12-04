# Baseline: ElevenLabs Scribe v1 (cloud, temporary)

Measured 2026-12-04 on the 10 official recordings through the running server (`/api/stt` → `/api/turn`).
- **Meaning kept: 10/10** (every transcript leads the agent to the expected outcome; all numbers correct).
- STT latency per utterance: min 0.9s, median 1.6s, max 2.6s.
- Scribe keeps dialect spelling ("Mini Franchise han i ja scho ereckt"), which the router handles.
- **Non-determinism seen:** the same file (05, Bern) came back once as "ereckt" and once as "ereicht".
  Runs vary; always evaluate over ≥2 runs.
- Weak spots to target: it's a cloud service (sovereignty), and it hasn't been tested on phone-band audio,
  noise, other cantons, or dialect numbers ("drühundert", "tuusig").

Raw results: `elevenlabs_baseline.json` (this folder). Your eval must reproduce this baseline first.
