# Plan agreed with Dhruv (from his design discussion), with guardrails for this session

## What we covered
1. **How big models handle accents.** Mostly through scale and diversity: huge weakly-labelled datasets
   (Whisper has about 680k hours), self-supervised pretraining, strong language-model context, augmentation and
   targeted fine-tuning. Swiss German is harder because it has no standard spelling, so most systems output
   Standard German text.
2. **Two-stage idea.** Don't train a speech-to-text model from scratch. Use a small model for **which dialect**
   (a classifier on a pretrained encoder), a pretrained Whisper for **what was said**, an LLM to clean or translate
   the text, and off-the-shelf TTS if speech output is needed.
3. **Synthetic data with ElevenLabs.** Valid idea, but generic TTS likely can't produce real dialects, it needs
   dialect text as input, and a million clips is overkill and expensive.
4. **The few real samples per dialect.** Too few to train on directly. Use them as a held-out test set,
   voice-clone seeds, dialect-text examples for an LLM, and for few-shot dialect ID. Ask the organisers whether
   public datasets such as STT4SG-350 are allowed. (Lausanne → probably Lucerne.)
5. **Final plan:** real clips → clone voices → LLM-generated dialect text → TTS → augmentation → fine-tune
   Whisper-tiny/base → evaluate on held-out real clips. Run a **200-clip pilot first**, then scale to 10–50k
   only if it helps. **Fallback:** few-shot dialect classifier + pretrained Whisper (+ the normalisation layer
   from 06_ideas.md).

## Guardrails for executing it (this session)
- **Held-out means held-out.** The 10 official recordings in `../data/` are the jury's test set and our only
  real evaluation. Never train or fine-tune on them, never tune prompts against them one file at a time. If you
  use them as clone seeds or dialect-text examples, say so in LOG.md and report scores on synthetic-free
  splits, so numbers stay honest.
- **Consent before cloning.** The recordings are real people's voices (speakers B., L., P., A., J.). Cloning
  them needs their/organisers' permission: ask Dhruv to confirm it is allowed before any voice-clone call.
  Until then use ElevenLabs stock voices for synthetic speech.
- **Ask before downloading** any model (Whisper tiny/base, dialect classifiers) or dataset (STT4SG-350,
  SwissDial): give name, source, size. Same for anything that costs ElevenLabs credits at scale
  (the 200-clip pilot is OK to propose with an estimate first).
- **Time-box:** deadline is Sat 14:30. Order of work: (1) eval harness + baseline, (2) normalisation layer,
  (3) pilot synthetic set + augmentation, (4) fine-tune only if 1–3 leave a measurable gap.
- Everything lives in `speech/` (data in `speech/data_synth/`, gitignored if large: add a `speech/.gitignore`).
