# READ FIRST: organiser rules from Discord #css (4 Dec 2026) — these override earlier context

1. **Runtime rule (Lisa, CSS, 11:16):** "At runtime, the solution may use only Apertus and, for supporting tasks,
   other open-weights models (for example embeddings, OCR, speech-to-text or reranking). Open-weights means the
   weights are publicly downloadable and can be self-hosted. Closed models and proprietary AI APIs are not allowed
   at runtime." During development any tools/models may be used.
   → **ElevenLabs Scribe is NOT allowed as the runtime recogniser.** Your deliverable `stt_accent.py` must run an
     **open-weights** speech-to-text model (e.g. Whisper family / Swiss-German fine-tunes), self-hostable.
     ElevenLabs stays only as a dev-time baseline and for generating training/eval data.
   → Model downloads still need Dhruv's OK first (name, source, size).
2. **Voice output optional (Lisa, 11:34):** the bot may answer voice questions by text. Answering in the
   caller's own dialect (Wallis → Wallis, not Bernese, not High German) is "Max Pro". ElevenLabs TTS is not
   sovereign: if used, the pitch must recommend how CSS gets there sovereignly.
3. **Synthetic data:** CSS explicitly suggests ElevenLabs to generate more synthetic voice examples (dev-time).
4. A direct CSCS inference key for faster Apertus may come (main session handles it).

So the plan in 07_plan.md becomes the main path: open-weights Whisper (+ normalisation + optional dialect ID),
evaluated against the ElevenLabs baseline on the official recordings, synthetic ElevenLabs data for training/eval.
