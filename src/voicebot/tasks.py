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
          "december": 12}
_MON = "|".join(sorted(MONTHS, key=len, reverse=True))


def parse_date(text: str, future: bool | None = None):
    """Returns a date or None. future=True prefers the next occurrence (moves), False the last one (accidents)."""
    t, now = fold(text), today()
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
    if mm:
        d, mo = int(mm[1] or 1), MONTHS[mm[2]]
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
    m = re.search(r"\b([1-9]\d{3})\b", text)
    return m[1] if m and not re.search(r"\b" + m[1] + r"\s*(franken|chf|fr\.?)\b", text, re.I) else None


def parse_city(text: str):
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
        trig=r"umzieh\w*|umgezogen|umzug|zugelt|zuglet|zugle|zuegle|ziehe?\s+(\S+\s+){0,5}(um|nach)|neue (adresse|wohnung)|adresse\w*\s*(\S+\s+){0,4}(andern|aendern|melden|wechseln|change|changer|cambiare)|"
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
        trig=r"geheiratet|heirate\w*|hochzeit|scheidung|geschieden|zivilstand|verheiratet|marie|mariage|divorc\w*|married|divorced|sposat\w*|divorziat\w*",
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
        trig=r"(militar|militaer|rekrutenschule|\brs\b|zivildienst|service militaire|servizio militare|military service)\w*.*(pausier|sistier|unterbrech|suspend|sospend|aussetz)|(pausier|sistier|suspend|sospend|aussetz)\w*\s+(\S+\s+){0,5}(versicherung|assurance|insurance|assicurazione)",
        fields=[]),
}

ACTION = re.compile(r"\b(mochte|moechte|will|wott|wett|muss|mues|chan|kann|wie|hilf|help|want|need|would like|voudrais|veux|dois|comment|vorrei|voglio|devo|come)\b")


# ---------------------------------------------------------------- what the agent says
ASK = {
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
    "need": L("Für das Formular brauchen Sie Ihre 8-stellige Kundennummer und Ihr Geburtsdatum, oder Sie melden sich in myCSS an.",
              "Pour le formulaire, il vous faut votre numéro de client à 8 chiffres et votre date de naissance, ou connectez-vous à myCSS.",
              "For the form you need your 8-digit customer number and your date of birth, or log in to myCSS.",
              "Per il modulo servono il numero cliente a 8 cifre e la data di nascita, oppure acceda a myCSS."),
    "done": L(" Ich habe Ihnen die Angaben als Zusammenfassung bereitgelegt und den Link zum Formular angezeigt. Absenden tun Sie selbst. Telefonisch: " + PHONE + ".",
              " J'ai préparé le résumé et affiché le lien vers le formulaire. L'envoi, c'est vous qui le faites. Par téléphone : " + PHONE + ".",
              " I've prepared the summary and shown the link to the form. You submit it yourself. By phone: " + PHONE + ".",
              " Ho preparato il riepilogo e mostrato il link al modulo. L'invio lo fa lei. Per telefono: " + PHONE + "."),
}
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
            new_m = re.search(r"\b(auf|uf|to|a|à|zu|nach|su)\s+(\d{1,4})\b", tt)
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
        if d:
            out["move_date"] = d.isoformat()
        pc = parse_postcode(text)
        if pc:
            out["postcode"] = pc
        c = parse_city(text)
        if c and (pc or st.get("asking") == "city" or re.search(r"\b(nach|noch|in|à|to|uf|uff|ga|go)\s", text)):
            out["city"] = c
    if "accident_date" in f:
        d = parse_date(text, future=False)
        if d:
            out["accident_date"] = d.isoformat()
        if st.get("asking") == "employed8h":
            yn = parse_yes_no(text)
            if yn is not None:
                out["employed8h"] = yn
        if re.search(r"\b(arbeitslos|ohne arbeit|pensioniert|rentner\w*|student\w*|studier\w*|nicht angestellt|selbstandig|selbststandig|retired|unemployed|retraite|chomage|disoccupat\w*|pensionat\w*)\b", fold(text)):
            out["employed8h"] = False
        if re.search(r"\b(teilzeit \d+|vollzeit|100 ?%|80 ?%|full.?time|plein temps|tempo pieno|angestellt bei)\b", fold(text)):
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
    spec = {"new_franchise": "integer CHF, one of 300,500,1000,1500,2000,2500 (children 0-600)",
            "direction": '"up" or "down" (raise or lower the deductible)', "move_date": "ISO date YYYY-MM-DD",
            "postcode": "4-digit Swiss postcode", "city": "town name", "accident_date": "ISO date YYYY-MM-DD",
            "employed8h": "true/false: works >= 8 hours per week for one employer", "what": "short description",
            "insurance_kind": '"basic" or "supplementary"', "doc": '"tax", "confirmation", "card" or "policy"'}
    obj, _ = llm.chat_json(
        f"Today is {today().isoformat()}. A caller is filling in a Swiss health-insurance form by voice. "
        f"The assistant just asked for: {st.get('asking')}. The caller said: \"{text}\"\n"
        "Extract only values the caller clearly stated. Fields: " + "; ".join(f"{k}: {spec[k]}" for k in need) +
        "\nOmit fields that were not stated. Never guess. Reply JSON object.", max_tokens=120, model=llm.FAST_MODEL)
    out = {}
    for k, v in (obj or {}).items():
        if k not in need or v in (None, "", "null"):
            continue
        try:
            if k == "new_franchise" and int(v) in (CHILD_FR if st.get("child") else ADULT_FR):
                out[k] = int(v)
            elif k == "direction" and v in ("up", "down"):
                out[k] = v
            elif k in ("move_date", "accident_date"):
                d = dt.date.fromisoformat(str(v))
                if abs((d - today()).days) < 400:
                    out[k] = d.isoformat()
            elif k == "postcode" and re.fullmatch(r"[1-9]\d{3}", str(v)) and str(v) in text:
                out[k] = str(v)
            elif k == "city" and isinstance(v, str) and fold(v)[:4] in fold(text):
                out[k] = v.strip()
            elif k == "employed8h" and isinstance(v, bool):
                out[k] = v
            elif k == "what" and isinstance(v, str):
                out[k] = text.strip()[:140]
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


def start(task, text, lang, sess):
    st = {"id": task, "fields": {}, "asking": None, "stage": "collect", "child": bool(sess.get("slots", {}).get("child")),
          "misses": 0}
    tk = TASKS[task]
    head = T["start"][lang].format(title=tk["title"][lang])
    if not tk["fields"]:
        st["stage"] = "done"
        return head + NAV[task][lang] + " " + T["need"][lang], st, card(task, st, lang, "ready")
    st["fields"].update(_extract_rules(task, text, st))
    return _advance(task, st, lang, head)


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
    if task == "franchise_change" and f.get("direction") and f.get("new_franchise") is None and st.get("current") is not None:
        pass  # direction known from current + wish; still need the new amount
    nxt = _next_field(task, f)
    if task == "accident" and f.get("employed8h") is True:
        nxt = None  # the employer's insurer handles it: no CSS form, no description needed
    if task == "cancel_insurer" and f.get("insurance_kind"):
        nxt = None
    if nxt:
        st["asking"] = nxt
        return head + ASK[nxt][lang], st, card(task, st, lang, "collecting")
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


def step(text, st, lang):
    """One caller turn inside an active task. Returns (reply text, task state or None when finished, card, kind)."""
    task, t = st["id"], fold(text)
    if CANCEL.search(t):
        return T["cancelled"][lang], None, card(task, st, lang, "cancelled"), "cancelled"
    if st["stage"] == "confirm":
        yn = parse_yes_no(text)
        new = _extract_rules(task, text, {**st, "asking": None})
        if new and any(st["fields"].get(k) != v for k, v in new.items()):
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
    if st["stage"] == "fix":
        new = _extract_rules(task, text, {**st, "asking": None}) or _extract_model(task, text, {**st, "fields": {}}, lang)
        if new:
            st["fields"].update(new); st["stage"] = "collect"
            msg, s2, c = _advance(task, st, lang)
            return msg, s2, c, "collect"
        return T["notunderstood"][lang] + T["fix"][lang], st, card(task, st, lang, "collecting"), "collect"
    # collecting
    new = _extract_rules(task, text, st)
    if st.get("asking") and st["asking"] not in new:
        new.update({k: v for k, v in _extract_model(task, text, st, lang).items() if k not in new})
    if not new:
        st["misses"] = st.get("misses", 0) + 1
        if st["misses"] >= 3:
            return L("Ich komme hier nicht weiter. Ich verbinde Sie gern mit dem Kundendienst: " + PHONE + ".",
                     "Je n'arrive pas à avancer. Le service clientèle peut vous aider : " + PHONE + ".",
                     "I'm not getting anywhere. Customer service can help: " + PHONE + ".",
                     "Non riesco ad andare avanti. Il servizio clienti può aiutarla: " + PHONE + ".")[lang], None, card(task, st, lang, "handover"), "handover"
        return T["notunderstood"][lang] + ASK[st["asking"]][lang], st, card(task, st, lang, "collecting"), "collect"
    st["misses"] = 0
    st["fields"].update(new)
    msg, s2, c = _advance(task, st, lang)
    return msg, s2, c, "collect" if s2["stage"] != "done" else "done"


PROCEDURAL = re.compile(r"\b(wie (kann|muss|soll|mache|melde|bestelle|bekomme|krieg|gehe)|was (muss|soll) ich|wo (kann|muss) ich|wie (gaht|goht|mach)|"
                        r"how (do|can|should) i|what do i (do|need)|where (do|can) i|comment (puis|dois|faire|on)|que dois-je|ou puis-je|"
                        r"come (posso|devo|faccio)|cosa devo|dove posso)\b")


QSTART = re.compile(r"^\s*(bis wann|wann|welche\w*|was|wie ?viel\w*|wieso|warum|weshalb|gibt es|git es|kann ich|chan i|darf ich|muss ich|mues i|stimmt es|ist es|isch|zahlt|ubernimmt|"
                    r"how much|how long|when|which|what|why|can i|do i|does|is it|is there|are there|quand|quel\w*|combien|pourquoi|est-ce|puis-je|dois-je|y a-t-il|"
                    r"quando|qual\w*|quanto|perche|posso|devo|c.e)\b")
WANT = re.compile(r"\b(mochte|moechte|will|wott|wett|want|wanna|would like|voudrais|veux|vorrei|voglio|hilf|helfen|help|aidez|aiutami|bitte|please|erledigen)\b")


ANGRY = re.compile(r"\b(betrug|abzocke|unverschamt|frechheit|skandal|total unzufrieden|scam|rip.?off|arnaque|scandale|truffa|vergogna)\b")
ADVICE = re.compile(r"\b(lohnt|lohnts|soll ich|sollte ich|wurden sie|was empfehlen|worth it|should i|vaut.il|devrais.je|conviene|dovrei)\b")


def is_ask(text: str) -> bool:
    """A question about how things work (answer it), as opposed to a request to get something done.
    Spoken transcripts often lack '?', so a sentence that opens with a question word counts too."""
    t = fold(text)
    if PROCEDURAL.search(t):
        return False
    if ANGRY.search(t) or ADVICE.search(t):
        return True
    sentences = [x.strip() for x in re.split(r"[.!?;]+|,\s*(?=(?:und|aber|and|but|et|mais|e|ma)\b)", t) if x.strip()]
    if any(QSTART.match(x) for x in sentences):
        return True
    return text.strip().endswith("?") and not WANT.search(t)


def looks_like_question(text: str) -> bool:
    t = fold(text)
    return text.strip().endswith("?") and bool(re.search(r"\b(was|wie|warum|wieso|wann|gilt|zahlt|muss|kann|what|how|why|when|does|do i|is|quoi|comment|pourquoi|est-ce|che|come|perche|quando)\b", t)) \
        and not re.search(r"\b(stimmt|richtig|correct)\b", t)
