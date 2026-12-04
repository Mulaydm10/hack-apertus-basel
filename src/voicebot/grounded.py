"""Grounded, cited answers: ported from Arch AI (Bern hackathon), archai/qa.py + archai/tools.py.

Arch AI lessons kept as-is: numbered sources, every claim cited with [n], numbers quoted exactly as written,
the model never calculates; a deterministic number check per cited sentence; a refusal/"not in sources" answer
becomes a fixed decline (no outside knowledge slips in); an uncited or ungrounded answer is rejected.
Added from archai/agent.py v4: one deterministic-critic feedback round (FEEDBACK_ROUNDS = 1) before rejecting.
"""
from __future__ import annotations

import re
import unicodedata

from . import llm

CITE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def _refs(t, n_hits):
    return sorted({int(x) for m in CITE.findall(t) for x in re.split(r"\s*[,;]\s*", m) if 0 < int(x) <= n_hits})


def _ascii(s):  # archai/qa.py
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()


# number words in the sources (FR/DE), so "Quarante-un" in a source grounds "41" in an answer
_NW = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
       "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20, "vingts": 20, "trente": 30,
       "quarante": 40, "cinquante": 50, "soixante": 60, "septante": 70, "huitante": 80, "octante": 80, "nonante": 90,
       "cent": 100, "cents": 100, "mille": 1000,
       "ein": 1, "eins": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9,
       "zehn": 10, "elf": 11, "zwolf": 12, "dreizehn": 13, "vierzehn": 14, "funfzehn": 15, "sechzehn": 16, "siebzehn": 17,
       "achtzehn": 18, "neunzehn": 19, "zwanzig": 20, "dreissig": 30, "dreizig": 30, "vierzig": 40, "funfzig": 50, "sechzig": 60,
       "siebzig": 70, "achtzig": 80, "neunzig": 90, "hundert": 100, "tausend": 1000,
       "zwey": 2, "drey": 3, "zwo": 2, "quarente": 40, "zehen": 10, "eilf": 11, "dreyssig": 30,
       "dreiig": 30, "dreyig": 30}  # 1799 spellings; "dreißig"/"dreyßig" lose the ß in _ascii
_NW_SURFACE = {**_NW, "fünf": 5, "zwölf": 12, "fünfzehn": 15, "fünfzig": 50, "dreißig": 30, "eilf": 11, "nonanté": 90, "septanté": 70, "huitanté": 80, "quarente": 40, "zwey": 2, "drey": 3, "zwo": 2, "dreyßig": 30, "zehen": 10}  # as written in the sources
_DE_COMPOUND = re.compile(r"(ein|zwei|drei|vier|funf|sechs|sieben|acht|neun)und(zwanzig|dreissig|vierzig|funfzig|sechzig|siebzig|achtzig|neunzig)")


def word_numbers(t):  # noqa: D401
    """Values of FR/DE number words and runs of them ("quarante six" 46, "deux cent soixante" 260, "einundvierzig" 41)."""
    t = _ascii(t)
    out = {str(_NW[m.group(1)] + _NW[m.group(2)]) for m in _DE_COMPOUND.finditer(t)}
    cur, total, run, prev = 0, 0, False, None
    for w in re.findall(r"[a-z]+", t) + [""]:
        v = _NW.get(w)
        if v is None:
            if w in ("et", "und") and run:  # "vingt et un", "vier und zwanzig"
                continue
            if run:
                out.add(str(total + cur))
            cur, total, run = 0, 0, False
            continue
        out.add(str(v)); run = True
        if v == 100:
            cur = (cur or 1) * 100
        elif v == 1000:
            total += (cur or 1) * 1000; cur = 0
        elif v == 20 and prev == "quatre":  # quatre-vingt(s) = 80, French only
            cur += 76
        else:
            cur += v
        prev = w
    return out


NO_INFO = re.compile(r"keine(rlei)? (angaben|informationen?|antwort)|enthalten nicht|enthalten keine|"
                     r"(quellen|sources) (nennen|erw[aä]hnen|sagen) (nichts|keine)|"
                     r"no information|do not contain|does not contain|"
                     r"none of the (provided |given )?(archival )?(sources|documents|passages)|no (relevant )?(source|passage)s? mention|"
                     r"aucune (information|des sources|source)|ne contiennent pas|ne mentionnent? pas|nessuna informazione", re.I)
CITE_RANGE = re.compile(r"\[\d+\]\s*(?:-|–|bis|to|à|au|a)\s*\[\d+\]", re.I)  # "[1] bis [6]": all sources as a block, not a citation
REFUSAL = re.compile(r"cannot (fulfil+|answer|help)|can't (answer|help)|not a meaningful|unable to answer|kann (die frage )?nicht|"
                     r"keine sinnvolle|je ne peux pas|ne peux pas répondre|pas une question", re.I)

PROMPT = """Answer the customer's question about Swiss basic health insurance using ONLY the numbered official
sources (Federal Office of Public Health BAG, verified facts). Cite every claim with [n].
If the sources do not contain the answer, say so. Answer in {lang_name}, in at most 5 short sentences that can be
spoken aloud on a phone call; plain words, no lists, no markdown.
Address the caller formally (German: Sie, never du; French: vous).
Answer only what was asked: leave out facts from the sources that do not answer this question.
Put the citation at the end of the sentence it supports, e.g. "... pro Tag [2]." Never use [n] as a word.
Quote numbers exactly as written; never calculate, split or infer numbers that are not in the sources.
Never recommend a deductible, an insurer or a plan; never give medical advice.

Sources:
{src}

Question: {q}"""
FEEDBACK = """

Your previous answer was rejected by the checker: {why}
Write the answer again following every rule above."""
LANG_NAME = {"de": "German (standard written German, Swiss spelling with ss)", "fr": "French", "en": "English",
             "it": "Italian"}
FEEDBACK_ROUNDS = 2
CRITIC = """You check an answer of a Swiss health insurance voice assistant against its numbered sources.
For each sentence decide: is it stated by the sources it cites, with the SAME strength (must / may / can / only if)?
Also: does the answer leave out a condition, exception or exemption in the sources that changes the answer to THIS
question (e.g. who is exempt, unless the doctor prescribes ..., only in the standard model)? Do not judge style.
Sources:
{src}
Question: {q}
Answer: {a}
Reply with JSON only: {{"faithful": true | false, "problems": ["short description of each wrong or overstated claim"],
"missing": ["condition or exemption the answer must add, or nothing"]}}"""
NUM = re.compile(r"\d+(?:[.,]\d+)?(?:/\d+)?")
SENT = re.compile(r"\n+|(?<=[.!?;])\s+(?=[A-ZÄÖÜÉÈÀ\[(])")
SRC_CHARS = 1100  # what the model sees of each source; numbers are checked against exactly this


def _nums(t):
    t = re.sub(r"(?<=\d)['’](?=\d{3})", "", t or "")  # 1'000 -> 1000
    return {n.replace(",", ".") for n in NUM.findall(t)}


def check_numbers(a, hits, q, extra=()):
    """Deterministic grounding of numbers: every number written in digits in a sentence must occur in the sources that
    sentence cites (text as shown to the model + its citation, digits or FR/DE number words), or in the question.
    Uncited sentences are checked against all sources. Numbers the answer itself writes as words are not checked.
    `extra` is for digits the caller has audited itself: only the deterministic pupil total uses it, and only together
    with the per-school values it is summed from (see aggregate_pupils). The model's own text is never checked with it."""
    seen = [_nums(f"{h['cite']} {h['text'][:SRC_CHARS]}") | word_numbers(h["text"][:SRC_CHARS]) for h in hits]
    allowed_q, every = _nums(q) | set(extra), set().union(*seen) if seen else set()
    fails = []
    for seg in filter(None, (x.strip() for x in SENT.split(a))):
        refs = _refs(seg, len(hits))
        pool = set().union(*(seen[n - 1] for n in refs)) if refs else every
        for n in _nums(CITE.sub(" ", seg)) - allowed_q - pool:
            fails.append({"number": n, "cited": refs, "sentence": seg[:200]})
    return fails


def cited_answer(q: str, hits: list[dict], lang: str) -> dict:
    """hits: [{"cite": url, "text": ...}]. Returns answer_source "apertus" | "declined" | "rejected" | "no_model"."""
    if not llm.configured() or not hits:
        return {"answer_source": "no_model"}
    src = "\n".join(f"[{i + 1}] ({h['cite']}) {h['text'][:SRC_CHARS]}" for i, h in enumerate(hits))
    prompt = PROMPT.format(src=src, q=q, lang_name=LANG_NAME.get(lang, "German"))
    rounds, extra = [], ""
    for rnd in range(1 + FEEDBACK_ROUNDS):
        a, meta = llm.chat_text(prompt + extra, max_tokens=400, logprobs=True)
        if not a:
            rounds.append({"error": meta.get("errors")}); break
        cited = _refs(a, len(hits))
        specific = _refs(CITE_RANGE.sub(" ", a), len(hits))
        fails = check_numbers(a, hits, q)
        refuses = bool(NO_INFO.search(a) or REFUSAL.search(a)) and len(specific) < 2
        rounds.append({"answer": a, "cited": cited, "number_fails": fails, "refuses": refuses,
                       "tok": meta.get("token_confidence"), "seconds": meta.get("seconds")})
        if specific and not refuses and not fails and rnd < FEEDBACK_ROUNDS:
            crit, _ = llm.chat_json(CRITIC.format(src=src, q=q, a=a), max_tokens=300)
            rounds[-1]["critic"] = crit
            probs = [str(x) for x in ((crit or {}).get("problems") or []) + ((crit or {}).get("missing") or [])
                     if str(x).strip() and str(x).strip().lower() not in ("nothing", "none", "-")]
            if isinstance(crit, dict) and crit.get("faithful") is False and probs:
                extra = FEEDBACK.format(why="a fact checker found: " + "; ".join(probs)[:700])
                continue
        if specific and not refuses and not fails:
            return {"answer_source": "apertus", "answer": a, "spoken": re.sub(r"\s+([.,;:!?])", r"\1", CITE.sub("", a)).strip(),
                    "cited": cited, "rounds": rounds, "model": llm.MODEL}
        if refuses and not fails:
            return {"answer_source": "declined", "model_text": a, "rounds": rounds}
        why = ("these numbers are not in the source the sentence cites: " +
               ", ".join(f"{f['number']} (cited {f['cited']})" for f in fails)) if fails else \
              "it does not cite the numbered sources with [n]"
        extra = FEEDBACK.format(why=why)
    return {"answer_source": "rejected", "rounds": rounds}
