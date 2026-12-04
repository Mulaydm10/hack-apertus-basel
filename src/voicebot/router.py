"""Language detection, slot extraction and rule-based intent routing.

Slots (bill amount, deductible, deductible already used, co-payment already paid) are read by code,
never by the model, because every number the bot says must come from the calculator.
Apertus is only asked when the rules cannot tell what the caller wants (agent.py).
"""
from __future__ import annotations

import re

from .kb.concepts import concepts_in, fold

NUM = r"(\d{1,3}(?:[’'`´ .]\d{3})+|\d+)(?:[.,](\d{1,2}))?"
WORDNUM = {"hundert": 100, "zweihundert": 200, "dreihundert": 300, "vierhundert": 400, "fünfhundert": 500,
           "funfhundert": 500, "tausend": 1000, "eintausend": 1000, "zweitausend": 2000,
           "zweitausendfünfhundert": 2500, "cent": 100, "deux cents": 200, "trois cents": 300, "mille": 1000,
           "deux mille": 2000, "two hundred": 200, "three hundred": 300, "thousand": 1000, "one thousand": 1000}


def detect_lang(text: str) -> str:
    t = " " + fold(text) + " "
    score = {
        "fr": sum(w in t for w in [" je ", " la ", " le ", " est ", " une ", " franchise, ", " quote-part", " dois",
                                   " facture", " assurance", " combien", " pourquoi", " merci", " bonjour", " ou "]),
        "de": sum(w in t for w in [" ich ", " die ", " der ", " und ", " ist ", " nicht ", " rechnung", " selbstbehalt",
                                   " muss ", " wie ", " gruezi", " grüezi", " isch ", " mini ", " wieviel", " bitte"]),
        "en": sum(w in t for w in [" the ", " my ", " is ", " what ", " how ", " deductible", " bill ", " pay ",
                                   " insurance", " do ", " i "]),
        "it": sum(w in t for w in [" il ", " della ", " franchigia", " quanto ", " devo ", " fattura", " grazie"]),
    }
    best = max(score, key=score.get)
    return best if score[best] > 0 else "de"


def _num(m) -> float:
    whole = re.sub(r"[’'`´ .]", "", m.group(1))
    return float(whole + ("." + m.group(2) if m.group(2) else ""))


def numbers_with_context(text: str) -> list[tuple[float, str]]:
    out = []
    for m in re.finditer(NUM, text):
        ctx = fold(text[max(0, m.start() - 45): m.end() + 35])
        out.append((_num(m), ctx))
    t = fold(text)
    for w, v in WORDNUM.items():
        for m in re.finditer(r"\b" + re.escape(fold(w)) + r"\b", t):
            out.append((float(v), t[max(0, m.start() - 45): m.end() + 35]))
    return out


DEDUCT = re.compile(r"franchise|deductible|franchigia")
USED = re.compile(r"(bereits|schon|already|deja|déjà|gia|angerechnet|bezahlt|ausgeschopft|aufgebraucht|used|paid)")
BILL = re.compile(r"rechnung|abrechnung|bill\b|invoice|facture|fattura|\bkostet\b|\bkosten\b|\bbetrag\b|\bcosts?\b")
PERCENT = re.compile(r"\d+\s*(%|prozent|percent|pour ?cent)")


def _kw_dist(text: str, pos: int, pat: re.Pattern) -> int:
    """Distance in characters from a number to the nearest keyword of a kind (either side)."""
    best = 10**6
    for m in pat.finditer(text):
        d = pos - m.end() if m.end() <= pos else m.start() - pos
        best = min(best, abs(d))
    return best


def extract_slots(text: str) -> dict:
    """Best-effort: amount (bill), franchise, franchise_used, copay_paid. A number belongs to the nearest keyword."""
    slots: dict = {}
    ft = fold(text)
    for m in re.finditer(NUM, ft):
        val = _num(m)
        ctx = ft[max(0, m.start() - 45): m.end() + 35]
        if re.match(r"\s*(%|prozent|percent|pour ?cent)", ft[m.end():m.end() + 10]):
            continue
        if val in (2025, 2026, 2027) or val > 100000:
            continue
        dd, db = _kw_dist(ft, m.start(), DEDUCT), _kw_dist(ft, m.start(), BILL)
        if dd < db and dd < 40:
            if USED.search(ctx) and "franchise_used" not in slots:
                slots["franchise_used"] = val
            elif "franchise" not in slots:
                slots["franchise"] = val
        elif db < 60 and "amount" not in slots:
            slots["amount"] = val
        elif val >= 20:
            slots["_loose"] = slots.get("_loose", []) + [val]
    loose = slots.pop("_loose", [])
    if "amount" not in slots and loose:
        slots["amount"] = loose[0]
    t = fold(text)
    if re.search(r"franchise.{0,30}(erreicht|ausgeschopft|aufgebraucht|bezahlt|atteinte|epuisee|met|used up)|"
                 r"(erreicht|ausgeschopft|aufgebraucht).{0,20}franchise", t):
        slots["franchise_exhausted"] = True
    if re.search(r"(weiss|weis|wei[sß]) (nicht|ned|nid)|keine ahnung|je ne sais pas|ne sais pas|don'?t know|not sure|"
                 r"nicht genau", t):
        slots["unsure"] = True
    return slots


INTENTS = ("calculate", "explain", "clarify", "recommend", "handover", "smalltalk", "out_of_scope")

CALC_WORDS = re.compile(r"wie ?viel|wieviel|combien|how much|quanto|rechenweg|rechne|berechn|calcul|zahle ich|"
                        r"muss ich.{0,30}(bezahlen|zahlen)|ubernimmt|übernimmt|prend en charge|pay myself|selber", re.I)
STRONG_CALC = re.compile(r"wie ?viel|wieviel|combien|how much|quanto|was ich (davon )?(selber |selbst )?(be)?zahlen", re.I)
EXPLAIN_WORDS = re.compile(r"unterschied|erkl[aä]r|was (ist|bedeutet|heisst)|verstehe? (nicht|ned)|reihenfolge|"
                           r"difference|explain|what (is|does)|order|diff[eé]rence|expliqu|qu.est-ce|comprendre|"
                           r"spiegar|differenza", re.I)
GREETING = re.compile(r"^\W*(hallo|gruezi|grüezi|guten tag|hoi|salut|bonjour|hello|hi|ciao|buongiorno)\W*$", re.I)
THANKS = re.compile(r"^\W*(danke|merci|thanks|thank you|grazie|tschüss|ade|au revoir|bye)\b", re.I)


def route(text: str, state: dict) -> dict:
    """Rules first. Returns {"intent", "slots", "concepts", "lang", "needs_model"}."""
    lang = detect_lang(text) if len(text.split()) > 2 else state.get("lang", "de")
    slots = extract_slots(text)
    cons = concepts_in(text)
    t = fold(text)
    merged = {**state.get("slots", {}), **{k: v for k, v in slots.items() if not k.startswith("_")}}

    if GREETING.match(text.strip()) or THANKS.match(text.strip()):
        intent = "smalltalk"
    elif STRONG_CALC.search(text):
        intent = "calculate"  # "how much do I pay": numbers or a clarifying question, never a lecture
    elif EXPLAIN_WORDS.search(text) and "amount" not in slots:
        intent = "explain"  # "explain the difference / order" even if it also says "pay"
    elif CALC_WORDS.search(text) and ("amount" in merged or "invoice" in cons or "deductible" in cons):
        intent = "calculate"
    elif CALC_WORDS.search(text) and not cons:
        intent = "calculate"  # "what do I have to pay?" with no numbers -> calculate path asks for them
    elif cons:
        intent = "explain"
    else:
        intent = "out_of_scope"
    needs_model = intent == "out_of_scope" and len(t.split()) > 3
    return {"intent": intent, "slots": slots, "merged": merged, "concepts": cons, "lang": lang,
            "needs_model": needs_model}
