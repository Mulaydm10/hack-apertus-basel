# Ideas to evaluate (measure each; keep what wins)

1. **Normalisation layer after any ASR** (cheap, big win): dialect number words → digits ("drühundert" → 300,
   "tuusig" → 1000, "zwöiehalb tuusig" → 2500, "septante" → 70), "Franke"/"Stutz" → Franken,
   Swiss thousands separators (1'000, 1’000, 1.000 → 1000). Never change a number's value.
2. **Domain keyword boosting / prompting**: Scribe and Whisper-style models accept context/keyterms; feed
   Franchise, Selbstbehalt, Kostenbeteiligung, Prämie, Rechnung, CSS, myCSS, Versichertennummer.
3. **Language/dialect ID first** (de-CH vs fr-CH vs it-CH), then a per-language setting.
4. **Self-correction handling**: "300, nei, 500 Franke" → keep the corrected value; flag uncertainty.
5. **Confidence + re-ask**: if numbers are low-confidence, the agent can ask "Habe ich richtig verstanden: 1'000 Franken?"
   (expose `numbers` + `confidence` in `stt_detail`).
6. **Sovereign candidates (ask before downloading anything):** Swiss-German fine-tuned Whisper models,
   Swiss-hosted ASR APIs. Compare against the ElevenLabs baseline on the same 10 files + your augmented set.
7. **Robustness set:** make a harder copy of the 10 recordings (8 kHz phone band, noise, speed 0.9/1.1) with
   ffmpeg/sox if installed, to test what live calls will sound like. Put it in `speech/eval/augmented/`.

Score per file: word error rate vs the official standard-German question (dialect makes WER inflated, so
also report) **number accuracy** (all numbers correct?) and **intent kept** (does `/api/turn` give the
expected outcome?). Numbers and intent matter most.
