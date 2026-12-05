"""Task assistant: helps a caller get a CSS self-service task done (live navigation + guided form filling).

Design
- The catalogue below mirrors css.ch "Schnell erledigt -> Selber erledigen" (URLs checked 4 Dec 2026).
- Apertus understands: it picks the task when rules are unsure and extracts field values from free speech.
- Code decides: every value is validated by a parser, deadlines are computed from the calendar, never by the model.
- Privacy: the agent never asks for customer number, date of birth, IBAN or street address. The caller types those
  into the real form. Nothing is submitted for the caller.
"""
from __future__ import annotations

import datetime as dt
import os
import re

from . import llm
from .kb.concepts import fold
from .router import words_to_digits

CSS = "https://www.css.ch/de/privatkunden/schnell-erledigt/selber-erledigen"
MYCSS = "https://my.css.ch"
PHONE = "0844 277 277 (Mo–Fr 8–18 Uhr)"
ADULT_FR = [300, 500, 1000, 1500, 2000, 2500]
CHILD_FR = [0, 100, 200, 300, 400, 500, 600]


def today() -> dt.date:
    d = os.environ.get("DEMO_TODAY")
    return dt.date.fromisoformat(d) if d else dt.date.today()


def last_working_day(year: int, month: int) -> dt.date:
    d = (dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1))
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


# ---------------------------------------------------------------- value parsers (code validates everything)
MONTHS = {"januar": 1, "jan": 1, "janvier": 1, "gennaio": 1, "january": 1, "jänner": 1, "januaar": 1,
          "februar": 2, "feb": 2, "fevrier": 2, "febbraio": 2, "february": 2, "hornig": 2,
          "marz": 3, "maerz": 3, "mars": 3, "marzo": 3, "march": 3,
          "april": 4, "avril": 4, "aprile": 4, "mai": 5, "maggio": 5, "may": 5, "juni": 6, "juin": 6, "giugno": 6,
          "june": 6, "juli": 7, "juillet": 7, "luglio": 7, "july": 7, "august": 8, "aout": 8, "agosto": 8,
          "september": 9, "septembre": 9, "settembre": 9, "oktober": 10, "octobre": 10, "ottobre": 10,
          "october": 10, "november": 11, "novembre": 11, "dezember": 12, "decembre": 12, "dicembre": 12,
          "december": 12, "janner": 1, "jenner": 1, "hornung": 2, "merz": 3, "abrell": 4, "meie": 5, "juni": 6,
          "augschte": 8, "septamber": 9, "oktoober": 10, "novamber": 11, "dezamber": 12, "dezember": 12, "dicembre": 12,
          "gennaio": 1, "settembre": 9}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))


BIRTH = re.compile(r"\b(geboren|gebore|geb\.?|geburt\w*|gebur\w*|jahrgang|born|birth\w*|dob|ne le|nee le|ne\(e\) le|date de naissance|nato il|nata il|data di nascita)\b[^,;]*")


def plausible(field, d):
    delta = (d - today()).days
    return -60 <= delta <= 420 if field == "move_date" else -400 <= delta <= 0
ORD = {"erscht": 1, "erste": 1, "ersten": 1, "erst": 1, "first": 1, "premier": 1, "primo": 1, "zwoite": 2, "zweite": 2, "zweiten": 2, "second": 2,
       "dritte": 3, "dritten": 3, "third": 3, "fufzehnte": 15, "funfzehnte": 15, "fifteenth": 15}
WEEKDAY = {"montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3, "freitag": 4, "samstag": 5, "sonntag": 6,
           "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
           "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}


DIGIT_WORDS = {"null": 0, "zero": 0, "zéro": 0, "nulla": 0, "eins": 1, "ein": 1, "eis": 1, "one": 1, "un": 1, "une": 1, "uno": 1,
               "zwei": 2, "zwo": 2, "zwoi": 2, "two": 2, "deux": 2, "due": 2, "drei": 3, "drü": 3, "dru": 3, "three": 3, "trois": 3, "tre": 3,
               "vier": 4, "four": 4, "quatre": 4, "quattro": 4, "fünf": 5, "funf": 5, "füf": 5, "fuf": 5, "five": 5, "cinq": 5, "cinque": 5,
               "sechs": 6, "sächs": 6, "sachs": 6, "six": 6, "sei": 6, "sieben": 7, "sibe": 7, "seven": 7, "sept": 7, "sette": 7,
               "acht": 8, "eight": 8, "huit": 8, "otto": 8, "neun": 9, "nün": 9, "nun": 9, "nine": 9, "neuf": 9, "nove": 9}


def spoken_digits(text: str) -> str:
    """'un deux zéro un' -> '1201'; leaves other text alone. Also runs the general number-word converter."""
    words = re.split(r"(\s+|[,.;])", text)
    out, run = [], []
    def flush():
        if len(run) >= 3:
            out.append("".join(str(DIGIT_WORDS[w.lower()]) for w in run))
        else:
            out.extend(run)
        run.clear()
    for w in words:
        if w.lower() in DIGIT_WORDS:
            run.append(w); continue
        if run and w.strip() == "":
            continue
        flush(); out.append(w)
    flush()
    t = " ".join(x for x in out if x.strip()) if any(len(x) > 0 for x in out) else text
    t = re.sub(r"\b(dreitausend|zweitausend|viertausend|fünftausend|funftausend|sechstausend|siebentausend|achttausend|neuntausend|tausend)\s?(elfe|zwölfi|zwolfi|eis|zwoi)\b",
               lambda m: m[1] + {"elfe": "elf", "zwölfi": "zwölf", "zwolfi": "zwölf", "eis": "eins", "zwoi": "zwei"}[m[2]], t)
    return words_to_digits(fold(t))


_DW = {
    "fr": "un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf vingt vingt-et-un vingt-deux vingt-trois vingt-quatre vingt-cinq vingt-six vingt-sept vingt-huit vingt-neuf trente trente-et-un",
    "it": "uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove venti ventuno ventidue ventitre ventiquattro venticinque ventisei ventisette ventotto ventinove trenta trentuno",
    "en": "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth twenty-first twenty-second twenty-third twenty-fourth twenty-fifth twenty-sixth twenty-seventh twenty-eighth twenty-ninth thirtieth thirty-first",
}
DAYW = {w: i + 1 for ws in _DW.values() for i, w in enumerate(ws.split())}
DAYW.update({"premier": 1, "1er": 1})


def parse_date(text: str, future: bool | None = None):
    """Returns a date or None. future=True prefers the next occurrence (moves), False the last one (accidents)."""
    t, now = BIRTH.sub(" ", fold(text)), today()
    t = words_to_digits(t)
    t = re.sub(r"\b(" + "|".join(sorted(DAYW, key=len, reverse=True)) + r")\s+(?:of\s+|de\s+)?(?=(" + _MON + r")\b)", lambda m: f"{DAYW[m[1]]} ", t)
    t = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th|er|e|ten|te|ti|i)?\s+(?:of\s+|de\s+)?(" + _MON + r")\b", r"\1. \2", t)
    t = re.sub(r"\b(" + "|".join(ORD) + r")\b", lambda m: f"{ORD[m[1]]}.", t)
    t = re.sub(r"\b(maerze|marze|merze)\b", "marz", t)
    m = re.search(r"\b(letzten|letzte|vergangenen|last|dernier)\s+(" + "|".join(WEEKDAY) + r")\b|\b(" + "|".join(WEEKDAY) + r")\s+(dernier|passe)\b", t)
    if m:
        wd = WEEKDAY[m[2] or m[3]]
        back = (now.weekday() - wd) % 7 or 7
        return now - dt.timedelta(days=back)
    for m in list(re.finditer(r"\b(" + _MON + r")\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\s*[.:]?\d)", t)):
        if not re.search(r"\b\d{1,2}\.?\s*" + m[1], t):
            t = t.replace(m[0], f"{m[2]}. {m[1]}", 1)
    # "it's December 5th already" / "heute ist der 5." states today's date, it is not the event date
    t = re.sub(r"\b(it.?s|it is|today is|heute ist( der)?|nous sommes( le)?|on est( le)?|oggi e)\s+(\d{1,2}\.\s*(" + _MON + r")|\d{1,2}\s*[./]\s*\d{1,2})[^,;]*", " ", t)
    REL = r"\b(heute|hute|hut|today|aujourd.hui|oggi|gestern|geschter|yesterday|hier|ieri|vorgestern|avant-hier)\b"
    if re.search(REL, t) and re.search(r"\b\d{1,2}\.\s*(" + _MON + r")\b|\b\d{1,2}\s*[./]\s*\d{1,2}\s*[./]", t):
        t = re.sub(REL, " ", t)       # an explicit date beats "today / yesterday" said around it
    if re.search(r"\b(heute|hute|hut|today|aujourd.hui|oggi)\b", t):
        return now
    if re.search(r"\b(gestern|geschter|yesterday|hier|ieri)\b", t) and not re.search(r"\bhier\s+(ist|is)\b", t):
        return now - dt.timedelta(days=1)
    if re.search(r"\b(vorgestern|avant-hier|l.altro ieri|day before yesterday)\b", t):
        return now - dt.timedelta(days=2)
    if re.search(r"\b(morgen|morn|tomorrow|demain|domani)\b", t):
        return now + dt.timedelta(days=1)
    if re.search(r"\b(nachsten|nachste|naechsten|nachst|next|prochain|prossimo)\s+(monat|month|mois|mese)\b", t):
        return dt.date(now.year + (now.month == 12), now.month % 12 + 1, 1)
    m = re.search(r"\b(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{2,4})\b", t)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
        y += 2000 if y < 100 else 0
        try:
            return dt.date(y, mo, d)
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})\s*[./]\s*(\d{1,2})\s*\.?(?!\s*[./]?\s*\d)", t)
    mm = re.search(r"\b(?:(\d{1,2})\.?\s*(?:er|e|th|st|nd|rd|o)?\s*)?(" + _MON + r")\b\.?\s*(\d{4})?", t)
    if mm and not mm[1] and not re.search(r"\b(anfang|ab|per|im|in|ende|beginning|start|debut|début|inizio|from|des|dès)\s+(" + _MON + r")", t):
        return None
    if mm:
        d, mo = int(mm[1] or 1), MONTHS[mm[2]]
        if re.search(r"\b(ende|end of|fin|fine)\s+" + mm[2], t) and not mm[1]:
            d = 28
        y = int(mm[3]) if mm[3] else None
    elif m and 1 <= int(m[2]) <= 12:
        d, mo, y = int(m[1]), int(m[2]), None
    else:
        return None
    try:
        if y is None:
            y = now.year
            cand = dt.date(y, mo, d)
            if future and cand < now - dt.timedelta(days=7):
                cand = dt.date(y + 1, mo, d)
            if future is False and cand > now:
                cand = dt.date(y - 1, mo, d)
            return cand
        return dt.date(y, mo, d)
    except ValueError:
        return None


def parse_yes_no(text: str):
    t = fold(text)
    if re.search(r"\b(nein|nei|noi|no|non|nope|nicht|kei|keine?|pas)\b", t):
        return False
    if re.search(r"\b(ja|jo|jaa|joo|genau|stimmt|korrekt|richtig|yes|yep|yeah|oui|si|sì|exact|exactement|esatto|"
                 r"correct|ok|okay|passt|gern|gerne|klar|sicher|natuerlich|natürlich|bitte)\b", t):
        return True
    return None


def parse_postcode(text: str):
    text = BIRTH.sub(" ", text)
    lab = re.search(r"(?i)\b(plz|postleitzahl|postleitzahl\w*|npa|code postal|numero postal|numéro postal|cap|postcode|post code|zip)\D{0,12}([1-9]\d{3})\b", text)
    if lab:
        return lab[2]
    text = re.sub(r"\b(\d{1,2}\.?\s*\w+)\s+(19|20)\d{2}\b", lambda m: m[1] if fold(m[1].split()[-1]).rstrip(".") in MONTHS else m[0], text)
    if not re.search(r"\b[1-9]\d{3}\b", text):
        sd = spoken_digits(text)
        m = re.search(r"\b([1-9]\d{3})\b", sd)
        if m and not re.search(r"\b(19|20)\d{2}\b", m[1]):
            return m[1]
    text = re.sub(r"(?i)\b(geboren|geb\.|born|n[ée]e? le|nat[oa] il)\b.{0,25}", " ", text)
    text = re.sub(r"\b\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{2,4}\b", " ", text)       # dates are not postcodes
    text = re.sub(r"\b(19|20)\d{2}-\d{1,2}-\d{1,2}\b", " ", text)                       # nor ISO dates (2026-12-05)
    text = re.sub(r"(?i)\b\d{1,2}(st|nd|rd|th)?\s+(of\s+)?\w+\s+(19|20)\d{2}\b", " ", text)  # "05 March 2027"
    text = re.sub(r"(?i)\b(" + _MON + r"|märz|maerz|janvier|février|août|décembre)\w*\.?\s+(19|20)\d{2}\b", " ", text)  # "März 2027"
    text = re.sub(r"(?i)\b(im jahr|jahr|year|an|anno|année)\s+(19|20)\d{2}\b", " ", text)
    m = re.search(r"\b([1-9]\d{3})\s+[A-ZÄÖÜÉÈ]", text) or re.search(r"\b([1-9]\d{3})\b", text)
    return m[1] if m and not re.search(r"\b" + m[1] + r"\s*(franken|chf|fr\.?)\b", text, re.I) else None


CITY_NOT = re.compile(r"(?i)^(town|city|ort|stadt|wohnort|gemeinde|localit[eéà]|ville|commune|comune|npa|plz|cap|postcode|"
                      r"valid|g[uü]ltig|valable|valido|ja|nein|yes|no|oui|non|si|ok|lindenweg|street|strasse)$|"
                      r"(weg|strasse|straße|gasse|platz|allee|rain|rue|chemin|avenue|route|via|viale|street|road|lane)$")


def parse_city(text: str):
    lab = re.search(r"(?i)\b(?:town|city|ort|wohnort|gemeinde|ville|commune|localit[eéà]|comune|citt[aà])\s*[:=]\s*\"?([A-ZÄÖÜÉÈ][\w\-éèäöüÀ-ÿ.]+(?:[\s-][A-ZÄÖÜ][\w\-éèäöü.]+)?)", text)
    if lab and not CITY_NOT.search(lab[1].strip(" .,\"")):
        return lab[1].strip(" .,\"")             # "Town: Luzern" says it outright
    c = _parse_city(text)
    return None if c and CITY_NOT.search(c.split()[0] if " " in c and CITY_NOT.search(c.split()[-1]) is None else c) else c


def _parse_city(text: str):
    m = re.search(r"\b[1-9]\d{3}\s+([A-ZÄÖÜÉÈ][\w\-éèäöüÀ-ÿ.]+(?:\s+(?:[A-ZÄÖÜ][\w\-éèäöü.]+|am|an|bei|im|sur|sous)){0,3})", text)
    if m:
        return m[1].strip(" .,")
    m = re.search(r"\b(?:nach|noch|in|à|a|to|zu|uf|uff|ga|go|auf)\s+([A-ZÄÖÜÉ][\w\-éèäöü]+(?:\s+[A-ZÄÖÜ][\w\-éèäöü]+)?)", text)
    if m and fold(m[1]) not in MONTHS:
        return m[1].strip(" .,")
    w = text.strip(" .,!?")
    if re.fullmatch(r"[A-ZÄÖÜÉÈ][\w\-éèäöü]+(?:[\s-][A-ZÄÖÜ][\w\-éèäöü]+)?", w):
        return w
    return None


def parse_franchise(text: str, child=False):
    t = words_to_digits(fold(text)).replace("'", "").replace("’", "")
    vals = [int(x) for x in re.findall(r"\b(\d{1,4})\b", t)]
    allowed = CHILD_FR if child else ADULT_FR
    ok = [v for v in vals if v in allowed]
    if re.search(r"\b(hochste|hoechste|maximal\w*|maximum|highest|la plus haute|massima)\b", t):
        return max(allowed)
    if re.search(r"\b(tiefste|niedrigste|minimal\w*|minimum|lowest|la plus basse|minima)\b", t):
        return min(allowed)
    return ok


def parse_direction(text: str):
    t = fold(text)
    if re.search(r"\b(erhoh\w*|hoher\w*|hoeher\w*|rauf|hinauf|increase|raise|higher|augmenter|plus haute|aumentare|piu alta)\b", t):
        return "up"
    if re.search(r"\b(senk\w*|tiefer\w*|niedriger\w*|runter|reduzier\w*|lower|decrease|reduce|baisser|reduire|plus basse|abbassare|ridurre|piu bassa)\b", t):
        return "down"
    return None


DOCS = {"tax": r"steuer|tax|impot|imposte|fiscal", "confirmation": r"bestatigung|bestaetigung|nachweis|attestation|confirmation|conferma",
        "card": r"karte|card|carte|tessera", "policy": r"police|polizze|policy|polizza"}


def parse_doc(text: str):
    t = fold(text)
    for k, p in DOCS.items():
        if re.search(p, t):
            return k
    return None


# ---------------------------------------------------------------- catalogue
def L(de, fr, en, it):
    return {"de": de, "fr": fr, "en": en, "it": it}


TASKS = {
    "franchise_change": dict(
        title=L("Franchise ändern", "Changer de franchise", "Change deductible", "Cambiare franchigia"),
        url=f"{CSS}/versicherung-anpassen/franchise-aendern.html",
        form=f"{CSS}/versicherung-anpassen/franchise-aendern/formular-franchise-aendern.html",
        mycss=f"{MYCSS}/entry/insurance/basic-insurance-mutation",
        trig=r"(franchise|franchigia|deductible)\w*\s+(\S+\s+){0,4}(vo|von|from|de|da)\s+\d+\s+(uf|auf|to|a|à)\s+\d+|(franchise|franchigia)\s+(\S+\s+){0,6}(ufe|abe|obe|uche|ache)\s*(tue|tuen|mache|setze)|franchise\w*\s+(\S+\s+){0,5}(andern|aendern|wechseln|erhohen|erhoehen|senken|anpassen|hoher|tiefer|reduzieren|change|changer|modifier|augmenter|baisser|cambiare|aumentare|ridurre|raise|lower|increase)|"
             r"(andern|aendern|wechseln|erhohen|erhoehen|senken|anpassen|change|changer|modifier|augmenter|baisser|cambiare|aumentare|ridurre|raise|lower|increase|hochsetzen|runtersetzen)\w*\s+(\S+\s+){0,5}(franchise|franchigia|deductible)|"
             r"(hohere|hoehere|tiefere|niedrigere|andere|neue|higher|lower|plus haute|plus basse|nouvelle)\s+(franchise|franchigia|deductible)",
        fields=["new_franchise", "direction"]),
    "address_change": dict(
        title=L("Adresse ändern", "Changer d'adresse", "Change address", "Cambiare indirizzo"),
        url=f"{CSS}/melden/adressaenderung.html", form=f"{CSS}/melden/adressaenderung/formular-adressaenderung.html",
        mycss=f"{MYCSS}/entry/profile/address-mutation",
        trig=r"umz+ieh\w*|zugl\w*|zuegl\w*|umgezogen|umzug|zugelt|zuglet|zugle|zuegle|ziehe?\s+(\S+\s+){0,5}(um|nach)|neue (adresse|wohnung)|adresse\w*\s*(\S+\s+){0,4}(andern|aendern|melden|wechseln|change|changer|cambiare)|"
             r"(andern|aendern|melden)\w*\s+(\S+\s+){0,4}adresse|demenag\w*|nouvelle adresse|changement d.adresse|trasloc\w*|nuovo indirizzo|moving|moved|new address|change (of )?address",
        fields=["move_date", "postcode", "city"]),
    "accident": dict(
        title=L("Unfall melden", "Annoncer un accident", "Report an accident", "Notificare un infortunio"),
        url=f"{CSS}/melden/unfall.html", form=f"{CSS}/melden/unfall.html", mycss=MYCSS,
        trig=r"\w+unfall\b|\bunfall\b|tombe\w*|blesse\w*|\bcaduto\b|unfall\w*\s*(\S+\s+){0,5}(melden|gemeldet|anmelden)|(melden|anmelden)\w*\s+(\S+\s+){0,5}unfall|hatte (\S+\s+){0,5}unfall|unfall gehabt|verunfallt|gestolpert|gestuerzt|gesturzt|ausgerutscht|"
             r"umgeknickt|beim (skifahren|velofahren|fussball|sport)|accident|bin (\S+\s+){0,5}(gefallen|hingefallen|umgefallen)|infortunio|incidente|broke my|gebrochen|verletzt",
        fields=["accident_date", "employed8h", "what"]),
    "cancel_insurer": dict(
        title=L("Krankenkasse wechseln / kündigen", "Résilier / changer de caisse", "Cancel / switch insurer", "Disdire / cambiare cassa"),
        url="https://www.priminfo.admin.ch", form=None, mycss=None,
        trig=r"kundig\w*|kuendig\w*|kasse wechseln|krankenkasse wechseln|versicherer wechseln|wechsle die kasse|zu einer anderen (kasse|krankenkasse)|andere krankenkasse|resili\w*|changer de caisse|disdett\w*|disdire|cancel my (insurance|policy)|switch (insurer|insurance|health)|(switch|change|wechseln|wechsle|wechsel|changer|cambiare)\w*\s+(\S+\s+){0,5}(insurer|krankenkasse|kasse|caisse|cassa|insurance company|health insurance)\b|(andere|neue|another|new|autre|nouvelle|altra|nuova)\s+(krankenkasse|kasse|caisse|cassa|insurer|health insurer)",
        fields=["insurance_kind"]),
    "model_change": dict(
        title=L("Versicherungsmodell wechseln", "Changer de modèle", "Change insurance model", "Cambiare modello"),
        url=f"{CSS}/versicherung-anpassen/versicherungsmodell-wechseln.html", form=None,
        mycss=f"{MYCSS}/entry/insurance/basic-insurance-mutation",
        trig=r"(modell|model|modele|modello)\w*\s+(\S+\s+){0,5}(wechseln|andern|aendern|change|changer|cambiare)|(wechseln|change|changer)\w*\s+(\S+\s+){0,5}(modell|model|hmo|telmed|hausarztmodell)|"
             r"\b(ins|in das|zum|auf das|aufs)\s+(hmo|telmed|hausarzt)-?\s*(modell)?",
        fields=[]),
    "doctor_change": dict(
        title=L("Hausarzt wechseln", "Changer de médecin de famille", "Change family doctor", "Cambiare medico di famiglia"),
        url=f"{CSS}/versicherung-anpassen/arzt-wechseln.html", form=None, mycss=MYCSS,
        trig=r"(hausarzt|arzt|arztin|praxis|doktor|medecin|medico|doctor)\w*\s+(\S+\s+){0,5}(wechseln|andern|aendern|changer|cambiare|change|switch)|neue[nr]? (hausarzt|hausarztin|arzt|praxis)|(change|switch) (my )?(family )?doctor",
        fields=[]),
    "order_doc": dict(
        title=L("Dokument bestellen", "Commander un document", "Order a document", "Ordinare un documento"),
        url=f"{CSS}/bestellen.html", form=None, mycss=MYCSS,
        trig=r"(steuer\w*|versicherungs?bestatigung|bestatigung|nachweis|versicherungskarte|versichertenkarte|karte|police|attestation|carte|tax statement|insurance card|certificate|tessera|polizza)\s*(\S+\s+){0,5}(bestell\w*|brauch\w*|verloren|anfordern|neu\w*|commander|besoin|perdu|need|order|lost|ordinare|bisogno|persa)|"
             r"(bestell\w*|brauch\w*|benotig\w*|verloren|commander|besoin|need|require|order|lost|ordinare|bisogno|serve)\s+(\S+\s+){0,5}(steuer\w*|bestatigung|nachweis|karte|police|attestation|carte|statement|card|certificate|tessera|polizza)",
        fields=["doc"]),
    "submit_bill": dict(
        title=L("Rechnung einreichen", "Envoyer une facture", "Submit a bill", "Inviare una fattura"),
        url=MYCSS, form=None, mycss=MYCSS,
        trig=r"rechnung\w*\s+(\S+\s+){0,5}(einreich\w*|einschick\w*|schicken|senden|hochlad\w*|zuruckfordern|ruckerstatt\w*)|(einreich\w*|einschick\w*|hochlad\w*)\s+(\S+\s+){0,5}rechnung|"
             r"envoyer (\S+\s+){0,4}facture|submit (\S+\s+){0,4}(bill|invoice|receipt)|inviare (\S+\s+){0,4}fattura|wie (bekomme|krieg) ich (das|mein) geld zuruck",
        fields=[]),
    "civil_status": dict(
        title=L("Zivilstand ändern", "Changer d'état civil", "Change civil status", "Cambiare stato civile"),
        url=f"{CSS}/melden/zivilstand.html", form=None, mycss=MYCSS,
        trig=r"geheiratet|heirate\w*|g?h[uü]e?r[ao]t\w*|gheirat\w*|matrimonio|wedding|epouse|sposo|geheiratet|heirate\w*|hochzeit|scheidung|geschieden|zivilstand|verheiratet|marie|mariage|divorc\w*|married|divorced|sposat\w*|divorziat\w*",
        fields=[]),
    "payout_account": dict(
        title=L("Auszahlungskonto angeben", "Indiquer le compte de versement", "Set payout account", "Indicare il conto"),
        url=f"{CSS}/melden/auszahlungskonto.html", form=None, mycss=MYCSS,
        trig=r"(konto|iban|bankverbindung|bankkonto|compte|account|conto)\w*\s+(\S+\s+){0,5}(andern|aendern|angeben|melden|neu\w*|wechsel\w*|changer|change|update|cambiare)|neue[sn]? (konto|bankkonto|iban|bankverbindung)|new (bank )?account|nouveau compte",
        fields=[]),
    "death": dict(
        title=L("Todesfall melden", "Annoncer un décès", "Report a death", "Notificare un decesso"),
        url=f"{CSS}/melden/todesfall-melden.html", form=None, mycss=None,
        trig=r"(ist|sind) (\S+\s+){0,5}(gestorben|verstorben)|todesfall|verstorbene?n?|est decede|est mort|passed away|has died|died|e morto|e morta|deceduto|deceduta",
        fields=[]),
    "pause_insurance": dict(
        title=L("Grundversicherung pausieren (Militär)", "Suspendre l'assurance (service militaire)", "Pause basic insurance (military)", "Sospendere l'assicurazione (militare)"),
        url=f"{CSS}/versicherung-anpassen/sistierung-militaer.html", form=None, mycss=MYCSS,
        trig=r"(militar|militaer|rekrutenschule|\brs\b|zivildienst|service militaire|servizio militare|military service|servizio civile|service civil)\w*.*(\d+|zwei|drei|vier|funf|sechs|achtzehn|dix|venti|diciotto)\s*(wochen|woche|monate|tage|weeks|months|days|semaines|mois|jours|settimane|mesi|giorni)|(militar|militaer|\brs\b|militaire|militare|military)\w*.*(krankenkasse|versicherung|assurance|assicurazione|cassa malati|insurance)|(militar|militaer|rekrutenschule|\brs\b|zivildienst|service militaire|servizio militare|military service)\w*.*(pausier|sistier|unterbrech|suspend|sospend|aussetz)|(pausier|sistier|suspend|sospend|aussetz)\w*\s+(\S+\s+){0,5}(versicherung|assurance|insurance|assicurazione)",
        fields=[]),
}

ACTION = re.compile(r"\b(mochte|moechte|will|wott|wett|muss|mues|chan|kann|wie|hilf|help|want|need|would like|voudrais|veux|dois|comment|vorrei|voglio|devo|come)\b")


# ---------------------------------------------------------------- what the agent says
ASK = {
    "new_franchise_child": L("Auf welche Franchise möchten Sie für Ihr Kind wechseln? Für Kinder gibt es 0, 100, 200, 300, 400, 500 oder 600 Franken.",
                             "Quelle franchise souhaitez-vous pour votre enfant ? Pour les enfants : 0, 100, 200, 300, 400, 500 ou 600 francs.",
                             "Which deductible would you like for your child? For children: 0, 100, 200, 300, 400, 500 or 600 francs.",
                             "Quale franchigia desidera per suo figlio? Per i bambini: 0, 100, 200, 300, 400, 500 o 600 franchi."),
    "new_franchise": L("Auf welche Franchise möchten Sie wechseln? Für Erwachsene gibt es 300, 500, 1000, 1500, 2000 oder 2500 Franken.",
                       "Quelle nouvelle franchise souhaitez-vous ? Pour les adultes : 300, 500, 1000, 1500, 2000 ou 2500 francs.",
                       "Which deductible would you like? For adults: 300, 500, 1000, 1500, 2000 or 2500 francs.",
                       "Quale nuova franchigia desidera? Per gli adulti: 300, 500, 1000, 1500, 2000 o 2500 franchi."),
    "direction": L("Welche Franchise haben Sie heute? Dann sehe ich, ob es eine Erhöhung oder eine Senkung ist, dafür gelten andere Fristen.",
                   "Quelle est votre franchise actuelle ? Cela me dit s'il s'agit d'une hausse ou d'une baisse, les délais sont différents.",
                   "What is your current deductible? That tells me whether it is an increase or a decrease; the deadlines differ.",
                   "Qual è la sua franchigia attuale? Così vedo se è un aumento o una riduzione: le scadenze sono diverse."),
    "move_date": L("Ab wann gilt die neue Adresse? Ein ungefähres Datum reicht.", "À partir de quelle date la nouvelle adresse est-elle valable ?",
                   "From what date does the new address apply?", "Da quando vale il nuovo indirizzo?"),
    "postcode": L("Wie lautet die Postleitzahl der neuen Wohnadresse? Strasse und Hausnummer tippen Sie nachher selbst ins Formular.",
                  "Quel est le numéro postal de la nouvelle adresse ? La rue, vous la saisirez vous-même dans le formulaire.",
                  "What is the postcode of the new address? You will type the street into the form yourself.",
                  "Qual è il numero postale del nuovo indirizzo? La via la inserirà lei nel modulo."),
    "city": L("Und der Ort?", "Et la localité ?", "And the town?", "E la località?"),
    "accident_date": L("Wann ist der Unfall passiert?", "Quand l'accident s'est-il produit ?", "When did the accident happen?", "Quando è successo l'infortunio?"),
    "employed8h": L("Arbeiten Sie mindestens 8 Stunden pro Woche bei einem Arbeitgeber? Dann ist nämlich dessen Unfallversicherung zuständig.",
                    "Travaillez-vous au moins 8 heures par semaine pour un employeur ? Dans ce cas, c'est son assurance-accidents qui est compétente.",
                    "Do you work at least 8 hours a week for one employer? If so, the employer's accident insurance is responsible.",
                    "Lavora almeno 8 ore alla settimana per un datore di lavoro? In tal caso è competente la sua assicurazione infortuni."),
    "what": L("Was ist passiert, kurz in einem Satz? Zum Beispiel: beim Skifahren gestürzt, Handgelenk verletzt.",
              "Que s'est-il passé, en une phrase ?", "What happened, in one sentence?", "Cosa è successo, in una frase?"),
    "insurance_kind": L("Geht es um die Grundversicherung oder um eine Zusatzversicherung?",
                        "S'agit-il de l'assurance de base ou d'une assurance complémentaire ?",
                        "Is it about basic insurance or a supplementary insurance?", "Si tratta dell'assicurazione di base o di una complementare?"),
    "doc": L("Welches Dokument brauchen Sie: Steuerausweis, Versicherungsbestätigung, Versicherungskarte oder die Police?",
             "De quel document avez-vous besoin : attestation fiscale, attestation d'assurance, carte d'assuré ou police ?",
             "Which document do you need: tax statement, insurance confirmation, insurance card or the policy?",
             "Di quale documento ha bisogno: attestato fiscale, conferma d'assicurazione, tessera o polizza?"),
}
LABEL = {"new_franchise": L("Neue Franchise", "Nouvelle franchise", "New deductible", "Nuova franchigia"),
         "direction": L("Änderung", "Changement", "Change", "Modifica"),
         "move_date": L("Gültig ab", "Valable dès", "Valid from", "Valido dal"),
         "postcode": L("PLZ", "NPA", "Postcode", "NPA"), "city": L("Ort", "Localité", "Town", "Località"),
         "accident_date": L("Unfalldatum", "Date de l'accident", "Date of accident", "Data"),
         "employed8h": L("≥ 8 Std./Woche angestellt", "Employé ≥ 8 h/sem.", "Employed ≥ 8 h/week", "Impiegato ≥ 8 h/sett."),
         "what": L("Hergang", "Déroulement", "What happened", "Dinamica"),
         "insurance_kind": L("Versicherung", "Assurance", "Insurance", "Assicurazione"),
         "doc": L("Dokument", "Document", "Document", "Documento")}
DOC_NAME = {"tax": L("Steuerausweis", "attestation fiscale", "tax statement", "attestato fiscale"),
            "confirmation": L("Versicherungsbestätigung", "attestation d'assurance", "insurance confirmation", "conferma d'assicurazione"),
            "card": L("Versicherungskarte", "carte d'assuré", "insurance card", "tessera d'assicurato"),
            "policy": L("Police", "police", "policy", "polizza")}
DOC_URL = {"tax": f"{CSS}/bestellen/steuerbestaetigung-bestellen.html", "confirmation": f"{CSS}/bestellen/bestaetigung-bestellen.html",
           "card": f"{CSS}/bestellen/versicherungskarte-bestellen.html", "policy": f"{CSS}/bestellen/police-bestellen.html"}

T = {
    "start": L("Gern helfe ich Ihnen, {title} zu erledigen. ", "Je vous aide volontiers : {title}. ", "Happy to help you with this: {title}. ", "Volentieri l'aiuto: {title}. "),
    "privacy": L("Bitte nennen Sie mir keine Kunden- oder Versichertennummer; die tippen Sie im Formular selbst ein. ",
                 "Ne me donnez pas votre numéro de client ; vous le saisirez vous-même dans le formulaire. ",
                 "Please don't tell me your customer number; you'll type it into the form yourself. ",
                 "Non mi dica il numero cliente: lo inserirà lei nel modulo. "),
    "readback": L("Ich fasse zusammen: {items}. Stimmt das so?", "Je résume : {items}. C'est correct ?", "Let me sum up: {items}. Is that right?", "Riassumo: {items}. È corretto?"),
    "fix": L("Was soll ich korrigieren?", "Que dois-je corriger ?", "What should I correct?", "Cosa devo correggere?"),
    "cancelled": L("In Ordnung, ich habe das abgebrochen. Wie kann ich sonst helfen?", "D'accord, j'ai annulé. Comment puis-je vous aider ?",
                   "Okay, I've cancelled that. How else can I help?", "Va bene, ho annullato. Come posso aiutarla?"),
    "notunderstood": L("Das habe ich nicht ganz verstanden. ", "Je n'ai pas bien compris. ", "I didn't quite get that. ", "Non ho capito bene. "),
    "resume": L(" Zurück zu Ihrem Anliegen: ", " Pour revenir à votre demande : ", " Back to your request: ", " Tornando alla sua richiesta: "),
    "need": L("Im Formular tragen Sie selbst Ihre Kundennummer und Ihr Geburtsdatum ein, oder Sie melden sich in myCSS an. Mir sagen Sie diese Angaben bitte nicht.",
              "Dans le formulaire, vous saisissez vous-même votre numéro de client et votre date de naissance, ou vous vous connectez à myCSS. Ne me les dites pas.",
              "In the form you enter your customer number and date of birth yourself, or you log in to myCSS. Please don't tell them to me.",
              "Nel modulo inserisce lei stesso il numero cliente e la data di nascita, oppure accede a myCSS. Non me li dica, per favore."),
    "done": L(" Ich habe Ihnen die Angaben als Zusammenfassung bereitgelegt und den Link zum Formular angezeigt. Absenden tun Sie selbst. Telefonisch: " + PHONE + ".",
              " J'ai préparé le résumé et affiché le lien vers le formulaire. L'envoi, c'est vous qui le faites. Par téléphone : " + PHONE + ".",
              " I've prepared the summary and shown the link to the form. You submit it yourself. By phone: " + PHONE + ".",
              " Ho preparato il riepilogo e mostrato il link al modulo. L'invio lo fa lei. Per telefono: " + PHONE + "."),
}
T["street"] = L("Strasse und Hausnummer notiere ich bewusst nicht, die tippen Sie direkt ins Formular. ",
                "Je ne note volontairement pas la rue ; vous la saisirez directement dans le formulaire. ",
                "I deliberately don't note the street; you type it straight into the form. ",
                "Non annoto volutamente la via: la inserisce lei nel modulo. ")
T["switch"] = L("Gut, wir lassen «{old}» und machen das andere. ", "D'accord, on laisse « {old} » de côté. ",
                "Okay, let's leave '{old}' and do this instead. ", "Va bene, lasciamo «{old}». ")
CANCEL = re.compile(r"\b(abbrechen|abbruch|vergiss es|vergessen sie|lass(en sie)? (es|das)|stopp|doch nicht|egal|cancel|never ?mind|forget it|annuler|laisse(z)? tomber|lascia stare|annulla)\b")


def _fmt_date(d: dt.date) -> str:
    return d.strftime("%d.%m.%Y")


def _fmt(field, v, lang):
    if v is None:
        return "–"
    if field in ("move_date", "accident_date"):
        return _fmt_date(dt.date.fromisoformat(v))
    if field == "new_franchise":
        return f"CHF {v}"
    if field == "direction":
        return L("Erhöhung", "hausse", "increase", "aumento")[lang] if v == "up" else L("Senkung", "baisse", "decrease", "riduzione")[lang]
    if field == "employed8h":
        return L("ja", "oui", "yes", "sì")[lang] if v else L("nein", "non", "no", "no")[lang]
    if field == "doc":
        return DOC_NAME[v][lang]
    if field == "insurance_kind":
        return L("Grundversicherung", "assurance de base", "basic insurance", "assicurazione di base")[lang] if v == "basic" else L("Zusatzversicherung", "complémentaire", "supplementary", "complementare")[lang]
    return str(v)


# ---------------------------------------------------------------- understanding: rules first, Apertus when unsure
TASK_DESC = {
    "franchise_change": "change/raise/lower the deductible (Franchise) for next year",
    "address_change": "moving house / new address inside Switzerland (NOT leaving Switzerland or moving abroad: that is none)",
    "accident": "had an accident or injury and wants to report it or know who handles it",
    "cancel_insurer": "cancel the insurance or switch to another health insurer",
    "model_change": "switch insurance model (family doctor, HMO, telemedicine, standard)",
    "doctor_change": "change the registered family doctor or practice",
    "order_doc": "needs a document: tax statement, insurance confirmation, insurance card, policy copy",
    "submit_bill": "wants to send in a medical bill for reimbursement",
    "civil_status": "got married, divorced or separated",
    "payout_account": "change the bank account for payouts",
    "death": "an insured person has died",
    "pause_insurance": "military or civil service: pause basic insurance",
}


LAST_ALSO = [None]   # second task Apertus heard in the last routed utterance (read right after route_task)
T_MORE = L(" Sie hatten noch «{t}» erwähnt. Sollen wir das auch gleich erledigen?", " Vous aviez aussi mentionné « {t} ». On s'en occupe aussi ?",
           " You also mentioned '{t}'. Shall we do that too?", " Ha menzionato anche «{t}». Lo facciamo subito?")
T_BYE = L("Gern geschehen. Kann ich sonst noch etwas für Sie tun?", "Avec plaisir. Puis-je faire autre chose pour vous ?",
          "You're welcome. Is there anything else I can do for you?", "Prego. Posso fare altro per lei?")
THANKS = re.compile(r"^\W*(danke|merci|thanks|thank you|grazie|ok|okay|alles klar|super|perfekt|parfait|perfetto|great|perfect)\b[\w\s,!.]{0,40}$")


def route_task(text: str, context: str = "", use_model=True):
    """Returns (task id or None, "do" | "ask"). Apertus decides; the regex rules are the fallback."""
    if use_model and llm.configured() and len(text.split()) >= 2:
        obj, meta = llm.chat_json(
            "You route callers of a Swiss health insurer's voice assistant (any language or Swiss German dialect).\n"
            + (f"Earlier in the call the caller said: \"{context[-400:]}\"\n" if context else "")
            + f"Caller now says: \"{BIRTH.sub('[birth date]', text)}\"\n"
            "Self-service tasks:\n" + "\n".join(f"- {k}: {v}" for k, v in TASK_DESC.items()) +
            "\nDecide:\n"
            "task = the task id if the caller is in one of these situations or wants one of these things done, else none.\n"
            "mode = do if they want to get it done / report it / ask how to do it / give their details; "
            "mode = ask if they ONLY want information about a rule, deadline, cost or coverage, or want advice on which option to pick.\n"
            "Questions about what something is, whether something is covered, or how costs work are task none. "
            "A caller who gives a bill amount and/or their deductible to find out how much they pay wants a calculation: task none.\n"
            "also = a second, different task id if the caller clearly mentions two things to do, else none.\n"
            'Reply JSON {"task": "<id or none>", "mode": "do|ask", "also": "<id or none>"}.', max_tokens=50, model=llm.FAST_MODEL)
        if obj is not None:
            k = obj.get("task")
            mode = "ask" if obj.get("mode") == "ask" else "do"
            if ADVICE.search(fold(text)) or ANGRY.search(fold(text)) or is_ask(text):
                mode = "ask"   # phrased as a question about rules: answer it (with sources), then offer the task
            also = obj.get("also")
            LAST_ALSO[0] = also if (also in TASKS and also != k) else None
            return (k if k in TASKS else None), mode
    k = find_task(text, use_model=False)
    return k, ("ask" if k and is_ask(text) else "do")


def extract(task, text, st, lang, context=""):
    """Apertus reads the caller's words (with recent context); code parsers fill gaps; code validates everything."""
    model = _extract_model(task, (context + " . " + text) if context else text, st, lang) if len(text.split()) >= 2 else {}
    rules = _extract_rules(task, text, st)
    out = dict(rules)
    out.update({k: v for k, v in model.items() if k not in rules or k in ("what", "move_date", "accident_date", "postcode")})
    return out


def switch_to(text: str, st: dict):
    """Inside a task: does the caller now want a different task? Rules first, Apertus for longer free speech."""
    if len(text.split()) < 3 or (st.get("stage") == "confirm" and parse_yes_no(text) is not None and len(text.split()) < 5):
        return None
    if _extract_rules(st["id"], text, st):
        return None                      # they are answering the current form
    k = find_task(text, use_model=len(text.split()) >= 5 and st.get("asking") not in ("what",))
    return k if k and k != st["id"] else None


def find_task(text: str, use_model=True):
    t = fold(text)
    hits = [k for k, v in TASKS.items() if re.search(v["trig"], t)]
    if hits:
        # an accident report beats "address" etc.; death beats everything
        order = ["death", "accident", "cancel_insurer", "address_change", "franchise_change", "model_change",
                 "doctor_change", "payout_account", "civil_status", "pause_insurance", "order_doc", "submit_bill"]
        return sorted(hits, key=order.index)[0]
    if use_model and llm.configured() and len(t.split()) >= 3 and not is_ask(text):
        desc = {
            "franchise_change": "change/raise/lower/pick a new deductible (Franchise) for next year",
            "address_change": "moving house / new address",
            "accident": "had an accident or injury (fall, sports, bike, slipped) and wants to report it or know who pays",
            "cancel_insurer": "cancel the insurance or switch to another health insurer",
            "model_change": "switch insurance model (family doctor, HMO, telemedicine, standard)",
            "doctor_change": "change the registered family doctor or practice",
            "order_doc": "needs a document: tax statement/certificate, insurance confirmation, insurance card, policy copy",
            "submit_bill": "wants to send in / submit a medical bill for reimbursement",
            "civil_status": "got married, divorced or separated",
            "payout_account": "change the bank account for payouts",
            "death": "an insured person has died",
            "pause_insurance": "military or civil service: pause basic insurance",
        }
        obj, _ = llm.chat_json(
            "You route callers of a Swiss health insurer's voice assistant. Caller said: \"" + text + "\"\n"
            "Self-service tasks:\n" + "\n".join(f"- {k}: {v}" for k, v in desc.items()) +
            "\nIf the caller wants to DO one of these or is in one of these situations, answer its id. "
            "If they only ask how a rule, cost or coverage works (e.g. what a deductible is, whether something is covered, why premiums rise), "
            "or give amounts to calculate a bill, answer none.\n"
            'Reply JSON {"task": "<id or none>"}.', max_tokens=30, model=llm.FAST_MODEL)
        k = (obj or {}).get("task")
        if k in TASKS:
            return k
    return None


def _clean_what(text):
    """Keep the description, drop the question tail ("..., wie melde ich das?") and the lead-in about who I am."""
    from .guardrails import redact
    text = redact(BIRTH.sub(" ", text))
    text = re.sub(r"(?i)\b(kunden\w*|versicherten\w*|numero cliente|num[eé]ro de client|customer number|client number|policy number|insurance number)\b[^,.;]*", " ", text)
    text = re.sub(r"\d[\d ]{5,}\d", " ", text)   # no long digit runs in a free-text field, ever
    parts = [p.strip() for p in re.split(r"[,;?]|\bund\b(?=\s+(wie|was|wo)\b)", text) if p and p.strip()]
    keep = [p for p in parts if not PROCEDURAL.search(fold(p)) and not re.match(r"(wie|was|wo|how|what|comment|come)\b", fold(p))]
    return (" ".join(keep) or text).strip(" .")[:140]


def _extract_rules(task, text, st):
    """Fill as many fields as the text contains. Returns dict of new values (validated)."""
    out, f = {}, TASKS[task]["fields"]
    if "new_franchise" in f:
        vals = parse_franchise(text, child=st.get("child"))
        d = parse_direction(text)
        corr = re.search(r"\b(sondern|but|mais|ma|lieber|eher|rather|plutot|piuttosto|korrektur|sorry|pardon|scusi)\b", fold(text))
        if isinstance(vals, list) and len(vals) >= 2 and (corr or st.get("stage") == "confirm"):
            vals = [vals[-1]]  # the caller corrected themselves: the last amount counts
        if isinstance(vals, list) and len(vals) >= 2 and "new_franchise" not in out:
            # several amounts: the one after "auf/uf/to/à" is the new one, the one after "habe/ha/jetzt" the current one
            tt = words_to_digits(fold(text)).replace("'", "")
            # "from a 2500 ... to 300": the English article "a" is not the French "à" when "from/von" comes right before
            new_m = next((m for m in re.finditer(r"\b(auf|uf|to|a|à|zu|nach|su)\s+(\d{1,4})\b", tt)
                          if not re.search(r"\b(from|von|vo|de|da)\s*$", tt[:m.start()])), None)
            cur_m = re.search(r"\b(habe|hab|ha|han|jetzt|aktuell|momentan|currently|have|ai|ho|adesso|von|vo|from|de|da)\s+(?:\S+\s+){0,2}?(\d{1,4})\b", tt)
            if new_m and int(new_m[2]) in vals:
                out["new_franchise"] = int(new_m[2])
                if cur_m and int(cur_m[2]) in vals and int(cur_m[2]) != int(new_m[2]):
                    out["_current"] = int(cur_m[2])
                vals = []
        if isinstance(vals, int):
            out["new_franchise"] = vals
            nums = [int(x) for x in re.findall(r"\b(\d{1,4})\b", words_to_digits(fold(text)).replace("'", ""))
                    if int(x) in (CHILD_FR if st.get("child") else ADULT_FR)]
            if nums and nums[0] != vals:   # "the highest one, I have 1000 now": the number is the current one
                out["_current"] = nums[0]
        elif len(vals) >= 2 and re.search(r"\b(von|vo|from|de|da)\b.*\b(auf|uf|to|a|à)\b", fold(text)):
            out["direction"] = "up" if vals[1] > vals[0] else "down"
            out["new_franchise"] = vals[1]
        elif len(vals) == 1:
            is_current = re.search(r"\b(habe|hab|ha|han|jetzt|jetz|aktuell|momentan|derzeit|heute|bisher|currently|now|have|actuellement|j.ai|ai|maintenant|attualmente|adesso|ora|ho)\b", fold(text)) \
                and not re.search(r"\b(auf|uf|to|a|à|neu\w*|new|nouvelle|nuova|mochte|moechte|will|wott|want|voudrais|vorrei)\b", fold(text))
            if is_current or (st["fields"].get("new_franchise") is not None and st.get("asking") == "direction"):
                out["_current"] = vals[0]
            else:
                out["new_franchise"] = vals[0]
        if d:
            out["direction"] = d
    if "move_date" in f:
        d = parse_date(text, future=True)
        if d and plausible("move_date", d):
            out["move_date"] = d.isoformat()
        pc = parse_postcode(text)
        if pc:
            out["postcode"] = pc
        c = parse_city(text)
        if c and (pc or st.get("asking") == "city" or re.search(r"\b(nach|noch|in|à|to|uf|uff|ga|go)\s", text)):
            out["city"] = c
    if "accident_date" in f:
        d = parse_date(text, future=False)
        if d and plausible("accident_date", d):
            out["accident_date"] = d.isoformat()
        if st.get("asking") == "employed8h":
            yn = parse_yes_no(text)
            if yn is not None:
                out["employed8h"] = yn
        if re.search(r"\b(arbeitslos|ohne arbeit|pensioniert|rentner\w*|student\w*|studier\w*|nicht angestellt|selbstandig|selbststandig|retired|unemployed|retraite|chomage|disoccupat\w*|pensionat\w*)\b", fold(text)):
            out["employed8h"] = False
        if re.search(r"\b(\d{2,3})\s?(%|prozent|percent|pour ?cent|per ?cento)", fold(text)) and re.search(r"(arbeit|work|travail|lavor|job|stelle|pensum|angestellt|employ)", fold(text)) \
                or re.search(r"\b(teilzeit|vollzeit|full.?time|part.?time|plein temps|temps partiel|tempo pieno|angestellt bei|employed)\b", fold(text)) and not re.search(r"student", fold(text)):
            out["employed8h"] = True
        if st.get("asking") == "what" and len(text.split()) >= 2:
            out["what"] = _clean_what(text)
        elif re.search(r"(geprellt|gestuerzt|gesturzt|gestolpert|ausgerutscht|umgeknickt|gebrochen|verletzt|verstaucht|gefallen|tombe|cass|broke|fell|slipped|sprained|caduto|rotto)", fold(text)):
            out["what"] = _clean_what(text)
    if "insurance_kind" in f:
        t = fold(text)
        if re.search(r"\bgrund\w*|basic|de base|di base|obligator\w*|kvg|lamal", t):
            out["insurance_kind"] = "basic"
        elif re.search(r"zusatz\w*|complementaire|supplementary|complementare|vvg|spital ?zusatz|zahn ?zusatz", t):
            out["insurance_kind"] = "supplementary"
    if "doc" in f:
        d = parse_doc(text)
        if d:
            out["doc"] = d
    return out


def _extract_model(task, text, st, lang):
    """Apertus reads free speech for the field we're asking; code validates the result."""
    need = [x for x in TASKS[task]["fields"] if st["fields"].get(x) is None]
    if not need or not llm.configured():
        return {}
    if task == "franchise_change" and st.get("current") is None:
        need = need + ["current_franchise"]
    spec = {"current_franchise": "integer CHF the caller has today", "new_franchise": "integer CHF, one of 300,500,1000,1500,2000,2500 (children 0-600)",
            "direction": '"up" or "down" (raise or lower the deductible)', "move_date": "ISO date YYYY-MM-DD",
            "postcode": "4-digit Swiss postcode", "city": "town name", "accident_date": "ISO date YYYY-MM-DD",
            "employed8h": "true/false: works >= 8 hours per week for one employer", "what": "short description",
            "insurance_kind": '"basic" or "supplementary"', "doc": '"tax", "confirmation", "card" or "policy"'}
    obj, _ = llm.chat_json(
        f"Today is {today().isoformat()}. A caller is filling in a Swiss health-insurance form by voice. "
        f"The assistant just asked for: {st.get('asking') or 'nothing yet'}. The caller said: \"{BIRTH.sub('[birth date removed]', text)}\"\n"
        "Extract only values the caller clearly stated. Fields: " + "; ".join(f"{k}: {spec[k]}" for k in need) +
        "\nOmit fields that were not stated. Never guess. Reply JSON object.", max_tokens=120, model=llm.FAST_MODEL)
    out = {}
    for k, v in (obj or {}).items():
        if k not in need or v in (None, "", "null"):
            continue
        try:
            if k == "current_franchise" and int(v) in (CHILD_FR if st.get("child") else ADULT_FR) and str(int(v)) in words_to_digits(fold(text)):
                out["_current"] = int(v)
            elif k == "new_franchise" and int(v) in (CHILD_FR if st.get("child") else ADULT_FR):
                out[k] = int(v)
            elif k == "direction" and v in ("up", "down"):
                out[k] = v
            elif k in ("move_date", "accident_date"):
                d = dt.date.fromisoformat(str(v))
                if not plausible(k, d):
                    continue
                if abs((d - today()).days) < 400:
                    out[k] = d.isoformat()
            elif k == "postcode" and re.fullmatch(r"[1-9]\d{3}", str(v)) and (str(v) in text or str(v) in spoken_digits(text)):
                out[k] = str(v)
            elif k == "city" and isinstance(v, str) and len(v.strip()) >= 3 and fold(v)[:4] in fold(text) and fold(v) not in ("to", "nach", "in"):
                out[k] = v.strip()
            elif k == "employed8h" and isinstance(v, bool):
                out[k] = v
            elif k == "what" and isinstance(v, str) and (st.get("asking") == "what" or re.search(
                    r"(sturz|gesturzt|gestuerzt|gefallen|verletzt|gebrochen|verstaucht|ausgerutscht|umgeknickt|fell|fall|slipped|broke|sprain|injur|hurt|tombe|chute|blesse|foul|cass|caduto|rotto|scivol|ferit)", fold(v))):
                out[k] = _clean_what(v)
            elif k == "insurance_kind" and v in ("basic", "supplementary"):
                out[k] = v
            elif k == "doc" and v in DOCS:
                out[k] = v
        except (ValueError, TypeError):
            pass
    return out


# ---------------------------------------------------------------- outcome logic (deadlines in code)
def _result(task, f, lang):
    now = today()
    if task == "franchise_change":
        up = f.get("direction") == "up"
        cut = last_working_day(now.year, 12 if up else 11)
        nxt = dt.date(now.year + 1, 1, 1)
        if now <= cut:
            msg = L(f"Eine {'Erhöhung' if up else 'Senkung'} müssen Sie bis zum letzten Arbeitstag im {'Dezember' if up else 'November'} melden, also bis {_fmt_date(cut)}. Das klappt noch: Die neue Franchise gilt ab {_fmt_date(nxt)}.",
                    f"Une {'hausse' if up else 'baisse'} doit être annoncée jusqu'au dernier jour ouvrable de {'décembre' if up else 'novembre'}, soit le {_fmt_date(cut)}. C'est encore possible : la nouvelle franchise s'applique dès le {_fmt_date(nxt)}.",
                    f"An {'increase' if up else 'decrease'} must be reported by the last working day of {'December' if up else 'November'}, i.e. {_fmt_date(cut)}. You're still in time: the new deductible applies from {_fmt_date(nxt)}.",
                    f"Un {'aumento' if up else 'riduzione'} va comunicato entro l'ultimo giorno lavorativo di {'dicembre' if up else 'novembre'}, cioè il {_fmt_date(cut)}. È ancora possibile: vale dal {_fmt_date(nxt)}.")[lang]
            ok = True
        else:
            cut2 = last_working_day(now.year + 1, 11)
            msg = L(f"Eine Senkung müssen Sie bis zum letzten Arbeitstag im November melden. Diese Frist ({_fmt_date(cut)}) ist vorbei. Frühestens möglich: melden bis {_fmt_date(cut2)}, gültig ab 01.01.{now.year + 2}.",
                    f"Une baisse doit être annoncée jusqu'au dernier jour ouvrable de novembre. Ce délai ({_fmt_date(cut)}) est passé. Au plus tôt : annoncer d'ici le {_fmt_date(cut2)}, valable dès le 01.01.{now.year + 2}.",
                    f"A decrease must be reported by the last working day of November. That deadline ({_fmt_date(cut)}) has passed. Earliest option: report by {_fmt_date(cut2)}, valid from 01.01.{now.year + 2}.",
                    f"Una riduzione va comunicata entro l'ultimo giorno lavorativo di novembre. Il termine ({_fmt_date(cut)}) è scaduto. Al più presto: entro il {_fmt_date(cut2)}, valida dal 01.01.{now.year + 2}.")[lang]
            ok = False
        msg += " " + L("Welche Franchise für Sie passt, entscheiden Sie selbst; vergleichen können Sie neutral auf priminfo.ch.",
                       "Le choix de la franchise vous appartient ; comparaison neutre sur priminfo.ch.",
                       "Which deductible suits you is your decision; you can compare neutrally on priminfo.ch.",
                       "La scelta spetta a lei; confronto neutrale su priminfo.ch.")[lang]
        return msg, ok
    if task == "address_change":
        return L("Am neuen Wohnort kann sich die Prämie der Grundversicherung ändern; dann erhalten Sie eine neue Police.",
                 "La prime de l'assurance de base peut changer au nouveau domicile ; vous recevez alors une nouvelle police.",
                 "The basic-insurance premium can change at your new place of residence; you will then receive a new policy.",
                 "Al nuovo domicilio il premio può cambiare; riceverà allora una nuova polizza.")[lang], True
    if task == "accident":
        if f.get("employed8h"):
            return L("Weil Sie mindestens 8 Stunden pro Woche angestellt sind, ist die Unfallversicherung Ihres Arbeitgebers zuständig (UVG), auch für Freizeitunfälle. Melden Sie den Unfall bitte Ihrem Arbeitgeber, nicht der Krankenkasse.",
                     "Comme vous travaillez au moins 8 heures par semaine, c'est l'assurance-accidents de votre employeur (LAA) qui est compétente, aussi pour les accidents non professionnels. Annoncez l'accident à votre employeur.",
                     "Because you work at least 8 hours a week, your employer's accident insurance (UVG) is responsible, also for leisure accidents. Please report the accident to your employer, not to the health insurer.",
                     "Poiché lavora almeno 8 ore alla settimana, è competente l'assicurazione infortuni del datore di lavoro (LAINF), anche per gli infortuni nel tempo libero. Lo comunichi al datore di lavoro.")[lang], False
        return L("Weil Sie nicht über einen Arbeitgeber gegen Unfall versichert sind, deckt die Grundversicherung den Unfall. Melden Sie ihn mit dem Unfallformular der CSS; dafür gelten Franchise und Selbstbehalt.",
                 "Comme vous n'êtes pas assuré contre les accidents par un employeur, l'assurance de base couvre l'accident. Annoncez-le avec le formulaire d'accident de la CSS ; franchise et quote-part s'appliquent.",
                 "Because you are not insured against accidents through an employer, basic insurance covers it. Report it with the CSS accident form; deductible and retention fee apply.",
                 "Poiché non è assicurato contro gli infortuni tramite un datore di lavoro, copre l'assicurazione di base. Lo notifichi con il modulo infortuni CSS; si applicano franchigia e aliquota.")[lang], True
    if task == "cancel_insurer":
        if f.get("insurance_kind") == "supplementary":
            return L("Bei Zusatzversicherungen gelten die Kündigungsfristen aus Ihrem Vertrag (Allgemeine Versicherungsbedingungen); die kann ich nicht für Sie prüfen. Bitte schauen Sie in Ihre Police oder rufen Sie den Kundendienst an.",
                     "Pour les complémentaires, les délais dépendent de votre contrat ; je ne peux pas les vérifier. Consultez votre police ou appelez le service clientèle.",
                     "For supplementary insurance the notice periods are in your contract; I can't check them for you. Please see your policy or call customer service.",
                     "Per le complementari valgono i termini del contratto; non posso verificarli. Consulti la polizza o chiami il servizio clienti.")[lang], False
        nov30 = dt.date(now.year, 11, 30)
        if now <= nov30:
            return L(f"Für einen Wechsel der Grundversicherung per Ende Jahr muss Ihre Kündigung bis spätestens {_fmt_date(nov30)} bei der Krankenkasse eintreffen, am besten eingeschrieben.",
                     f"Pour changer d'assurance de base à la fin de l'année, la résiliation doit parvenir à la caisse au plus tard le {_fmt_date(nov30)}, idéalement en recommandé.",
                     f"To switch basic insurance at the end of the year, your cancellation must reach the insurer by {_fmt_date(nov30)}, ideally by registered mail.",
                     f"Per cambiare a fine anno la disdetta deve arrivare entro il {_fmt_date(nov30)}, meglio per raccomandata.")[lang], True
        return L(f"Für einen Wechsel per Ende Jahr muss die Kündigung bis 30. November bei der Kasse eintreffen. Für dieses Jahr ist diese Frist vorbei; der nächste ordentliche Termin ist ein Wechsel per 31.12.{now.year + 1} mit Kündigung bis 30.11.{now.year + 1}. Ob es für Sie eine frühere Möglichkeit gibt, klärt der Kundendienst.",
                 f"Pour changer à la fin de l'année, la résiliation doit arriver avant le 30 novembre. Ce délai est passé pour cette année ; prochaine échéance ordinaire : changement au 31.12.{now.year + 1}, résiliation d'ici le 30.11.{now.year + 1}. Le service clientèle vous dira s'il existe une possibilité plus tôt.",
                 f"To switch at year end, the cancellation must arrive by 30 November. That deadline has passed for this year; the next regular date is a switch on 31.12.{now.year + 1}, cancelling by 30.11.{now.year + 1}. Customer service can tell you whether an earlier option applies to you.",
                 f"Per cambiare a fine anno la disdetta deve arrivare entro il 30 novembre. Per quest'anno è scaduto; prossima scadenza ordinaria: cambio al 31.12.{now.year + 1}, disdetta entro il 30.11.{now.year + 1}. Il servizio clienti le dirà se esiste una possibilità prima.")[lang], False
    return "", True


NAV = {
    "model_change": L("Das Versicherungsmodell wechseln Sie online oder in myCSS. Je nach Modell gelten andere Regeln, zum Beispiel immer zuerst Hausarzt oder Telefonberatung. Welches Modell für Sie passt, entscheiden Sie selbst.",
                      "Vous changez de modèle en ligne ou dans myCSS. Les règles varient selon le modèle. Le choix vous appartient.",
                      "You change the insurance model online or in myCSS. Each model has its own rules, e.g. always calling your family doctor or a telemedicine line first. Which model suits you is your decision.",
                      "Il modello si cambia online o in myCSS. Ogni modello ha regole proprie. La scelta spetta a lei."),
    "doctor_change": L("Ihre Hausarztpraxis können Sie jederzeit online oder in myCSS wechseln. Halten Sie Namen und Ort der neuen Praxis bereit.",
                       "Vous pouvez changer de médecin de famille à tout moment en ligne ou dans myCSS. Ayez le nom et le lieu du cabinet sous la main.",
                       "You can change your family doctor at any time online or in myCSS. Have the name and town of the new practice ready.",
                       "Può cambiare medico di famiglia in qualsiasi momento online o in myCSS."),
    "submit_bill": L("Rechnungen reichen Sie am einfachsten in der myCSS-App ein: Rechnung fotografieren, hochladen, und Sie sehen sofort, was die CSS zahlt. Wenn Sie mir Betrag und Ihre Franchise nennen, rechne ich Ihnen vorab aus, was ungefähr auf Sie zukommt.",
                     "Le plus simple : photographiez la facture dans l'app myCSS et envoyez-la ; vous voyez tout de suite ce que la CSS paie. Donnez-moi le montant et votre franchise, je vous fais une estimation.",
                     "The easiest way is the myCSS app: photograph the bill, upload it, and you see straight away what CSS pays. Tell me the amount and your deductible and I'll estimate your share.",
                     "Il modo più semplice è l'app myCSS: fotografi la fattura e la carichi. Mi dica importo e franchigia e le faccio una stima."),
    "civil_status": L("Eine Heirat, Scheidung oder Trennung melden Sie online mit dem Formular Zivilstand oder in myCSS. Halten Sie das Datum der Änderung bereit.",
                      "Annoncez un mariage ou un divorce en ligne (formulaire état civil) ou dans myCSS.",
                      "Report a marriage, divorce or separation online with the civil-status form or in myCSS. Have the date of the change ready.",
                      "Comunichi matrimonio o divorzio online o in myCSS."),
    "payout_account": L("Ein neues Auszahlungskonto geben Sie aus Sicherheitsgründen selbst im Formular oder in myCSS an. Bitte nennen Sie mir Ihre IBAN nicht.",
                        "Pour des raisons de sécurité, indiquez le nouveau compte vous-même dans le formulaire ou dans myCSS. Ne me donnez pas votre IBAN.",
                        "For security, enter a new payout account yourself in the form or in myCSS. Please don't tell me your IBAN.",
                        "Per sicurezza inserisca lei il nuovo conto nel modulo o in myCSS. Non mi dica l'IBAN."),
    "death": L("Das tut mir sehr leid. Einen Todesfall können Sie online mit dem Formular Todesfall melden; die CSS beendet dann die Versicherung und schickt die Schlussabrechnung. Wenn Sie lieber mit einem Menschen sprechen: " + PHONE + ".",
               "Toutes mes condoléances. Vous pouvez annoncer un décès en ligne ; la CSS met fin à l'assurance et envoie le décompte final. Pour parler à quelqu'un : " + PHONE + ".",
               "I'm very sorry for your loss. You can report a death online with the form; CSS then ends the insurance and sends the final statement. If you'd rather speak to a person: " + PHONE + ".",
               "Le mie condoglianze. Può notificare un decesso online; la CSS chiude l'assicurazione. Per parlare con una persona: " + PHONE + "."),
    "pause_insurance": L("Wenn Sie mehr als 60 Tage am Stück Militär- oder Zivildienst leisten, deckt die Militärversicherung; die Grundversicherung kann dann pausiert werden. Das melden Sie online mit Ihrem Marschbefehl.",
                         "Pour un service militaire de plus de 60 jours consécutifs, l'assurance militaire couvre ; l'assurance de base peut être suspendue. Annoncez-le en ligne avec votre ordre de marche.",
                         "If you serve more than 60 consecutive days of military or civilian service, military insurance covers you and basic insurance can be paused. Report it online with your marching orders.",
                         "Per un servizio militare di oltre 60 giorni consecutivi copre l'assicurazione militare; l'assicurazione di base può essere sospesa."),
}


# ---------------------------------------------------------------- the dialogue step
def card(task, st, lang, status):
    tk = TASKS[task]
    url = DOC_URL.get(st["fields"].get("doc")) if task == "order_doc" else (tk.get("form") or tk["url"])
    return {"id": task, "title": tk["title"][lang], "status": status, "url": url, "mycss": tk.get("mycss"),
            "fields": [{"id": k, "label": LABEL[k][lang], "value": _fmt(k, st["fields"].get(k), lang),
                        "filled": st["fields"].get(k) is not None} for k in tk["fields"]]}


def _next_field(task, f):
    for k in TASKS[task]["fields"]:
        if f.get(k) is None:
            return k
    return None


DEADLINE_Q = re.compile(r"\b(bis wann|bis wenn|wann (muss|mues)|frist|by when|deadline|until when|jusqu.(a|à) quand|quand dois|delai|entro quando|scadenza|termine)\b")
T_DEADLINE = L("Zur Frist: Eine tiefere Franchise melden Sie bis 30. November schriftlich, eine höhere bis zum letzten Arbeitstag im Dezember; sie gilt ab 1. Januar.",
               "Le délai : une franchise plus basse se demande par écrit jusqu'au 30 novembre, une plus haute jusqu'au dernier jour ouvrable de décembre ; elle vaut dès le 1er janvier.",
               "On the deadline: a lower deductible must be requested in writing by 30 November, a higher one by the last working day of December; it applies from 1 January.",
               "Per la scadenza: una franchigia più bassa va chiesta per iscritto entro il 30 novembre, una più alta entro l'ultimo giorno lavorativo di dicembre; vale dal 1° gennaio.")


def start(task, text, lang, sess, context=""):
    said = fold((context or "") + " " + text)
    kid = re.search(r"\b(kind|kinder|chind|chinder|tochter|tochta|tochterli|toechterli|sohn|suhn|buebe?|meitschi|child|children|daughter|son|kid|baby|"
                    r"enfant|fille|fils|figli[oa]?|bambin[oa])\b", said)
    age = re.search(r"\b(\d{1,2})[- ]?(jahr\w*|jahrig\w*|johrig\w*|jaehrig\w*|years?[- ]old|ans|anni)\b", said)
    kid = kid or (age and int(age[1]) < 18)
    st = {"id": task, "fields": {}, "asking": None, "stage": "collect", "child": bool(sess.get("slots", {}).get("child") or kid),
          "misses": 0}
    tk = TASKS[task]
    head = T["start"][lang].format(title=tk["title"][lang])
    if not tk["fields"]:
        st["stage"] = "done"
        return head + NAV[task][lang] + " " + T["need"][lang], st, card(task, st, lang, "ready")
    # what the caller says now counts first; earlier turns only fill gaps, read by Apertus (it can tell which date
    # belongs to which topic), never by the plain parsers
    st["fields"].update(_extract_rules(task, text, st))
    if len(text.split()) >= 5 and _next_field(task, st["fields"]):
        extra = _extract_model(task, text, st, lang)
        st["fields"].update({k: v for k, v in extra.items() if st["fields"].get(k) is None})
    if context and _next_field(task, st["fields"]):
        extra = _extract_model(task, context + " . " + text, st, lang)
        st["fields"].update({k: v for k, v in extra.items() if st["fields"].get(k) is None and k != "what"})
    out = _advance(task, st, lang, head)
    if task == "franchise_change" and DEADLINE_Q.search(said) and not re.search(r"(?i)novemb|30\.11", out[0]):
        out = _advance(task, st, lang, head + T_DEADLINE[lang] + " ")   # "bis wann?" is answered, not skipped
    return out


def _advance(task, st, lang, head=""):
    f = st["fields"]
    if "_current" in f:
        st["current"] = f.pop("_current")
    if task == "franchise_change" and st.get("current") is not None and f.get("new_franchise") is not None:
        if f["new_franchise"] == st["current"]:
            f["new_franchise"] = None
            st["asking"] = "new_franchise"
            return head + L("Diese Franchise haben Sie bereits. Auf welche möchten Sie wechseln?", "Vous avez déjà cette franchise. Laquelle souhaitez-vous ?",
                            "You already have that deductible. Which one would you like?", "Ha già questa franchigia. Quale desidera?")[lang], st, card(task, st, lang, "collecting")
        f["direction"] = "up" if f["new_franchise"] > st["current"] else "down"
    # the highest or lowest level can only be a raise or a cut: no need to ask what they have today
    if task == "franchise_change" and f.get("new_franchise") is not None and not f.get("direction"):
        levels = CHILD_FR if st.get("child") else ADULT_FR
        if f["new_franchise"] == max(levels):
            f["direction"] = "up"
        elif f["new_franchise"] == min(levels):
            f["direction"] = "down"
    if task == "franchise_change" and f.get("direction") and f.get("new_franchise") is None and st.get("current") is not None:
        pass  # direction known from current + wish; still need the new amount
    nxt = _next_field(task, f)
    if task == "accident" and f.get("employed8h") is True:
        nxt = None  # the employer's insurer handles it: no CSS form, no description needed
    if task == "cancel_insurer" and f.get("insurance_kind"):
        nxt = None
    if nxt:
        st["asking"] = nxt
        q = ASK["new_franchise_child"] if (nxt == "new_franchise" and st.get("child")) else ASK[nxt]
        return head + q[lang], st, card(task, st, lang, "collecting")
    msg, ok = _result(task, f, lang)
    if task == "order_doc":
        msg = L(f"Die {_fmt('doc', f['doc'], lang)} können Sie online bestellen, ohne Login mit Kundennummer und Geburtsdatum, oder in myCSS herunterladen.",
                f"Vous pouvez commander {_fmt('doc', f['doc'], lang)} en ligne ou la télécharger dans myCSS.",
                f"You can order the {_fmt('doc', f['doc'], lang)} online, or download it in myCSS.",
                f"Può ordinare {_fmt('doc', f['doc'], lang)} online o scaricarla in myCSS.")[lang]
    if not ok:
        st["stage"] = "done"
        return head + msg, st, card(task, st, lang, "blocked")
    items = ", ".join(f"{LABEL[k][lang]}: {_fmt(k, f.get(k), lang)}" for k in TASKS[task]["fields"] if f.get(k) is not None)
    st["stage"], st["asking"], st["result"] = "confirm", None, msg
    return head + msg + " " + T["readback"][lang].format(items=items), st, card(task, st, lang, "confirm")


def step(text, st, lang, context=""):
    """One caller turn inside an active task. Returns (reply text, task state or None when finished, card, kind)."""
    task, t = st["id"], fold(text)
    if CANCEL.search(t):
        return T["cancelled"][lang], None, card(task, st, lang, "cancelled"), "cancelled"
    if st["stage"] == "confirm":
        yn = parse_yes_no(text)
        new = extract(task, text, {**st, "asking": None}, lang) if (yn is not True or len(text.split()) > 4) else {}
        new.pop("_current", None) if yn is True else None
        # repeating the read-back value ("2500", "ja, 2500") means yes, not a new answer
        if yn is None and new and all(st["fields"].get(k) == v for k, v in new.items() if not k.startswith("_")):
            yn, new = True, {}
        if new and any(st["fields"].get(k) != v for k, v in new.items() if not k.startswith("_")) and not (yn is True and all(
                st["fields"].get(k) == v for k, v in new.items() if k in ("new_franchise", "postcode", "move_date", "accident_date"))):
            st["fields"].update(new)  # "nein, 2500" is a correction, not a refusal
            msg, s2, c = _advance(task, st, lang)
            return msg, s2, c, "collect"
        if yn is None and "what" in TASKS[task]["fields"] and len(text.split()) >= 2:
            st["fields"]["what"] = (st["fields"].get("what", "") + "; " + _clean_what(text)).strip("; ")[:180]
            msg, s2, c = _advance(task, st, lang)
            return msg, s2, c, "collect"
        if yn is True:
            st["stage"] = "done"
            return (T["need"][lang] + T["done"][lang]), st, card(task, st, lang, "ready"), "done"
        if yn is False:
            st["stage"], st["asking"] = "fix", None
            return T["fix"][lang], st, card(task, st, lang, "collecting"), "collect"
        return T["readback"][lang].format(items=", ".join(f"{LABEL[k][lang]}: {_fmt(k, st['fields'].get(k), lang)}" for k in TASKS[task]["fields"] if st["fields"].get(k) is not None)), st, card(task, st, lang, "confirm"), "collect"
    if st["stage"] == "fix" and re.search(r"\b(nichts|nuet|nut|nix|gar nichts|alles (passt|stimmt|korrekt|richtig)|passt (so|alles)|stimmt (so|alles)|so belassen|rien|tout est (bon|correct|juste)|nothing|all (good|correct|fine)|it'?s (fine|correct)|niente|tutto (giusto|corretto|ok))\b", fold(text)):
        st["stage"] = "done"   # "nothing to correct, all fine" = confirmation
        return (T["need"][lang] + T["done"][lang]), st, card(task, st, lang, "ready"), "done"
    if st["stage"] == "fix":
        new = extract(task, text, {**st, "asking": None, "fields": {}}, lang)
        if new:
            st["fields"].update(new); st["stage"] = "collect"
            msg, s2, c = _advance(task, st, lang)
            return msg, s2, c, "collect"
        if re.search(r"(strasse|straße|weg|gasse|platz|rue|chemin|avenue|via|street|road|hausnummer|\b\d+[a-z]?\b)", fold(text)):
            st["stage"] = "confirm"
            items = ", ".join(f"{LABEL[k][lang]}: {_fmt(k, st['fields'].get(k), lang)}" for k in TASKS[task]["fields"] if st["fields"].get(k) is not None)
            return T["street"][lang] + T["readback"][lang].format(items=items), st, card(task, st, lang, "confirm"), "collect"
        return T["notunderstood"][lang] + T["fix"][lang], st, card(task, st, lang, "collecting"), "collect"
    # collecting
    new = extract(task, text, st, lang)
    if not new:
        st["misses"] = st.get("misses", 0) + 1
        if st["misses"] >= 3:
            return L("Ich komme hier nicht weiter. Ich verbinde Sie gern mit dem Kundendienst: " + PHONE + ".",
                     "Je n'arrive pas à avancer. Le service clientèle peut vous aider : " + PHONE + ".",
                     "I'm not getting anywhere. Customer service can help: " + PHONE + ".",
                     "Non riesco ad andare avanti. Il servizio clienti può aiutarla: " + PHONE + ".")[lang], None, card(task, st, lang, "handover"), "handover"
        return T["notunderstood"][lang] + ASK.get(st.get("asking") or _next_field(task, st["fields"]) or "", {}).get(lang, T["fix"][lang]), st, card(task, st, lang, "collecting"), "collect"
    st["misses"] = 0
    st["fields"].update(new)
    msg, s2, c = _advance(task, st, lang)
    return msg, s2, c, "collect" if s2["stage"] != "done" else "done"


PROCEDURAL = re.compile(r"\b(wie (kann|muss|soll|mache|melde|bestelle|bekomme|krieg|gehe)|was (muss|soll) ich|wo (kann|muss) ich|wie (gaht|goht|mach)|"
                        r"how (do|can|should) i|what do i (do|need)|where (do|can) i|comment (puis|dois|faire|on)|que dois-je|ou puis-je|"
                        r"come (posso|devo|faccio)|cosa devo|dove posso|wie ich \w+( \w+){0,4} (muss|kann|soll|melde)|was mue?ss? ich|wie mue?ss? ich|what (should|must) i|devo fare)\b")


QSTART = re.compile(r"^\s*(bis wann|wann|welche\w*|was|wie ?viel\w*|wieso|warum|weshalb|gibt es|git es|kann ich|chan i|darf ich|muss ich|mues i|stimmt es|ist es|isch|zahlt|ubernimmt|"
                    r"how much|how long|when|which|what|why|can i|do i|does|is it|is there|are there|quand|quel\w*|combien|pourquoi|est-ce|puis-je|dois-je|y a-t-il|"
                    r"quando|qual\w*|quanto|perche|posso|devo|c.e)\b")
WANT = re.compile(r"\b(mochte|moechte|will|wott|wett|want|wanna|would like|voudrais|veux|vorrei|voglio|hilf|helfen|help|aidez|aider|aiutami|aiutarmi|aiuto|bitte|please|erledigen)\b")
HELPME = re.compile(r"\b(konnen sie|chond sie|chasch|can you|could you|pouvez.vous|tu peux|potete|puo|può|potrebbe)\b.{0,30}\b(help\w*|helf\w*|hilf\w*|aid\w*|aiut\w*|guide|fuhren|begleit\w*|erledig\w*|melden|report|annonc\w*|segnal\w*)")


ANGRY = re.compile(r"\b(betrug|abzocke|unverschamt|frechheit|skandal|total unzufrieden|scam|rip.?off|arnaque|scandale|truffa|vergogna)\b")
UNDERSTAND = re.compile(r"\b(versteh\w*|verstoh\w*|begreif\w*|erklar\w*|erklaer\w*|wissen|compren\w*|comprend\w*|savoir|expliqu\w*|understand\w*|explain\w*|know|capi\w*|sapere|spiega\w*)\b")
ADVICE = re.compile(r"\b(lohnt|lohnts|soll ich|sollte ich|wurden sie|was empfehlen|worth it|should i|vaut.il|devrais.je|conviene|dovrei)\b")
# "warum / Gründe / ob ich … sollte": the caller weighs the option, they do not ask to have it done (any language)
WHY = re.compile(r"\b(warum|wieso|weshalb|grund|grunde|gruende|grunden|vor.? ?und nachteile?|sinnvoll|uberleg\w*|ueberleg\w*|"
                 r"ob ich \w+( \w+){0,3} (sollte|soll|muss)|why|reasons?|pros and cons|pourquoi|raisons?|avantages?|"
                 r"perche|motivi|vantaggi|conviene)\b")


def is_ask(text: str) -> bool:
    """A question about how things work (answer it), as opposed to a request to get something done.
    Spoken transcripts often lack '?', so a sentence that opens with a question word counts too."""
    t = fold(text)
    if PROCEDURAL.search(t) or HELPME.search(t):
        return False
    if ANGRY.search(t) or ADVICE.search(t) or UNDERSTAND.search(t):
        return True
    sentences = [x.strip() for x in re.split(r"[.!?;]+|,\s*(?=(?:und|aber|and|but|et|mais|e|ma)\b)", t) if x.strip()]
    if any(QSTART.match(x) for x in sentences):
        return True
    return text.strip().endswith("?") and not WANT.search(t)


def looks_like_question(text: str) -> bool:
    t = fold(text)
    return text.strip().endswith("?") and bool(re.search(r"\b(was|wie|warum|wieso|wann|gilt|zahlt|muss|kann|what|how|why|when|does|do i|is|quoi|comment|pourquoi|est-ce|che|come|perche|quando)\b", t)) \
        and not re.search(r"\b(stimmt|richtig|correct)\b", t)


FIND_NUMBER = re.compile(r"\b(wo finde|wo find|wie finde|wo steht|where (do i|can i) find|where is|how do i (find|log|sign)|ou (trouver|je trouve)|ou se trouve|dove (trovo|si trova)|come (trovo|accedo)|"
                         r"anmelden|einloggen|login|log in|sign in|registrier\w*|se connecter|connexion|accedere|kein(en)? zettel|nicht zur hand|vergessen|forgot|oublie|dimenticat\w*)\b")
LINK_ASK = re.compile(r"\b(link|url|web ?address|webadresse|adresse web|internetadresse|lien|indirizzo web|formular|formulaire|form|modulo|website|webseite|site)\b")
T_FIND = L("Die 8-stellige Kundennummer steht auf Ihrer Versicherungskarte und auf Ihrer Police. Für myCSS registrieren Sie sich einmal auf css.ch/mycss; "
           "ohne Login geht das Formular mit Kundennummer und Geburtsdatum. Bitte nennen Sie mir die Nummer nicht, tippen Sie sie selbst ein.",
           "Le numéro de client à 8 chiffres figure sur votre carte d'assuré et sur votre police. Pour myCSS, inscrivez-vous une fois sur css.ch/mycss ; "
           "sans connexion, le formulaire demande numéro de client et date de naissance. Ne me donnez pas le numéro : saisissez-le vous-même.",
           "Your 8-digit customer number is on your insurance card and your policy. For myCSS you register once at css.ch/mycss; "
           "without logging in, the form asks for customer number and date of birth. Please don't tell me the number: type it in yourself.",
           "Il numero cliente a 8 cifre è sulla tessera d'assicurato e sulla polizza. Per myCSS si registra una volta su css.ch/mycss; "
           "senza login il modulo chiede numero cliente e data di nascita. Non mi dica il numero: lo inserisca lei.")
T_LINK = L("Hier ist der Link zum Formular: {url}", "Voici le lien vers le formulaire : {url}", "Here is the link to the form: {url}", "Ecco il link al modulo: {url}")
