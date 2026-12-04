> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Vision

## What we are building
A voice-input assistant that takes a spoken question (Swiss German first, French as a second
language) about Franchise, Selbstbehalt, the annual cap or a sample bill, and answers in text with
public sources. It asks when unsure, declines to recommend, and hands over to an advisor.
Design stance: **the LLM routes and explains; deterministic code calculates; rules guard.**

## For whom
Young customers meeting their first medical bill, or customers returning after a long time without
treatment (`challenge_description.md`). The deck's persona is Lea, 18, with questions at 9 pm.

## The problem, in the partner's words
> "Customers (especially young customers) may struggle to find and understand relevant insurance
> information, especially when they do not know the terminology."

The partner calls the value of spoken dialogue "a hypothesis to validate, not an established finding".

## Why it is not already solved
TODO(Dhruv): our differentiator against myCSS, phone support, web FAQs and generic chatbots (Q-0001).
Do not fill this with unverified claims; evidence goes in `research/prior_art.md`.

## What "working" looks like at demo time
1. A spoken question is transcribed and shown on screen.
2. The sample-bill question gets a correct, step-by-step, sourced answer.
3. "Which deductible should I choose?" gets factors and a next step, no recommendation.
4. An ambiguous question gets one targeted clarifying question.
5. A personal-data or out-of-scope question gets a friendly handover.
6. At least one Swiss German and one French call work live.

## Non-goals
- No personal advice, no deductible or insurer recommendation, no medical advice.
- No access to real accounts, bills, insured numbers or production CSS systems.
- No binding coverage decisions. No topics beyond the selected ones.
- No myCSS integration beyond a paper interface sketch unless everything above works.
- Voice output is a stretch goal (Q-0010).
