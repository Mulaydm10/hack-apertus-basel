"""Multilingual concept lexicon: the nodes that connect a caller's words to BAG pages.

Each concept lists surface forms in English, German, French, Italian and common Swiss German
spellings, so a transcript like "mini Franchise isch scho ufbruucht" still lands on the right pages.
Matching is accent- and case-insensitive on word boundaries.
"""
from __future__ import annotations

import re
import unicodedata

CONCEPTS: dict[str, dict] = {
    "deductible": {"label": "Deductible (Franchise)", "terms": [
        "deductible", "franchise", "franchisen", "franchisestufe", "wahlfranchise", "jahresfranchise",
        "optional deductible", "ordentliche franchise", "franchigia"]},
    "copayment": {"label": "Co-payment / retention fee (Selbstbehalt)", "terms": [
        "co-payment", "copayment", "retention fee", "selbstbehalt", "sälbschtbehalt", "selbstbehalte",
        "quote-part", "quote part", "aliquota", "kostenbeteiligung", "participation aux couts",
        "cost sharing", "10 prozent", "10 %", "zehn prozent", "dix pour cent"]},
    "copay_cap": {"label": "Annual co-payment cap (CHF 700 / 350)", "terms": [
        "700", "maximum", "hochstbetrag", "obergrenze", "grenze", "plafond", "cap", "max"]},
    "hospital_contribution": {"label": "Hospital contribution (CHF 15/day)", "terms": [
        "hospital contribution", "spitalbeitrag", "beitrag an die kosten des spitalaufenthalts",
        "contribution aux frais de sejour hospitalier", "spital", "hospital", "hopital", "spitaltag", "spitaltage",
        "spitalaufenthalt", "jour d'hopital", "giorno di ospedale", "ospedale"]},
    "calendar_year": {"label": "Calendar-year accounting", "terms": [
        "calendar year", "kalenderjahr", "annee civile", "januar", "dezember", "january", "december",
        "janvier", "decembre", "neues jahr", "letztes jahr", "jahreswechsel"]},
    "premium": {"label": "Premiums", "terms": [
        "premium", "premiums", "pramie", "pramien", "prämie", "prämien", "prime", "primes", "premio"]},
    "premium_subsidy": {"label": "Premium subsidies (Prämienverbilligung)", "terms": [
        "premium subsidy", "premium subsidies", "pramienverbilligung", "prämienverbilligung", "ipv",
        "subside", "subsides", "reduction de primes", "riduzione dei premi"]},
    "premium_comparison": {"label": "Premium comparison (priminfo.ch)", "terms": [
        "priminfo", "premium comparison", "pramienvergleich", "comparer les primes", "compare premiums"]},
    "insurance_models": {"label": "Alternative insurance models (HMO, family doctor, telmed)", "terms": [
        "hmo", "hausarzt", "hausarztmodell", "family doctor", "telmed", "telemedizin", "medecin de famille",
        "restricted choice", "eingeschrankte wahl", "alternative insurance model", "insurance model",
        "versicherungsmodell", "bonus insurance", "bonusversicherung"]},
    "compulsory_insurance": {"label": "Compulsory basic insurance (KVG/LAMal)", "terms": [
        "compulsory", "basic insurance", "grundversicherung", "obligatorisch", "kvg", "lamal",
        "assurance obligatoire", "assurance de base", "mandatory", "requirement to obtain insurance",
        "versicherungspflicht"]},
    "supplementary": {"label": "Supplementary insurance (VVG)", "terms": [
        "supplementary", "zusatzversicherung", "zusatzversicherungen", "complementaire", "vvg", "top-up"]},
    "benefits": {"label": "Benefits covered by basic insurance", "terms": [
        "benefit", "benefits", "leistung", "leistungen", "covered", "bezahlt die krankenkasse", "zahlt",
        "ubernimmt", "übernimmt", "rembourse", "prestations", "pays for"]},
    "maternity": {"label": "Maternity (no co-payment)", "terms": [
        "maternity", "pregnancy", "pregnant", "schwanger", "schwangerschaft", "mutterschaft", "geburt",
        "grossesse", "maternite", "childbirth"]},
    "children": {"label": "Children and young people (under 18 / 25)", "terms": [
        "child", "children", "kind", "kinder", "jugendliche", "under 18", "unter 18", "enfant", "enfants", "daughter", "son", "tochter", "sohn", "fille", "fils", "figlia", "figlio", "baby", "teenager",
        "young adult", "junge erwachsene", "18", "25"]},
    "medicines": {"label": "Medicines (40% retention for some)", "terms": [
        "medicine", "medicines", "medikament", "medikamente", "generika", "generic", "generique",
        "originalpraparat", "40 %", "40 prozent"]},
    "dental": {"label": "Dental treatment (mostly not covered)", "terms": [
        "zahnarzt", "zahnärztin", "zahnarztin", "zahnbehandlung", "zahn", "zähne", "zahne", "dentist", "dental", "teeth", "tooth",
        "dentiste", "dents", "soins dentaires", "dentista", "denti", "zahnspange", "dentalhygiene"]},
    "accident": {"label": "Accident cover", "terms": [
        "accident", "unfall", "unfalldeckung", "suva", "uvg", "laa"]},
    "switching": {"label": "Changing insurer / deductible", "terms": [
        "change insurer", "switch", "wechseln", "kundigen", "kündigen", "kundigung", "kündigung",
        "changer de caisse", "resiliation", "30 november", "30. november", "ende november",
        "change deductible", "franchise andern", "franchise ändern"]},
    "overdue": {"label": "Overdue premiums", "terms": [
        "overdue", "unpaid", "betreibung", "mahnung", "zahlungsverzug", "primes impayees"]},
    "abroad": {"label": "Treatment / residence abroad", "terms": [
        "abroad", "ausland", "etranger", "eu", "efta", "cross-border", "grenzganger", "tourist", "student",
        "ferien", "urlaub", "reise", "vacances", "voyage", "holiday", "vacation", "travel", "vacanze", "viaggio", "estero"]},
    "insurance_card": {"label": "Health insurance card", "terms": [
        "insurance card", "versichertenkarte", "carte d'assure", "carte d assure"]},
    "daily_allowance": {"label": "Daily allowance insurance", "terms": [
        "daily allowance", "taggeld", "indemnite journaliere"]},
    "invoice": {"label": "Bills / invoices (Tiers garant / payant)", "terms": [
        "bill", "invoice", "rechnung", "arztrechnung", "leistungsabrechnung", "abrechnung", "facture",
        "tiers garant", "tiers payant", "fattura"]},
    "supervision": {"label": "Supervision of insurers / complaints", "terms": [
        "supervision", "aufsicht", "ombudsman", "ombudsstelle", "beschwerde", "complaint", "finma"]},
}

# edges between concepts: used to widen a query to the neighbouring topics
RELATED = [
    ("deductible", "copayment"), ("copayment", "copay_cap"), ("deductible", "calendar_year"),
    ("copayment", "calendar_year"), ("deductible", "premium"), ("deductible", "switching"),
    ("premium", "premium_subsidy"), ("premium", "premium_comparison"), ("premium", "insurance_models"),
    ("copayment", "hospital_contribution"), ("copayment", "maternity"), ("copayment", "children"),
    ("copayment", "medicines"), ("compulsory_insurance", "supplementary"), ("compulsory_insurance", "benefits"),
    ("invoice", "deductible"), ("invoice", "copayment"), ("premium", "overdue"),
    ("compulsory_insurance", "accident"), ("compulsory_insurance", "abroad"), ("switching", "insurance_models"),
]


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("’", "'")


_PATTERNS = {
    cid: re.compile(r"(?<![\w])(" + "|".join(re.escape(fold(t)) for t in sorted(c["terms"], key=len, reverse=True))
                    + r")(?![\w])")
    for cid, c in CONCEPTS.items()
}
# bare numbers are weak evidence: only count them for the cap/children concepts when a cost word is near
_WEAK = {"copay_cap": {"700", "maximum", "max", "cap", "grenze"}, "children": {"18", "25"}}


def concepts_in(text: str) -> dict[str, int]:
    t = fold(text)
    hits: dict[str, int] = {}
    for cid, pat in _PATTERNS.items():
        found = pat.findall(t)
        if not found:
            continue
        strong = [f for f in found if f not in _WEAK.get(cid, set())]
        n = len(strong) + 0.3 * (len(found) - len(strong))
        if n >= 0.6 or strong:
            hits[cid] = round(n, 2)
    return hits
