# Technical report: Grüezi, CSS (Team No Idea)

- **Challenge partner:** CSS · **Challenge:** Voicebot for Swiss Health Insurance Customers · **Event:** Hack Apertus Basel, 4–5 December 2026
- **Team:** Team No Idea: Dhruv (Mulaydm10)
- **Demo video:** <https://youtu.be/3BGeTppFWb0>
- **Live:** <https://hack-apertus-basel.vercel.app> (`/phone`, `/site`, `/call`, `/calls`) · **Code:** <https://github.com/Mulaydm10/hack-apertus-basel>

## 1. Summary and goals

Many people only learn how Franchise, Selbstbehalt and the annual cap work when the first bill arrives. We built a voice assistant that takes questions in Swiss German (also French, Italian, English), answers in text and speech with BAG and css.ch sources, calculates a bill split in code, asks back when information is missing, never recommends a deductible or insurer, and hands over to a human advisor.

**Design rule: Apertus understands and words; code decides.** Money, deadlines, safety routing and the "is this sentence in the source?" check are deterministic.

**Headline results:** official speech set 10/10 intent and 10/10 numbers (word error rate 0.157); on 10 BAG questions the full system had all required facts in 9, Apertus 70B alone in 1; 0 personal-data leaks in 79 simulated task conversations. These are small test sets, partly used for tuning (section 8).

## 2. Constraints and context (arc42 §2–3)

- Runtime AI: only Apertus v1.5 and open-weights models. Cloud speech used early in development (ElevenLabs) is disabled unless a developer sets `VOICE_ALLOW_CLOUD=1`. **One exception remains in browser code, see section 7.**
- Public and synthetic data only; no CSS system is connected. The customer "Lea" and her bill in the app are demo data.
- Users: customers (phone app, browser call, phone line, form overlay) and CSS advisors (`/ops` takeover, `/calls` transcripts).

## 3. Architecture (arc42 §4–7)

![Components and data flow](docs/architecture.svg)

### 3.1 One turn

1. **Hear.** Audio (16 kHz) goes to our speech server: language ID, Swiss German transcription, number normalisation, filters for Whisper repetition and hallucination. A detector on the same encoder scores "Bernese or not".
2. **Screen.** Regex guardrails run before any model sees the text: emergency (answer: call 144; self-harm wording adds the crisis line 143), personal data, medical question, request for a human, recommendation request.
3. **Route.** Code reads slots (bill amount, deductible, amount already used). Apertus is asked when rules cannot decide intent or task.
4. **Act.** Calculation → `calculator.py`. Self-service wish (franchise change, move, accident, cancellation and 8 more) → task agent: Apertus extracts values, code validates them and computes deadlines. It never asks for customer number, birth date, IBAN or street, and never submits.
5. **Answer a question.** Verified facts and retrieved BAG/css.ch passages go to Apertus as numbered sources. The draft must cite them. Code rejects numbers not found in the cited source; a critic call and the **evidence gate** run in parallel: Apertus 8B copies the supporting passage for each sentence, and the sentence is kept only if code finds that passage in a retrieved source. Too little left → verified fact, "I don't know" plus next step, or handover.
6. **Speak.** The text is optionally rewritten into Züri-, Bärn-, Luzärn- or Baseldytsch by Apertus 70B (a number lock rejects chunks whose numbers changed) and synthesised with a Piper voice.

**Outcomes per turn:** answer, calculate, clarify, recommendation (factors and next step, no choice), task, handover, refuse.

### 3.2 Deployment and target architecture

**Target: c) sovereign Swiss cloud; a) on-premise is possible with the same code.** The server is one FastAPI app; speech models and the SQLite knowledge base are local files; the model endpoint is three environment variables (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_NAME`), so it can point to Phoeniqs/CSCS or to self-hosted Apertus weights. Air-gapped (b) is **not** claimed and not tested.

The hackathon demo is a prototype deployment and is **not** yet that target:

| Runtime dependency (demo) | Data it receives | Target replacement |
|---|---|---|
| Apertus via Keera gateway (Swiss-hosted per team notes); CSCS as backup setting | transcript text, source passages | Apertus on Phoeniqs/CSCS or own GPUs |
| Team Mac (Apple M4): speech models and speech server, reached by Tailscale Funnel | call audio, answer text | GPU/CPU host in Switzerland |
| Vercel: web front end and the text agent | typed text, transcripts, session state | same FastAPI app on a Swiss host |
| Upstash Redis (via Vercel): session memory, 6 h expiry | conversation state, handovers | Redis in the same Swiss environment |
| Vonage: carries the phone call only | phone number, call audio | the insurer's own telephony |
| css.ch / bag.admin.ch live page read | page requests | unchanged, or indexed copy only |

Build time only (never at runtime): Claude Code (code and documents), ElevenLabs (early speech baseline), GLM on CSCS (plays the caller in simulated tests), a Hugging Face GPU job for dialect-classifier experiments.

## 4. Models: version, role, licence (rule 6)

| Model / component | Version | Role at runtime | Licence | Relevant limitation |
|---|---|---|---|---|
| Apertus v1.5 70B | `apertus-v1-5-70b` ([swiss-ai](https://huggingface.co/swiss-ai/Apertus-v1.5-70B)) | answer drafting, critic, intent/task routing, value extraction, dialect rewrite | Apache-2.0 | slow for voice; output varies between runs; mixes dialects |
| Apertus v1.5 8B | `apertus-v1-5-8b` ([swiss-ai](https://huggingface.co/swiss-ai/Apertus-v1.5-8B)) | choosing source pages, copying evidence, form guide in the extension | Apache-2.0 | used only where code checks the result or the user acts |
| Flix-AI `flix-swissgerman-full` | Whisper large-v3 fine-tune, converted by us to MLX 8-bit | speech-to-text | Apache-2.0 | German output for Swiss German; weaker in noise |
| Bern dialect detector | our linear heads on Flix encoder layer 24 (`dialect_bern.npz`, `dialect_bern_hall.npz`) | switch to Bärndütsch | trained on ASGDTS (MIT) | misses speakers; some false switches |
| SwissDial Piper voices | `de_CH-swissdial_{zh,be,lu,bs}-medium` (`d41k4n/piper-swissdial`) | dialect speech output | **CC-BY-NC-4.0** | non-commercial; one synthetic speaker per dialect |
| Thorsten Piper voice | `de_DE-thorsten-medium` (`rhasspy/piper-voices`) | Standard German speech output | CC0 | German only |
| Libraries | piper-tts 1.9.0 (**GPL-3.0-or-later**), mlx-whisper 0.4.3 (MIT), torch 2.15.0, FastAPI (0.118.0 on Vercel, MIT), httpx, BeautifulSoup, lxml | runtime | as stated / permissive | GPL applies to distributing the speech server |

We did not fine-tune Apertus. We tested Apertus v1.5 audio input as a recogniser (EXP-S003): French was good, Swiss German intent reached at most 6/10, so we use a dedicated open-weights recogniser. `Flurin17/whisper-large-v3-turbo-swiss-german` was faster but heard "300" as "3,5" and was rejected.

## 5. Data and sources

| Data | Use | Licence / terms | Notes |
|---|---|---|---|
| BAG pages, bag.admin.ch (169 pages, DE/EN) | knowledge base, cited quotes | public authority web pages; no open licence recorded by us | fetched 4 Dec 2026 |
| css.ch pages (285) | procedures, contacts, forms | © CSS; public pages, robots.txt respected | used for the partner's challenge; reuse needs CSS consent |
| Organiser test set (10 recordings, synthetic bill) | evaluation, demo | organiser terms | also used for tuning |
| ASGDTS (Swiss German dialect speech) | train and validate dialect heads | MIT | speaker-grouped splits; not committed |
| SwissDial v1.1 (ETH Zürich) | source of the Piper voices (third party) | CC-BY-NC-4.0 | |

In total the index holds 454 pages in 3,908 sections. No CSS-internal or real customer data was used. Test callers were team members or testers speaking to a prototype; logs keep text, not audio, and long numbers and birth dates are redacted.

## 6. Safety, privacy and uncertainty (arc42 §8)

| Risk | Measure |
|---|---|
| Invented facts | answers only from numbered sources; number check; evidence gate; fixed decline plus next step when unsupported |
| Wrong money amounts | only the calculator produces them (adult cap CHF 700, child CHF 350, 10 % co-payment); assumptions are stated; unit tests |
| Proposal presented as law | sources that are drafts must be answered as "not yet in force" |
| Missing or uncertain input | one targeted clarifying question; impossible franchise values are asked again; garbled audio leads to clarify or handover |
| Recommendation or medical advice | blocked by rules; explains trade-offs and points to priminfo, an advisor or a doctor |
| Emergency | rule-based 144 reply in German, Swiss German, French, Italian, English, before anything else |
| Personal data | never requested; identifiers refused and redacted from replies and logs; the customer types them into the real form |
| Over-trust | the assistant states it is an AI giving general information; sources are shown |
| Limits of automation | handover with summary to the `/ops` console; advisor can take over and reply; phone number as fallback |
| Browser extension | identity fields are never read or filled; suggestions only from what the caller said; the customer presses send |

Regex guardrails are predictable but not complete: unusual phrasing can pass them. The evidence gate shows that a passage exists, not that it fully answers the question; conditions and exceptions can still be missed.

## 7. Known limitations and risks (arc42 §11)

- **Latency.** Researched answers take roughly 6–15 s (median 11.7 s in the BAG-10 run), more on the phone. Rule and calculator turns are much faster. A short filler line covers the wait. This is the biggest usability gap.
- **Browser speech services.** The phone web app starts the browser's own speech recognition beside our recording, as caption and fallback; the extension's voice commands use only it; the browser voice is the speech fallback. Depending on the browser, these send audio or text to the browser vendor's cloud. This does not meet the sovereign target and must be removed before any real use. The browser call page and the phone line use our own recognition.
- **Dialect detection favours precision and misses callers.** In simulated 6-turn calls with hall noise: Bernese detected by turn 3/4/6 in 65/74/87 %, false switches 9.0 % (EXP-S028). We later added an immediate switch on one very confident turn (p ≥ 0.9); its false-switch rate was not re-measured. In one live test a Bernese speaker was switched only at turn 9. The caller can choose the dialect.
- **Typed dialect.** Routing rules mostly expect the Standard German text our recogniser writes. In a spot check on 5 Dec, three typed Züritüütsch-style sentences were answered generically: a bill calculation was not calculated, a request to look up a past treatment was not handed over, and a "which Franchise should I take" question was not classed as a recommendation request (no choice was recommended). The Standard German versions behaved as designed.
- **Dialect output.** Bern voice approved by one native listener; Luzern and Basel not native-checked; the rewrite sometimes mixes Zürich forms or du/Dir, and occasionally drifts in meaning.
- **Languages.** No French or Italian Piper voice: the phone line has no French voice; the app uses the browser voice.
- **Scope.** Simplified adult/child outpatient cost sharing; hospital contribution and special rates are explained from sources, not calculated.
- **Availability.** Swiss German speech depends on the team Mac being online.
- **Licences.** CC-BY-NC voices and css.ch content rule out commercial use as is.

## 8. Evaluation (arc42 §10)

| Test | Result | Reading |
|---|---|---|
| Official 10 recordings through `/api/stt` (5 Dec) | intent 10/10, numbers 10/10, WER 0.157, median STT 2.2 s | tuned on these files |
| Same recogniser, 8 kHz phone band + noise (EXP-S012) | intent 8/10, numbers 9/10 | noise is the weak spot |
| Voice end-to-end stress: clean, 8 kHz, noise, slow, fast (team log, commit `f34e999`) | 58/60 turns; 7/7 dialect calls | |
| Held-out Q&A, 3 sets of 15 (latest runs) | 13, 14, 13 of 15 | blind first runs were 13/15, 8/15, 12/15; fixed afterwards, so no longer blind |
| Hard multi-turn / out-of-bounds | 9/10 · 9/10 | |
| BAG-10, all required facts present | system 9/10 · rules only 6/10 · Apertus 70B alone 1/10 | gold source cited: 10/10 vs 0/10 |
| Task agent, simulated callers (GLM, build-time) | 34/40; 30/39 on a harder variant | 0 personal-data leaks |
| Unit tests (`pytest`) | 16 passed | calculator, tasks, case file |
| First real Bernese caller, phone line, 5 Dec (6 min) | two calls; his voice review: about 75 % understood, dialect "80 % good, 20 % awkward"; too fast (numbers, phone number), dates read as digits, "2500" not accepted, task loop on "are you there?", misrouted why-question | all fixed and live the same day (commits `ed6852c`, `4780532`): slower voice, phone numbers with pauses, dates as words in 4 languages, repeat = confirm, presence/goodbye/why in 4 languages. Open: Bernese melody of the voice model, phone latency. Not yet re-tested with him |

**Test criteria:** V1 understanding (speech rows); V2 relevance (held-out Q&A); V3 citation (numbered BAG/css.ch sources, BAG-10); V4 clarifying question and V5 no recommendation (official cases, guardrails); V6 no invented answer but a next step (evidence gate, out-of-bounds set).

## 9. Value, cost and scalability

- **Value (hypothesis, not yet validated with customers):** a first-time bill explained aloud, with the calculation and the official source; forms prepared field by field; advisors receive a summary instead of starting from zero.
- **Cost drivers:** Apertus tokens (several calls per researched answer: routing, draft, critic, one evidence call per sentence) and speech compute. Emergencies, refusals and calculations are decided in code. Speech runs on one consumer Mac in the demo. We have **not** measured cost per call or load on a production-like host.
- **Scaling path:** stateless web tier with Redis sessions; speech workers on GPUs; Apertus on a Swiss inference service. A new topic needs indexed public pages and, for rules the bot states without a model, verified facts.
- **CSS integration (design only):** the app and extension sit where a myCSS chat widget would; `POST /api/turn` returns text, outcome, sources, calculation and handover as JSON. Customer-specific data would need authentication and consent.

## 10. Next four weeks

Streaming speech-to-text and text-to-speech and fewer sequential model calls (goal: answers under 3 s, not yet shown); a Swiss GPU host instead of the team Mac and Vercel; remove browser speech services; native-speaker review of dialects; commercially usable voices; French and Italian voices; wider tests with consented callers; with CSS, a consented hand-off into customer systems.

## 11. Reproducibility

```sh
uv sync
cp .env.example .env     # add LLM_BASE_URL, LLM_API_KEY, LLM_NAME
uv run pytest -q
uv run uvicorn voicebot.server:app --app-dir src --port 8077   # open http://localhost:8077/phone
uv run python evals/run_heldout.py   # likewise run_heldout2/3, run_hard, run_oob, run_bag10
```

Local Swiss German speech needs the weights in `speech/models/` (see `speech/README.md`; Apple Silicon for MLX, PyTorch fallback). Speech scores: `speech/eval/score.py`. Environment variables: `LLM_NAME`, `LLM_BASE_URL`, `LLM_API_KEY`; optional `LLM_FAST_NAME`, `LLM_ROUTE_NAME`. Code state: commit `ed6852c`. Apertus results vary between runs. Experiment history: `speech/experiments/LOG.md`, `git log`; decisions: `design/decisions/`.

## License

Code: Apache-2.0 (`LICENSE`). This report: Creative Commons Attribution 4.0 (CC-BY-4.0). Third-party models, voices and content keep their own licences (sections 4 and 5).

## References

1. Apertus v1.5, swiss-ai: <https://huggingface.co/swiss-ai/Apertus-v1.5-70B>, <https://huggingface.co/swiss-ai/Apertus-v1.5-8B>
2. Flix-AI Swiss German Whisper: <https://huggingface.co/Flix-AI/flix-swissgerman-full>
3. SwissDial Piper voices: <https://huggingface.co/d41k4n/piper-swissdial>; Piper voices: <https://huggingface.co/rhasspy/piper-voices>
4. Federal Office of Public Health: <https://www.bag.admin.ch>; CSS: <https://www.css.ch>
5. Challenge description: `challenge_description.md` in the repository.
