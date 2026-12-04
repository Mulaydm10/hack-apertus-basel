# Deploying on Vercel

The deployed bot is the same FastAPI app as the local one (`api/index.py` imports `src/voicebot/server.py`).

## Before the first deploy
1. Vercel project from the private GitHub repo (root = repo root). Framework preset: Other.
2. Storage -> Upstash for Redis (free) -> connect to the project. Vercel adds `KV_REST_API_URL` / `KV_REST_API_TOKEN`.
   Without them the bot still runs, but follow-ups and the advisor console can lose context between instances.
3. Environment variables (Production + Preview), from `.env.example`:
   `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_NAME`, `LLM_FAST_NAME`, `LLM_ROUTE_NAME`, optionally `CSCS_BASE_URL`/`CSCS_API_KEY`,
   `STT_URL` (+ `STT_TOKEN`) once the Whisper server is reachable. **Never set `VOICE_ALLOW_CLOUD` on Vercel.**

## What runs where
| Part | Where |
|---|---|
| Web page, router, calculator, guardrails, KB search (read-only SQLite) | Vercel function |
| Apertus 70B / 8B | Keera gateway (CSCS backup) |
| Conversation memory, handovers, advisor takeover | Upstash Redis |
| Speech-to-text (open-weights Whisper) | our own machine via tunnel, `STT_URL` |
| Speech out | browser speech engine (no cloud TTS at runtime) |

## STT contract (for the speech server)
`POST STT_URL` multipart: `file` = 16 kHz mono wav, `lang` (optional) -> `{"text": "..."}`; optional `Authorization: Bearer STT_TOKEN`.

## Checks
Locally: `.venv/bin/uvicorn voicebot.server:app --app-dir src --port 8077` then the same smoke test as after deploy:
`/api/status`, a calculation, a follow-up in the same session, `/api/precheck`, `/ops`.
Answers that need Apertus take 10-20 s; `maxDuration` is 300 s.
