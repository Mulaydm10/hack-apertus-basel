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
                                   " muss ", " wie ", " gruezi", " grüezi", " isch ", " mini ", " wieviel", " bitte",
                                   # Swiss German (as typed or transcribed) and frequent German function words
                                   " muess ", " mues ", " mache ", " cha ", " chan ", " chani ", " chasch ", " han ", " hani ",
                                   " scho ", " nöd ", " nod ", " nid ", " ned ", " öppis ", " oppis ", " gsi ", " wott ", " wotti ",
                                   " het ", " hett ", " jetz ", " mir ", " eus ", " dä ", " da ", " gäll ", " gall ", " zum ",
                                   " uf ", " vo ", " d ", " es ", " ufe ", " abe ", " versicherig", " chrankekass", " kasse",
                                   " das ", " was ", " mein", " habe ", " auch ", " noch ", " für ", " fur ", " mit ", " bei ",
                                   " ein ", " eine ", " zu ", " wenn ", " aber ", " oder ", " ja "]),
        "en": sum(w in t for w in [" the ", " my ", " is ", " what ", " how ", " deductible", " bill ", " pay ",
                                   " insurance", " do ", " i am ", " i have ", " i want ", " i need ", " i'm ", " i was ",
                                   " can ", " would ", " you ", " please ", " thanks ", " thank ", " with ", " and "]),
        "it": sum(w in t for w in [" il ", " della ", " franchigia", " quanto ", " devo ", " fattura", " grazie",
                                   " mia ", " mio ", " figlia", " figlio", " deve ", " anni", " pagare", " cassa malati",
                                   " assicurazione", " sono ", " posso ", " perche", " premio", " aliquota", " buongiorno",
                                   " non ", " che ", " per ", " ho ", " ha "]),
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
BILL = re.compile(r"rechnung|abrechnung|r[aä]chnig|rechnig|r[aä]chnung|bill\b|invoice|facture|fattura|\bkostet\b|\bkosten\b|\bbetrag\b|\bcosts?\b")
PERCENT = re.compile(r"\d+\s*(%|prozent|percent|pour ?cent)")


def _kw_dist(text: str, pos: int, pat: re.Pattern) -> int:
    """Distance in characters from a number to the nearest keyword of a kind (either side)."""
    best = 10**6
    for m in pat.finditer(text):
        d = pos - m.end() if m.end() <= pos else m.start() - pos
        best = min(best, abs(d))
    return best


_UNITS = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "zwei": 2, "zwo": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6,
          "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwolf": 12, "zwanzig": 20, "dreissig": 30,
          "vierzig": 40, "funfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90,
          # Swiss German
          "eis": 1, "zwoi": 2, "zwei": 2, "drue": 3, "dru": 3, "vieri": 4, "fuf": 5, "foif": 5, "sachs": 6, "sibe": 7,
          "achti": 8, "nun": 9, "zah": 10, "zwanzg": 20, "driissg": 30, "vierzg": 40, "fufzg": 50, "foifzg": 50,
          # French
          "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
          "neuf": 9, "dix": 10, "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60,
          "septante": 70, "huitante": 80, "octante": 80, "nonante": 90}
_HUNDRED = ("hundert", "hunderd", "hundred", "cent", "cents")
_THOUSAND = ("tausend", "tuusig", "tusig", "toisig", "mille")


def words_to_digits(t: str) -> str:
    """'dreihundert' -> 300, 'zweitausendfünfhundert' -> 2500, 'tuusig' -> 1000, 'deux mille cinq cents' -> 2500.
    Works on folded (ascii, lower-case) text; leaves everything else untouched."""
    parts = "|".join(sorted(list(_UNITS) + list(_HUNDRED) + list(_THOUSAND) + ["und", "e", "et"], key=len, reverse=True))
    word = re.compile(r"\b(?:(?:" + parts + r")[\s-]?)+\b")

    def val(m):
        toks = re.findall(parts, m.group(0).replace("-", " "))
        if not any(tk in _UNITS or tk in _HUNDRED or tk in _THOUSAND for tk in toks) or \
                all(tk in ("und", "e", "et", "un", "une", "ein", "eine", "eis") for tk in toks):
            return m.group(0)
        if not any(tk in _HUNDRED or tk in _THOUSAND for tk in toks) and len([x for x in toks if x in _UNITS]) < 2:
            return m.group(0)  # a lone small number word ("ein Arzt", "une facture") stays a word
        total, cur = 0, 0
        for tk in toks:
            if tk in _UNITS:
                cur += _UNITS[tk]
            elif tk in _HUNDRED:
                cur = (cur or 1) * 100
            elif tk in _THOUSAND:
                total += (cur or 1) * 1000; cur = 0
        n = total + cur
        return f" {n} " if n else m.group(0)
    return word.sub(val, t)


SELF_CORRECT = re.compile(r"\b\d[\d'’.]*\s*(?:franken|franke|chf|fr\.?)?\s*,?\s*(?:nein|nei|na|non|no|sorry|pardon|"
                          r"entschuldigung|ich meine|i mean|je veux dire)\b[\s,.]*(?:entschuldigung|sorry|pardon|ich meine)?[\s,.]*")
CHILD = re.compile(r"\b(sohn|tochter|kind|kinder|chind|bub|bueb|büebli|buebli|meitli|meitschi|maitli|son|daughter|child|kid|"
                   r"fils|fille|enfant|figlio|figlia|bambin[oa]|ragazz[oa])\b|"
                   r"\b(?:er|sie|es|är|si|he|she|il|elle|lui) (?:ist|isch|is|a|è) ([1-9]|1[0-7])\b|\b([1-9]|1[0-7])[- ]?(?:jahre|jahrig|years?|ans)\b")


def extract_slots(text: str) -> dict:
    """Best-effort: amount (bill), franchise, franchise_used, copay_paid. A number belongs to the nearest keyword."""
    slots: dict = {}
    ft = SELF_CORRECT.sub(" ", words_to_digits(fold(text)))
    child = bool(CHILD.search(ft))
    # ages are not amounts: "er ist 10", "10 Jahre alt", "(10)"
    ft = re.sub(r"\b(?:er|sie|es|ar|si|he|she|il|elle|lui|bueb|bub|sohn|tochter|kind|chind|meitli|meitschi|son|daughter|"
                r"fils|fille|figlio|figlia)\b (?:ist|isch|is|a|e|hat|het) \d{1,2}\b(?!\s*(?:franken|chf|fr))|\b\d{1,2}[- ]?(?:jahre|jahrig|years?|ans)(?: alt| old)?\b|"
                r"\(\s*\d{1,2}\s*\)", " ", ft)
    for m in re.finditer(NUM, ft):
        val = _num(m)
        ctx = ft[max(0, m.start() - 45): m.end() + 35]
        if re.match(r"\s*(%|prozent|percent|pour ?cent)", ft[m.end():m.end() + 10]):
            continue
        if val in (2025, 2026, 2027) or val > 100000:
            continue
        dd, db = _kw_dist(ft, m.start(), DEDUCT), _kw_dist(ft, m.start(), BILL)
        if dd < db and dd < 40:
            if "franchise" not in slots:
                slots["franchise"] = val
        elif db < 60 and "amount" not in slots:
            slots["amount"] = val
        elif val >= 20:
            slots["_loose"] = slots.get("_loose", []) + [val]
    loose = slots.pop("_loose", [])
    if "amount" not in slots and loose:
        slots["amount"] = loose[0]
    t = ft
    if child:
        slots["child"] = True
    # amount already counted towards the deductible: "schon 200 bezahlt", "200 Franken bereits angerechnet"
    m = re.search(r"(?:bereits|schon|scho|already|deja|gia)\s+(?:ca\.?\s+)?" + NUM, t) or \
        re.search(NUM + r"\s*(?:franken|chf|fr\.?)?\s*(?:bereits|schon|scho|already|deja)\s+(?:bezahlt|angerechnet|zahlt|paid|paye)", t)
    if m:
        slots["franchise_used"] = _num(m)
        # "Franchise 300 ... schon 300 bezahlt": the same value twice is two facts; once means it was misread
        if slots.get("franchise") == slots["franchise_used"] and "franchise" in slots and \
                len(re.findall(r"(?<!\d)" + str(int(slots["franchise_used"])) + r"(?!\d)", ft)) < 2:
            slots.pop("franchise")
        if slots.get("amount") == slots["franchise_used"]:
            # "Franchise 1500, schon 1200 bezahlt, Rechnung über 800": the bill is the other number
            nums = [_num(x) for x in re.finditer(NUM, ft)]
            others = [v for v in nums if v not in (slots.get("franchise"), slots["franchise_used"]) and v >= 20
                      and v not in (2025, 2026, 2027)]
            if others:
                slots["amount"] = others[-1]
            else:
                slots.pop("amount")
    # "schon 300 Franchise und 700 Selbstbehalt bezahlt": each paid amount belongs to the word right after it
    if re.search(r"bezahlt|zahlt|paid|paye|angerechnet|gsi\b", t):
        mc = re.search(NUM + r"\s*(?:franken|chf|fr\.?)?\s*(?:an\s+)?(?:den\s+)?(?:selbstbehalt|quote-part|retention|co-?pay)", t)
        if mc:
            slots["copay_paid"] = _num(mc)
        mf = re.search(NUM + r"\s*(?:franken|chf|fr\.?)?\s*(?:an\s+)?(?:die\s+)?franchise", t)
        if mf and (mf.start() > (t.find("schon") if "schon" in t else 10**6) or "bereits" in t or "already" in t):
            slots["franchise_used"] = _num(mf)
        if slots.get("amount") in (slots.get("copay_paid"), slots.get("franchise_used")):
            nums = [_num(x) for x in re.finditer(NUM, ft)]
            used = {slots.get("franchise"), slots.get("copay_paid"), slots.get("franchise_used")}
            others = [v for v in nums if v not in used and v >= 20 and v not in (2025, 2026, 2027)]
            if others:
                slots["amount"] = others[-1]
    if re.search(r"(nichts|nix|no nuet|noch nie|noch nicht|rien|nothing|nulla)\b.{0,25}(bezahlt|zahlt|angerechnet|paye|paid|beim arzt|gsi)|"
                 r"(bisher|dieses jahr|this year|cette annee).{0,20}(nichts|nothing|rien)", t):
        slots["franchise_used"] = 0.0
    EXH = r"(erreicht|ereicht|ereckt|erreckt|erreichd|ausgeschopft|aufgebraucht|ufbruucht|uufbrucht|atteinte|epuisee|used up|met|reached)"
    if re.search(r"franchise.{0,30}" + EXH + "|" + EXH + r".{0,20}franchise", t) and not re.search(r"(nicht|noch nicht|ned|nid|pas|not)\s+" + EXH, t):
        slots["franchise_exhausted"] = True
    if re.search(r"(weiss|weis|wei[sß]) (nicht|ned|nid)|keine ahnung|je ne sais pas|ne sais pas|don'?t know|not sure|"
                 r"nicht genau", t):
        slots["unsure"] = True
    return slots


INTENTS = ("calculate", "explain", "clarify", "recommend", "handover", "smalltalk", "out_of_scope")

CALC_WORDS = re.compile(r"wie ?viel|wieviel|wie ?vill|wievill|wi ?vil|combien|how much|quanto|rechenweg|rechne|berechn|calcul|zahle ich|"
                        r"(muess|mues|mos|muss) i\b.{0,20}zahl|zahl[e]? i\b|"
                        r"muss ich.{0,30}(bezahlen|zahlen)|ubernimmt|übernimmt|prend en charge|pay myself|selber", re.I)
STRONG_CALC = re.compile(r"wie ?viel|wieviel|wie ?vill|wievill|combien|how much|quanto|was ich (davon )?(selber |selbst )?(be)?zahlen", re.I)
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
    elif "amount" in slots and (state.get("last_outcome") == "calculate" or "franchise" in merged) and \
            re.search(r"\b(und )?wenn|was w[aä]re|what if|et si|e se\b|stattdessen|instead|plut[oô]t", t):
        intent = "calculate"  # "and if the bill were 3000?" -> recompute with the remembered deductible
    elif STRONG_CALC.search(text) and ("amount" in merged or re.search(r"rechnung|abrechnung|facture|bill|invoice|fattura", t)):
        intent = "calculate"  # "how much do I pay": numbers or a clarifying question, never a lecture
    elif EXPLAIN_WORDS.search(text) and "amount" not in slots:
        intent = "explain"  # "explain the difference / order" even if it also says "pay"
    elif CALC_WORDS.search(text) and ("amount" in merged or re.search(r"rechnung|abrechnung|facture|bill|invoice|fattura", t)):
        intent = "calculate"
    elif CALC_WORDS.search(text) and not cons and re.search(r"rechnung|facture|bill|invoice|zahl|pay|paye", t):
        intent = "calculate"  # "what do I have to pay?" with no numbers -> calculate path asks for them
    elif cons:
        intent = "explain"
    else:
        intent = "out_of_scope"
    needs_model = intent == "out_of_scope" and len(t.split()) > 3
    return {"intent": intent, "slots": slots, "merged": merged, "concepts": cons, "lang": lang,
            "needs_model": needs_model}
