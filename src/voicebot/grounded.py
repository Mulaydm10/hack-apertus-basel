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

PROMPT = """Answer the customer's question about Swiss basic health insurance using ONLY the numbered sources:
verified facts and pages of the Federal Office of Public Health (BAG: the law) and of the insurer CSS (CSS: its
products, procedures and contacts). For legal rules follow BAG; for how to do something at CSS follow CSS.
Statements on CSS pages about which deductible "makes sense" are not a recommendation for this caller: never
turn them into one. Cite every claim with [n].
If the sources do not contain the answer, say so. Answer in {lang_name}, in at most 5 short sentences that can be
spoken aloud on a phone call; plain words, no lists, no markdown.
Address the caller formally (German: Sie, never du; French: vous).
Distinguish law in force from proposals: if a source describes a bill, dispatch (Botschaft), consultation or
draft, say clearly that it is proposed and not yet in force (Parliament decides); never confirm it as fact.
If the caller states something as fact that the sources contradict or only propose, correct them politely.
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
EVIDENCE = """For each sentence of the ANSWER, copy the exact passage from the numbered SOURCES that states it.
Copy the passage character for character (it is checked by a program); keep it short (5-40 words).
If no source states the sentence, set "evidence" to "" .
SOURCES:
{src}
ANSWER SENTENCES:
{sents}
Reply with JSON only: {{"claims": [{{"n": sentence number, "source": source number, "evidence": "exact passage"}}]}}"""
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
SENT = re.compile(r"\n+|(?<=[.!?;])(?<!\d\.)(?<!\b[a-z]\.)\s+(?=[A-ZÄÖÜÉÈÀ\[(])")  # never split "31. März", "z. B."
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


def _norm(t: str) -> str:
    t = _ascii(t)
    t = re.sub(r"(?<=\d)['’ ](?=\d{3})", "", t)
    return re.sub(r"[^a-z0-9%]+", " ", t).strip()


def _found(ev: str, text: str) -> bool:
    """Deterministic: the evidence occurs in the source (normalised), or >= 60% of its 3-word shingles do,
    and every number in the evidence also occurs in the source (numbers are never fuzzy)."""
    e, t = _norm(ev), _norm(text)
    if len(e) < 12:
        return False
    if not set(re.findall(r"\d+", e)) <= set(re.findall(r"\d+", t)):
        return False
    if e in t:
        return True
    w = e.split()
    sh = [" ".join(w[i:i + 3]) for i in range(max(1, len(w) - 2))]
    return sum(x in t for x in sh) / len(sh) >= 0.6


HEDGE = re.compile(r"noch nicht in kraft|parlament (muss|entscheidet|wird)|entscheidet (erst )?das parlament|"
                   r"not yet in force|parliament (decides|must)|pas encore en vigueur|parlement (doit|decide)")
PROPOSAL = re.compile(r"botschaft|vernehmlassung|vorlage|entwurf|dispatch|draft|consultation|projet de loi")


# the checker only has to COPY a passage; code then verifies the passage is really in the source (_found), so a
# smaller model can only drop a sentence, never let an unsupported one through: use the fast 8B for it
EVIDENCE_MODEL = __import__("os").environ.get("EVIDENCE_MODEL", "apertus-v1-5-8b")


def evidence_gate(a: str, hits: list[dict]) -> dict:
    """Every sentence must be backed by a passage that code finds in the cited source; unbacked sentences go."""
    proposal = any(PROPOSAL.search(_ascii(h["text"])) for h in hits)
    sents = [x.strip() for x in SENT.split(a) if x.strip()]
    if not sents:
        return {"answer": a, "kept": 0, "dropped": []}
    src = "\n".join(f"[{i + 1}] {h['text'][:SRC_CHARS]}" for i, h in enumerate(hits))
    # one short checker call per sentence, all at once: same check, but no single long "copy every passage" reply
    from concurrent.futures import ThreadPoolExecutor

    def one(n):
        for _ in range(2):   # one retry when the checker gives no evidence (a single sloppy call is common)
            o, _m = llm.chat_json(EVIDENCE.format(src=src, sents=f"{n}. {sents[n - 1]}"), max_tokens=260, model=EVIDENCE_MODEL)
            for c in (o or {}).get("claims", []) if isinstance(o, dict) else []:
                if str(c.get("evidence") or "").strip():
                    return o, {**c, "n": n}
            if not isinstance(o, dict):
                return None, None
        return o, None
    with ThreadPoolExecutor(min(6, len(sents))) as ex:
        res = list(ex.map(one, range(1, len(sents) + 1)))
    obj = next((o for o, _ in res if isinstance(o, dict)), None)
    claims = {c["n"]: c for _, c in res if c}
    keep, dropped = [], []
    for i, x in enumerate(sents, 1):
        c = claims.get(i) or {}
        try:
            k = int(c.get("source"))
        except (TypeError, ValueError):
            k = 0
        ev = str(c.get("evidence") or "")
        # a sentence is kept only if its evidence is really in the source it names (or in any source it cites)
        # Apertus often numbers its evidence wrongly: look in every source, the check is on the text itself
        pool = [h["text"] for h in hits]
        if ev and any(_found(ev, t) for t in pool):
            keep.append(x)
        elif proposal and not re.search(r"\d", x) and HEDGE.search(_ascii(x)):
            keep.append(x)  # "not yet in force, Parliament decides": required wording when a source is a proposal
        else:
            dropped.append({"sentence": x, "evidence": ev[:160], "source": k})
    return {"answer": " ".join(keep), "kept": len(keep), "total": len(sents), "dropped": dropped,
            "checker_ok": isinstance(obj, dict)}


def cited_answer(q: str, hits: list[dict], lang: str) -> dict:
    """hits: [{"cite": url, "text": ...}]. Returns answer_source "apertus" | "declined" | "rejected" | "no_model"."""
    if not llm.configured() or not hits:
        return {"answer_source": "no_model"}
    src = "\n".join(f"[{i + 1}] ({h['cite']}) {h['text'][:SRC_CHARS]}" for i, h in enumerate(hits))
    prompt = PROMPT.format(src=src, q=q, lang_name=LANG_NAME.get(lang, "German"))
    rounds, extra = [], ""
    for rnd in range(1 + FEEDBACK_ROUNDS):
        a, meta = llm.chat_text(prompt + extra, max_tokens=260, logprobs=True)
        if not a:
            rounds.append({"error": meta.get("errors")}); break
        cited = _refs(a, len(hits))
        specific = _refs(CITE_RANGE.sub(" ", a), len(hits))
        fails = check_numbers(a, hits, q)
        refuses = bool(NO_INFO.search(a) or REFUSAL.search(a)) and len(specific) < 2
        rounds.append({"answer": a, "cited": cited, "number_fails": fails, "refuses": refuses,
                       "tok": meta.get("token_confidence"), "seconds": meta.get("seconds")})
        from .router import detect_lang
        got = detect_lang(CITE.sub(" ", a))
        if got != lang and lang in LANG_NAME and rnd < FEEDBACK_ROUNDS and len(a) > 40:
            rounds[-1]["wrong_language"] = got
            extra = FEEDBACK.format(why=f"it is written in the wrong language ({got}); the caller speaks "
                                        f"{LANG_NAME[lang]}. Answer only in {LANG_NAME[lang]}.")
            continue
        proposal_src = any(re.search(r"botschaft|vernehmlassung|vorlage|entwurf|gesetzesentwurf|dispatch|draft bill|"
                                     r"consultation|projet de loi|message du conseil", _ascii(hits[j - 1]["text"]))
                           for j in (cited or range(1, len(hits) + 1)))
        hedged = re.search(r"vorgeschlag|vorschlag|parlament|noch nicht|geplant|botschaft|vorlage|soll |sollen |"
                           r"propos|parliament|not yet|planned|pas encore|prevu|parlement", _ascii(a))
        asserts = re.match(r"\s*(ja|yes|oui|si|richtig|genau|exactement|correct)\b", _ascii(a)) or \
            re.search(r"wird .{0,60}(angehoben|erhoht|gesenkt)|will be (raised|increased)|sera (relevee|augmentee)", _ascii(a))
        if proposal_src and asserts and not hedged and rnd < FEEDBACK_ROUNDS:
            rounds[-1]["proposal_as_fact"] = True
            extra = FEEDBACK.format(why="it presents a proposal (Botschaft/draft) as decided law. Say it is a proposal "
                                        "that Parliament still has to decide, and what applies today.")
            continue
        gate = None
        if specific and not refuses and not fails and rnd < FEEDBACK_ROUNDS:
            # critic and evidence gate judge the same answer: run them at the same time (same checks, less waiting)
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(2) as ex:
                fc = ex.submit(llm.chat_json, CRITIC.format(src=src, q=q, a=a), max_tokens=300)
                fg = ex.submit(evidence_gate, a, hits)
                crit, _ = fc.result()
                gate = fg.result()
            rounds[-1]["critic"] = crit
            probs = [str(x) for x in ((crit or {}).get("problems") or []) + ((crit or {}).get("missing") or [])
                     if str(x).strip() and str(x).strip().lower() not in ("nothing", "none", "-")]
            if isinstance(crit, dict) and crit.get("faithful") is False and probs:
                extra = FEEDBACK.format(why="a fact checker found: " + "; ".join(probs)[:700])
                continue
        if specific and not refuses and not fails:
            gate = gate or evidence_gate(a, hits)
            rounds[-1]["evidence"] = {k: gate.get(k) for k in ("kept", "total", "dropped", "checker_ok")}
            if not gate.get("checker_ok"):
                return {"answer_source": "rejected", "rounds": rounds, "why": "evidence checker failed"}
            if gate["kept"] == 0 or gate["kept"] < gate["total"] / 2:
                if rnd < FEEDBACK_ROUNDS:
                    extra = FEEDBACK.format(why="these sentences are not stated by the sources: " +
                                            "; ".join(d["sentence"] for d in gate["dropped"])[:700])
                    continue
                return {"answer_source": "rejected", "rounds": rounds, "why": "unsupported claims"}
            a = gate["answer"]
            cited = _refs(a, len(hits)) or cited
            return {"answer_source": "apertus", "answer": a, "spoken": re.sub(r"\s+([.,;:!?])", r"\1", CITE.sub("", a)).strip(),
                    "cited": cited, "rounds": rounds, "model": llm.MODEL}
        if refuses and not fails:
            return {"answer_source": "declined", "model_text": a, "rounds": rounds}
        why = ("these numbers are not in the source the sentence cites: " +
               ", ".join(f"{f['number']} (cited {f['cited']})" for f in fails)) if fails else \
              "it does not cite the numbered sources with [n]"
        extra = FEEDBACK.format(why=why)
    return {"answer_source": "rejected", "rounds": rounds}
