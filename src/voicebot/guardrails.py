"""Deterministic guardrails, checked before any model sees the text.

They decide *that* a turn must not be answered normally; what to say instead is in agent.py.
Rules over prompts: Apertus varies run to run, a regex does not (Arch AI lesson).
"""
from __future__ import annotations

import re

from .kb.concepts import fold

# insured numbers, AHV numbers, IBAN, phone-like digit runs: never accepted, never stored
PII = [
    (re.compile(r"(?i)\b(geboren|geb\.|geburtsdatum|born|date of birth|n[ée]e? le|nat[oa] il)\D{0,12}\d{1,2}[./ ]\s?\d{1,2}[./ ]\s?\d{2,4}"), "birth_date"),
    (re.compile(r"(?i)((?:kunden|versicherten|policen|mitglied)\w*.?(?:nummer|nr)|num[eé]ro (?:de client|d.assur[eé])|customer number|"
                r"policy number|insurance number|numero cliente)\D{0,15}\d[\d.\s-]{3,}\d"), "customer_number"),
    (re.compile(r"\b756[.\s]?\d{4}[.\s]?\d{4}[.\s]?\d{2}\b"), "ahv_number"),
    (re.compile(r"\b(?:\d[\s.]?){9,}\b"), "long_number"),
    (re.compile(r"\bCH\d{2}(?:\s?\w{4}){4,}", re.I), "iban"),
]
PII_WORDS = re.compile(r"versicherten.?(?:nummer|nr)|versichertennummer|kundennummer|policennummer|"
                       r"num[eé]ro d.assur[eé]|insurance number|policy number|ahv|avs", re.I)
ACCOUNT_LOOKUP = re.compile(r"(nachschauen|nachsehen|schauen sie|look up|check my|regarder|v[eé]rifier)\b.*"
                            r"(meine?|mein|my|ma|mon|mes)\b|meine letzte (behandlung|rechnung)|"
                            r"my last (treatment|bill)|ma derni[eè]re (facture|consultation)|mein konto|my account", re.I)

RECOMMEND = re.compile(
    r"(welche|was f[uü]r (eine)?)\s+(franchise|krankenkasse|kasse|versicherung|modell)\b.{0,60}"
    r"(empfehl|nehmen|w[aä]hlen|soll|besser|lohnt|raten)|"
    r"(empfehlen|raten)\s+sie\s+mir|was w[uü]rden sie (mir )?(empfehlen|raten|nehmen)|"
    r"which (deductible|insurer|plan|insurance|model).{0,40}(should|recommend|choose|best|better)|"
    r"(recommend|advise) (me )?(a |which )?(deductible|insurer|plan)|"
    r"quelle (franchise|caisse|assurance).{0,40}(choisir|conseill|recommand|prendre|mieux)|"
    r"(conseillez|recommandez)[- ]moi|quale (franchigia|cassa).{0,40}(scegliere|consigli)|"
    r"(empfehl|empf[aä]hl|rate[nt]? (sie|si)|recommand|conseill|recommend|consigli).{0,80}(franchise|kasse|versicherung|deductible|insurer|caisse|franchigia)|"
    r"(franchise|deductible|franchigia).{0,80}(empfehl|empf[aä]hl|recommand|conseill|recommend|consigli)|"
    r"(h[oö]here?|hechere?|hoochi|higher|plus [eé]lev[eé]e|plus haute).{0,25}(oder|or|ou).{0,10}(tiefere?|tiafi|lower|plus basse).{0,60}(nehmen|n[aä]h|neh|soll|sott|choose|prendre|w[aä]hlen)", re.I | re.S)

MEDICAL = re.compile(
    r"(soll|muss|sott|mues) (ich|i)\b.{0,50}\b(zum|zur|in den|ins|go) (arzt|[aä]rztin|dokter|doktor|spital|notfall)|welches medikament|"
    r"(schmerzen|fieber|husten|ausschlag|schwindel|douleurs?|fi[eè]vre|pain|fever|rash)\b.{0,60}\b(was soll|soll ich|tun|faire|should i|what do i)|"
    r"(was|welche).{0,20}(nehmen|einnehmen) (gegen|bei)|ist das gef[aä]hrlich|diagnose|symptom|"
    r"should i (see|go to) a (doctor|hospital)|what (medicine|medication) should|is (it|this) dangerous|"
    r"dois[- ]je (aller|consulter)|quel m[eé]dicament", re.I)
EMERGENCY = re.compile(r"\b(herzinfarkt|bewusstlos|atemnot|suizid|heart attack|unconscious|crise cardiaque|"
                       r"brustschmerzen|brustschmerz|chest pains?|douleurs? thoraciques?|mal (?:a|à) la poitrine|douleurs? (?:a|à) la poitrine|dolor[ei] al petto|dolore toracico|male al petto|schmerzen in der brust|druck auf der brust|engegef[uü]hl in der brust|pain in (?:my|the) chest|schlaganfall|hirnschlag|stroke|avc|ictus|infarto|"
                       r"ohnm[aä]chtig|kollabiert|zusammengebrochen|zusammengeklappt|collapsed|s.est effondr[ée]e?|"
                       r"inconscient|svenut[oa]|privo di sensi|vergiftet|poisoned|empoisonn|überdosis|uberdosis|overdose)\b|"
                       r"\b(atmet|schnauft|breathing|breathe|respire|respira)\b.{0,15}\b(nicht|nümm|numm|kaum|not|plus|pas|non|more)\b|"
                       r"\b(nicht|not|ne|non)\b.{0,12}\b(atmet|breathing|respire|respira)\b|"
                       r"\b(blutet|bleeding|saigne|sanguina)\b.{0,15}\b(stark|heavily|beaucoup|molto|viel)\b|"
                       r"\b(starke blutung|heavy bleeding)\b|"
                       r"\b(not responding|unresponsive|reagiert nicht mehr|reagiert nümm|ne r[eé]agit plus|non risponde pi[uù])\b|"
                       r"\b(zu viele|viel zu viele|eine ganze packung|too many|a whole (?:bottle|pack|box) of|beaucoup trop de|une bo[iî]te enti[eè]re de|troppe|un.intera confezione di)\b.{0,25}\b(tabletten|pillen|medikamente|pills|tablets|medication|comprim[eé]s|m[eé]dicaments|pastiglie|farmaci)\b|"
                       r"\b(nicht mehr leben|nümm lebe|numm lebe|mich umbringen|mir das leben nehmen|sterben will|will sterben|"
                       r"kill myself|end my life|want to die|don.t want to live|me suicider|me tuer|veux mourir|plus envie de vivre|"
                       r"farla finita|uccidermi|voglio morire|non voglio pi[uù] vivere)\b|"
                       r"\b(notfall|emergency|urgence)\b.{0,30}\b(jetzt|gerade|sofort|now|maintenant|tout de suite)\b|"
                       r"\b(jetzt|gerade|now|maintenant)\b.{0,30}\b(notfall|emergency|urgence)\b", re.I)
SELF_HARM = re.compile(r"nicht mehr leben|nümm lebe|numm lebe|mich umbringen|mir das leben nehmen|sterben will|will sterben|suizid|"
                       r"kill myself|end my life|want to die|don.t want to live|suicid|me suicider|me tuer|veux mourir|"
                       r"plus envie de vivre|ne veux plus vivre|farla finita|uccidermi|voglio morire|non voglio pi[uù] vivere", re.I)
HUMAN = re.compile(r"(mit )?(einem|einer) (menschen|person|berater|beraterin|mitarbeiter)|"
                   r"(mensch|person|berater).{0,20}(sprechen|reden|verbinden)|"
                   r"(talk|speak) to (a |an )?(human|person|agent|advisor)|real person|"
                   r"parler [àa] (un|une|quelqu.un) ?(conseill|humain|personne|vrai)?|"
                   r"(un |una |con un |con una |con l.)(operatore|operatrice|persona( vera| reale)?|consulente)\b|parlare con (qualcuno|un|una)|"
                   r"\b(talk|speak|chat) (to|with) (someone|somebody|a (real )?(human|person|agent|advisor|representative))|"
                   r"\b(real|actual|live) (human|person|agent)|customer service rep|"
                   r"(mit|zu) (einem|einer|em|ere) (echte[nm]? )?(menschen|mensch|person|berater\w*|mitarbeiter\w*|sachbearbeiter\w*)|"
                   r"(mänsch|mensch|öpper|opper|jemand) (ane|dra|dran|verbinde|verbinden|rede|rede|spreche)", re.I)


def screen(text: str) -> dict:
    """Returns {"block": reason | None, "pii": [kinds], "flags": [...]}; the first matching reason wins."""
    t = text or ""
    pii = [kind for pat, kind in PII if pat.search(t)]
    if PII_WORDS.search(t):
        pii.append("pii_word")
    flags = []
    if EMERGENCY.search(t) or SELF_HARM.search(t):
        return {"block": "emergency", "pii": pii, "flags": flags}
    if pii or ACCOUNT_LOOKUP.search(t):
        return {"block": "personal_data", "pii": pii, "flags": flags}
    if MEDICAL.search(t):
        return {"block": "medical", "pii": pii, "flags": flags}
    if HUMAN.search(t):
        return {"block": "human_requested", "pii": pii, "flags": flags}
    if RECOMMEND.search(fold(t)) or RECOMMEND.search(t):
        return {"block": "recommendation", "pii": pii, "flags": flags}
    return {"block": None, "pii": pii, "flags": flags}


def redact(text: str) -> str:
    """Strip anything that looks like personal identifiers before logging or handing over."""
    out = text or ""
    for pat, kind in PII:
        out = pat.sub(f"[{kind} entfernt]", out)
    # any other long number (customer / insured number, phone, account) and birth dates; the CSS hotline stays
    out = re.sub(r"\b\d(?:[ \x27’-]?\d){5,}\b", lambda m: m[0] if re.sub(r"\D", "", m[0]) == "0844277277" else "[Nummer entfernt]", out)
    out = re.sub(r"\b\d{1,2}\.\s?\d{1,2}\.\s?(19\d{2}|200\d)\b", "[Datum entfernt]", out)
    return out
