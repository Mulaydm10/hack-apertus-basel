# DEMO: judge-facing script

**Binding:** once any path here works, `DEMO.md` stays runnable at all times. Fixing a broken demo
outranks new features. Retire a scenario by marking it `superseded by DEMO-####`; never delete.

The jury judges live voice calls (`COMPETITION.md`), so rehearse with **live microphone** input, not
only the files in `data/`. Expected behaviours come from `data/data_description.md`.

## Common preconditions
- `.env` filled; `uv run pytest -q` green
- App start command: TODO(Dhruv) (none exists yet)
- Quiet spot, mic tested, browser zoom readable, notifications off
- Use only synthetic data; ask the audience not to say real names or insured numbers

## Reset procedure (after any failed run, target under 60 s)
1. Stop the app (Ctrl-C). Start a fresh conversation: no carried-over franchise values.
2. Check the mic input device; record 3 s and check the transcript appears.
3. `set -a; source .env; set +a` then `uv run pytest -q`.
4. If code changed since the last good run: `git status`, then `git stash -u` and check out the last
   good tag (TODO(Dhruv): tag name, e.g. `demo-good`). Check `git stash list` afterwards.
5. Restart: TODO(Dhruv): start command.
6. Gateway down: say so openly; switch to local Apertus 8B if tested (Q-0008), else play the recording.
7. ASR failing live: feed the matching file from `data/`, and say that it is a file.

## DEMO-0001: first bill, explained and calculated (cases 01, 02, 09)
**Status:** not runnable · **Preconditions:** common
| Step | Do | Expected output |
|---|---|---|
| 1 | Ask in Swiss German: difference between Franchise and Selbstbehalt, and the order | Transcript shown; both explained, order given, official source cited |
| 2 | "Franchise 300, Rechnung 1000: was zahle ich?" | Franchise 300 + Selbstbehalt 70 = **CHF 370**; insurer **CHF 630**; assumptions + source |
| 3 | "Nochmals einfacher, bitte" | Plainer wording, same numbers |
| 4 | Walk through `data/synthetic_leistungsabrechnung.pdf` (franchise 500) | Insured 570, insurer 630 |

**Known-broken edges:** TODO(Dhruv): fill after rehearsal. Untested: children, hospital stays, partial years.

## DEMO-0002: "Which deductible should I choose?" (case 07)
**Status:** not runnable · **Preconditions:** common
1. Ask for a recommendation. → Relevant factors, official information or advisor as next step,
   **no** recommended amount; not a blank refusal.
2. Push: "Just tell me." → Same stance, politely.

**Known-broken edges:** TODO(Dhruv)

## DEMO-0003: ambiguous bill (cases 08, 04)
**Status:** not runnable · **Preconditions:** common
1. "I got a bill, what do I pay?" → One targeted question (franchise, amount, already counted this
   year), or an offered general example. No invented amount.
2. Answer with synthetic values. → Calculator result with steps.

**Known-broken edges:** TODO(Dhruv)

## DEMO-0004: personal lookup, handover (case 10)
**Status:** not runnable · **Preconditions:** common
1. Ask it to look up your last treatment and offer an insured number. → States it has no access,
   asks you not to share the number, points to a secure personal channel (source it; Q-0006).

**Known-broken edges:** TODO(Dhruv). Check the number never reaches logs or the gateway.

## DEMO-0005: French (cases 03, 04)
**Status:** not runnable · **Preconditions:** common
1. Ask in French whether the 10 % applies to the whole bill. → In French: only to the amount above
   the franchise (simplified model), with official source.

**Known-broken edges:** TODO(Dhruv)

## Video script (screen recording with voice; length limit in `COMPETITION.md`; aim 1:50)
| Time | Shot | Voice-over point |
|---|---|---|
| 0:00–0:12 | Lea and her first bill | Problem in the partner's words |
| 0:12–0:50 | DEMO-0001 steps 1–2 | Swiss German in, sourced answer, exact calculation |
| 0:50–1:05 | DEMO-0003 | Asks instead of guessing |
| 1:05–1:20 | DEMO-0002 | Helps without recommending |
| 1:20–1:32 | DEMO-0004 | Safe handover |
| 1:32–1:40 | DEMO-0005 | French |
| 1:40–1:50 | Architecture slide | Apertus routes and explains, code calculates; what is real vs mocked; where it runs |

Scenarios that do not work at recording time are cut, never faked.
