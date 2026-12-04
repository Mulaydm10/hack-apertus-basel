# The project in one page

**Event:** Hack Apertus Basel, FHNW Dreispitz, 4–5 Dec 2026. Submission Sat 5 Dec 14:30; pitches 15:00–17:00; finals 17:30.
**Case (CSS):** a voicebot for Swiss health insurance customers that answers questions on deductible
(Franchise), retention fee (Selbstbehalt), bills, etc., cites official sources, never recommends a deductible,
never invents, and hands over to a human when needed. Live demo = 5–6 real voice calls in dialect.

**Call path (main system, `src/voicebot/`, NOT yours to edit):**
```
caller audio ──► /api/stt (voice.stt)  ──► /api/turn (agent: guardrails → router → knowledge graph
   (browser mic, energy VAD,                BAG+CSS → Apertus 70B grounded answer → checks) ──► /api/tts ──► caller
    utterance as WAV)                       + human handover console (/ops)
```
- Brain: Apertus v1.5 70B via the Keera gateway (Swiss-hosted). Knowledge: 454 pages from bag.admin.ch + css.ch.
- **Your part is the first box:** turning dialect audio into text the agent understands.
- Speech is currently ElevenLabs Scribe (cloud, temporary). The jury scores **sovereign deployment**, so an
  accent-robust recogniser that can run in Switzerland / on-prem is worth points, as long as accuracy holds.

**What the agent needs from the transcript:** the meaning and, critically, the **numbers** (300 Franken,
1'000 Franken, 10 Prozent, 200 Franken) and key terms (Franchise, Selbstbehalt, Rechnung, Versichertennummer).
A dialect word transcribed as dialect is fine (the router knows "ereckt", "ufbruucht", "nümme"); a wrong
number is a wrong answer.
