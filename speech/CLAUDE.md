# Speech workstream: accent-robust Swiss speech recognition

You are working on ONE part of the Hack Apertus Basel project (team "No Idea", CSS case: voicebot for
Swiss health insurance customers): **speech recognition that copes with Swiss accents and dialects**
(Basel, Bern, Wallis, Innerschweiz Swiss German, plus French; Italian later).

## Hard rules
1. **Work only inside this folder** (`~/Dhruv/hack-apertus-basel/speech/`). Create, edit and delete files only here.
   Everything outside `speech/` is read-only to you: read it for context, never change it. The main voicebot
   is being changed in parallel by another session; touching its files breaks that work.
2. **Merge later, not now.** Do not wire anything into `src/voicebot/`. Deliver a drop-in module in
   `speech/src/` that honours the interface in `context/03_interface.md`. Dhruv merges it.
3. **Git:** commit only paths under `speech/` (`git add speech/`, never `git add -A` or `.`). Do not push,
   do not switch branches, do not rebase, do not touch `main` history. Tell Dhruv when something is ready.
4. **Python:** use the project venv: `../.venv/bin/python`. Do not install packages without asking Dhruv
   first. If one is approved: `cd ~/Dhruv/hack-apertus-basel && uv add <pkg>` (never pip, never a new venv).
5. **No model downloads without explicit approval** (no Whisper/HF weights, no MLX models). Ask first,
   with the model name and size.
6. **Do not use or mention Laya** in code or docs for now.
7. **Secrets:** ElevenLabs key is in `~/.config/elevenlabs/api_key` (or env `ELEVENLABS_API_KEY`); the Apertus
   key is in `../.env`. Read them at runtime only; never print, copy or commit them.
8. **Never edit `../data/`** (the organisers' test set) or `../challenge_description.md`.
9. Measure, don't guess: every change to the recogniser is scored with `speech/eval/` on the 10 official
   recordings before it is called better. Log each experiment in `speech/experiments/LOG.md`
   (date, what changed, numbers, verdict).

## Start here
Read `context/` in order: **00_RULES_READ_FIRST.md** (organiser runtime rules: open-weights STT required), 01_project.md, 02_requirements.md, 03_interface.md, 04_test_set.md,
05_baseline.md, 06_ideas.md.

## Deadline
Submission Sat 5 Dec 2026 14:30 CET. A working, measured improvement beats an ambitious unfinished one.
