"""Live form guide: plans a step-by-step walk through ANY web form the customer has open.

The browser extension sends what it sees (field labels, types, options, buttons). Apertus turns that into
plain-language steps in the caller's language and links fields to what the caller already told the assistant.
Code enforces the rules: identity fields are never suggested or read, suggestions must come from the
conversation (never invented), and the assistant never presses send.
"""
from __future__ import annotations

import os
import re
import time

from . import llm

GUIDE_MODEL = os.environ.get("GUIDE_MODEL") or os.environ.get("LLM_ROUTE_NAME") or "apertus-v1-5-8b"     # 8B: ~2 s per page, same accuracy as 70B in the stress test
NAV_MODEL = os.environ.get("NAV_MODEL") or GUIDE_MODEL
GUIDE_HOSTS = set((os.environ.get("GUIDE_HOSTS") or "www.css.ch,css.ch").split(","))   # pages the server may read for the phone mode

PRIVATE = re.compile(
    r"kunden|versicherten|versicherungsnummer|police.?nr|geburt|birth|naissance|nascit|iban|konto|bank|compte|conto|account|"
    r"stras|straß|street|rue\b|adress|address|indirizzo|anschrift|wohnadresse|\bvia\b|hausnummer|house number|numero civico|name\b|versicherungsn|versicherte person|empf[aä]nger|beneficiar|b[eé]n[eé]ficiaire|titulaire|intestatari|kontoinhaber|account holder|n[°o]\.? ?assur|n[°o]\.? ?d.?assur|membre|matricule|matricola|pr[eé]nom|banque|\bbanca\b|geschlecht|gender|\bsexe\b|\bsesso\b|urkunde|num[eé]ro client|begünstigt|beguenstigt|holder|inhaber|preneur d.?assurance|contraente|numero.{0,4}assicura|ausweis|identit|passport|passeport|passaporto|^\s*assur[ée]e?\s*$|^\s*assicurat[oa]\s*$|^\s*insured\s*$|insured person|personne assur|persona assicurata|^\s*n[or]?\.?\s*$|^\s*nr\.?\s*$|dossier|aktenzeichen|referenznummer|reference n|\bnom\b|\bnome\b|vorname|nachname|prenom|cognome|"
    r"e-?mail|telefon|phone|t[eé]l[eé]phone|natel|mobile|cellulare|ahv|avs|svn|sozialversicherung|passwort|password|mot de passe|"
    r"\bpin\b|signatur|unterschrift|signature|customer.?n|client.?n|numero cliente|num[eé]ro de client|benutzer|username|user ?id|"
    r"num[eé]ro de police|police d.?assur|polizza|sinistre|schadennummer|schadenn|claim.?n|\bbic\b|swift|"
    r"einwillig|zustimm|consent|consenso|consentement|j.?accepte|accetto|i agree|ich akzeptiere|datenschutz|privacy|"
    r"vertragsn|vertrags-?nummer|police.?n|policy.?n|contrat|contract.?n|polizza|num[eé]ro d.?assur|numero d.?assicura|insurance.?n|member.?n|mitglied",
    re.I)

L = lambda de, fr, en, it: {"de": de, "fr": fr, "en": en, "it": it}
T = {
    "private": L("Das tippen Sie selbst ein; ich sehe und speichere es nicht.",
                 "Saisissez-le vous-même ; je ne le vois pas et ne l'enregistre pas.",
                 "Please type this yourself; I don't see or store it.",
                 "Lo inserisca lei; io non lo vedo e non lo salvo."),
    "button": L("Prüfen Sie Ihre Angaben. Dann klicken Sie selbst auf «{b}». Ich schicke nichts für Sie ab.",
                "Vérifiez vos données, puis cliquez vous-même sur « {b} ». Je n'envoie rien à votre place.",
                "Check your entries, then click «{b}» yourself. I never send anything for you.",
                "Controlli i dati, poi clicchi lei su «{b}». Io non invio nulla al suo posto."),
    "captcha": L("Diese Sicherheitsprüfung bestätigen Sie bitte selbst.",
                 "Merci de valider vous-même ce contrôle de sécurité.",
                 "Please complete this security check yourself.",
                 "Completi lei questo controllo di sicurezza."),
    "generic": L("Feld «{l}»: bitte ausfüllen.", "Champ « {l} » : à remplir.", "Field «{l}»: please fill it in.", "Campo «{l}»: da compilare."),
    "login": L("Das geht online nur mit myCSS-Login: «{t}». Ohne Login hilft Ihnen der Kundendienst: 0844 277 277 (Mo–Fr 8–18 Uhr).",
               "En ligne, cela n'est possible qu'avec un login myCSS : « {t} ». Sans login : service clientèle 0844 277 277 (lu–ve 8h–18h).",
               "Online this needs a myCSS login: «{t}». Without a login, customer service can help: 0844 277 277 (Mon–Fri 8am–6pm).",
               "Online è possibile solo con login myCSS: «{t}». Senza login: servizio clienti 0844 277 277 (lu–ve 8–18)."),
    "nav": L("Hier geht es weiter zu Ihrem Ziel: klicken Sie auf «{t}».", "Pour continuer, cliquez sur « {t} ».",
             "To get there, click «{t}».", "Per proseguire, clicchi su «{t}»."),
    "intro": L("Ich führe Sie Schritt für Schritt durch dieses Formular.", "Je vous guide pas à pas dans ce formulaire.",
               "I'll guide you through this form step by step.", "La guido passo per passo in questo modulo."),
}

_cache: dict[str, tuple[float, dict]] = {}


def known_facts(st: dict | None) -> list[dict]:
    """What the caller already told the assistant in the chat (task card fields), minus anything private."""
    card = (st or {}).get("last_card") or {}
    out = []
    for f in card.get("fields", []):
        v = f.get("value")
        if v in (None, "", "–", "[…]") or PRIVATE.search(str(f.get("label", ""))):
            continue
        out.append({"label": str(f["label"]), "value": str(v)})
    if card.get("title"):
        out.insert(0, {"label": "goal", "value": str(card["title"])})
    return out


GROUPS = {
    "postcode": r"\b(plz|postleitzahl|post ?code|postal|zip|npa|code postal|cap|codice postale)\b",
    "town": r"\b(ort|wohnort|gemeinde|town|city|commune|ville|localit[eéà]|comune|citt[aà]|place of residence|domicile|domicilio)\b",
    "date": r"(datum|date|data|gultig|g[uü]ltig|valid|effective|ab wann|d[eè]s|a partire|from|per)\b",
    "franchise": r"(franchise|franchigia|deductible)",
    "doc": r"(dokument|document|documento|unterlage|bescheinigung|bestatigung|best[aä]tigung|attestation|certificat|certificate)",
    "language": r"(sprache|language|langue|lingua)",
    "contact": r"(kontaktweg|contact method|contact|kontakt|mode de contact|contatto)",
    "model": r"(modell|model|mod[eè]le|modello)",
    "reason": r"(grund|reason|motif|motivo|anliegen|type of inquiry|art der anfrage|type de demande|tipo)",
}


ADDRESS_ONLY = re.compile(r"adress|address|indirizzo|anschrift|wohnadresse", re.I)
STREETISH = re.compile(r"stras|straß|street|rue\b|\bvia\b|hausnummer|house number|numero civico|\bnr\b|name|nom\b|nome\b|e-?mail|telefon|phone", re.I)


GENERIC = {"date", "datum", "data", "dat", "new", "neue", "neuer", "neues", "nouveau", "nouvelle", "nuovo", "nuova", "your", "votre",
           "vous", "ihre", "ihr", "der", "die", "das", "des", "del", "della", "the", "for", "per", "pour", "von", "from", "ab", "dès",
           "current", "actuel", "actuelle", "attuale", "aktuell", "aktuelle", "gültig", "valid", "effective", "wanted", "desired",
           "souhaité", "souhaitée", "desiderato", "desiderata", "gewünscht", "gewünschte", "preferred", "préféré", "préférée"}
DESC = re.compile(r"beschreib|hergang|bemerk|notiz|anmerk|kommentar|descri|note|remarq|comment|annota|osserva|remark|details?\b|schilder|nachricht|message|messaggio|anliegen|frage\b|question|domanda", re.I)
YESNO = re.compile(r"^\s*(ja|nein|yes|no|oui|non|s[iì]|no|true|false)\s*$", re.I)


def _topic(label: str) -> set:
    return {w for w in _tokens(label) if w not in GENERIC and not re.search(GROUPS["date"], w)}


def fits(field: dict, fact: dict, value: str) -> str | None:
    """Can this statement of the caller fill this field? Returns the value to propose (maybe a part or the whole), or None."""
    label = field.get("label", "")
    fg, kg = _groups(label), _groups(fact["label"], fact["value"])
    if IDLIKE.search(str(value)) or is_private(fact["label"]):
        return None
    v = str(fact["value"])
    pc = re.search(r"\b\d{4}\b", v)
    if fg & {"postcode", "town"} and not field.get("options") and (kg & {"postcode", "town"} or pc):
        if fg >= {"postcode", "town"}:
            return v
        if fg == {"postcode"} and pc:
            return pc.group(0)                                # postcode field, caller said "8000 Zürich"
        if fg == {"town"}:
            rest = (v.replace(pc.group(0), "") if pc else v).strip(" ,")
            return rest if rest and not re.search(r"\d", rest) else None
    if "date" in fg and not DATELIKE.match(str(value)):
        return None                                           # a date field takes a date
    if fg == {"postcode"} and not re.search(r"\b\d{4}\b", str(value)):
        return None
    if "franchise" in fg and not re.search(r"\d", str(value)):
        return None
    if DESC.search(label) and not DESC.search(fact["label"]):
        return None                                           # notes / description: only the caller's own description
    if label.strip().endswith("?") and not field.get("options") and not YESNO.match(str(value)):
        return None                                           # a yes/no question takes yes or no
    if (fg & HARD) and (kg & HARD) and not (fg & kg & HARD):
        return None                                           # postcode into a date field, etc.
    if (kg & HARD) and not (fg & HARD) and not (_topic(label) & _topic(fact["label"])):
        return None                                           # a date or postcode into a notes / yes-no field
    if "date" in fg and "date" in kg and _topic(label) and _topic(fact["label"]) and not (_topic(label) & _topic(fact["label"])):
        return None                                           # move date is not a marriage date
    if YESNO.match(str(value)) and not (_topic(label) & _topic(fact["label"])):
        return None                                           # a yes/no answers its own question only
    return value


def is_private(label: str) -> bool:
    """Identity fields. 'Postcode of your address' asks for a postcode, not the street: not private."""
    if not PRIVATE.search(label or ""):
        return False
    if re.search(r"\((ja|yes|oui|s[iì])\s*/\s*(nein|no|non)\)", label, re.I):
        return False                      # "Notify by e-mail (yes/no)" is a preference, not an e-mail address
    if _groups(label) & {"postcode", "town"} and not STREETISH.search(label) and not re.search(r"nummer|number|num[eé]ro|\bnr\b|n°", label, re.I):
        return False                      # "postcode of the insured person" asks for a postcode
    return True


HARD = {"date", "postcode", "town", "franchise"}   # kinds that must match exactly; topics like contact/format may be phrased loosely


DATELIKE = re.compile(r"^\s*(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\.? ?(jan|feb|m[aä]r|apr|ma[iy]|jun|jul|aug|sep|o[ck]t|nov|de[cz])\w*\.? ?\d{0,4})\s*$", re.I)


def _groups(label: str, value: str | None = None) -> set:
    l = (label or "").lower()
    g = {g for g, rx in GROUPS.items() if re.search(rx, l)}
    if value is not None and DATELIKE.match(str(value)):
        g.add("date")                    # a date is a date, whatever the caller's statement was called
    return g


def _tokens(s: str) -> set:
    return {w for w in re.findall(r"[a-zà-ü0-9]{3,}", (s or "").lower())}


IDLIKE = re.compile(r"@|\+?\d[\d ]{8,}|\b0\d{2} ?\d{3} ?\d{2} ?\d{2}\b|\bCH\d{2}")   # phone, e-mail, IBAN-like values: never suggested


def match(field: dict, facts: list[dict]) -> str | None:
    """Link a field to something the caller already said: by meaning group (PLZ = postcode = NPA ...),
    by shared words in the labels, or by the value being one of the field's options. Never invents."""
    facts = [k for k in facts if k["label"] != "goal" and not is_private(k["label"]) and not IDLIKE.search(str(k["value"]))]
    if not facts:
        return None
    fg, ft = _groups(field.get("label", "")), _tokens(field.get("label", ""))
    opts = field.get("options") or []
    if {"postcode", "town"} <= fg:   # a combined "PLZ/Ort" field: both parts if the caller gave both
        pc = next((k["value"] for k in facts if _groups(k["label"]) == {"postcode"}), None)
        tw = next((k["value"] for k in facts if _groups(k["label"]) == {"town"}), None)
        if pc and tw:
            return f"{pc} {tw}"
    best, score = None, 0
    for k in facts:
        kg, kt = _groups(k["label"], k["value"]), _tokens(k["label"])
        if not fits(field, k, str(k["value"])):
            continue                      # a date never goes into a description field, a postcode never into a name ...
        sc = 3 * len(fg & kg) + len(ft & kt) + (3 if fg & {"postcode", "town"} and kg & {"postcode", "town"} else 0)
        if opts and any(_same(k["value"], o) for o in opts):
            sc += 2
        if sc > score:
            best, score = k, sc
    if not best or score < 2:
        # a combined field (PLZ/Ort) and two separate facts
        if {"postcode", "town"} <= fg:
            pc = next((k["value"] for k in facts if "postcode" in _groups(k["label"])), None)
            tw = next((k["value"] for k in facts if "town" in _groups(k["label"])), None)
            if pc and tw:
                return f"{pc} {tw}"
        return None
    v = fits(field, best, str(best["value"]))
    if v and opts:
        return next((o for o in opts if _same(v, o)), None)
    return v


def _same(a: str, b: str) -> bool:
    na, nb = re.sub(r"[^0-9a-zà-ü]", "", str(a).lower()), re.sub(r"[^0-9a-zà-ü]", "", str(b).lower())
    if not na or not nb:
        return False
    da, db = re.sub(r"\D", "", na), re.sub(r"\D", "", nb)
    if da or db:
        return da == db                   # numbers must be equal: 0 is not 300
    return len(min(na, nb, key=len)) >= 3 and (na in nb or nb in na)


def _lang(page: dict, st: dict | None) -> str:
    l = (st or {}).get("lang") or (page.get("lang") or "de")[:2].lower()
    return l if l in ("de", "fr", "en", "it") else "de"


LOGINISH = re.compile(r"login|log in|logon|sign in|einlogg|zugangsdaten|passwort|password|face id|touch id|credential|"
                      r"se connecter|connexion|identifiant|mot de passe|accedi|accesso|credenzial|/auth\b|oauth|//(id|sso|login|auth)\.", re.I)


def navigate(page: dict, st: dict | None, lang: str) -> dict:
    """No form on this page: point at the link that leads to the caller's goal (Apertus picks, code checks the ref)."""
    goal = next((k["value"] for k in known_facts(st) if k["label"] == "goal"), None)
    links = [l for l in page.get("links", []) if l.get("ref") and l.get("label")][:60]
    here = (page.get("url") or "").split("#")[0]
    links = [l for l in links if l.get("href", "").split("#")[0] != here and not l.get("href", "").startswith(("tel:", "mailto:"))
             and not re.fullmatch(r"[\d\s+()'-]{8,}.*anrufen.*|.*\b0\d{2,3} ?\d{3} ?\d{2,3}( ?\d{2})?\b.*", l["label"], re.I)]
    login = [l for l in links if LOGINISH.search(l["label"] + " " + l.get("href", ""))]
    links = [l for l in links if l not in login]
    if not links and login:   # honest: the only way on is a login (or the phone)
        return {"lang": lang, "intro": None, "known": known_facts(st),
                "steps": [{"ref": login[0]["ref"], "kind": "link", "say": T["login"][lang].format(t=login[0]["label"][:50]), "private": False}]}
    if not goal or not links:
        return {"lang": lang, "intro": None, "steps": [], "known": known_facts(st)}
    pick, meta = None, {}
    if llm.configured():
        listing = "\n".join(f"- ref={l['ref']} | {l['label'][:70]} | {l.get('href','')[-70:]}" for l in links)
        said = "; ".join(f"{k['label']}: {k['value']}" for k in known_facts(st) if k["label"] != "goal")[:200]
        obj, meta = llm.chat_json(
            f"Goal of the customer: {goal}. What they told us: {said or '-'}. They have NOT filled in any form yet, "
            f"have no paper form, and are not logged in. Current page: \"{page.get('title','')[:100]}\".\nLinks:\n{listing}\n"
            "First, for each link, write 3-6 words on what it leads to. Then choose the ONE link where this customer can START "
            "entering their details for the goal. A link for uploading or sending an already completed form is wrong for them, "
            "and so are login, app, PDF, phone and other topics. "
            "Reply JSON {\"notes\": {ref: what it does}, \"ref\": chosen ref or null}.", max_tokens=260, model=NAV_MODEL)
        r_ = re.sub(r"^\s*ref\s*[=:]\s*", "", str(obj.get("ref") or "")) if isinstance(obj, dict) else ""
        if r_ in {l["ref"] for l in links}:
            pick = next(l for l in links if l["ref"] == r_)
            gt = _topic(goal)
            ov = lambda l: len(gt & _topic(l["label"]))
            best = max(links, key=ov)
            if ov(best) >= 2 and ov(best) >= ov(pick) + 2:
                pick = best               # sanity check: a link that names the goal beats one that doesn't
    if not pick:   # fallback: words shared with the goal, plus links that start something online
        gt = _tokens(goal)
        START = re.compile(r"\b(starten|start|beginnen|jetzt|commencer|d[eé]marrer|iniziare|avvia|inizia|online|formular|formulaire|modulo|form)\b", re.I)
        score = lambda l: (len(gt & _tokens(l["label"] + " " + l.get("href", ""))), bool(START.search(l["label"])))
        pick = max(links, key=score)
        if score(pick) == (0, False):
            return {"lang": lang, "intro": None, "steps": [], "known": known_facts(st)}
    return {"lang": lang, "intro": None, "known": known_facts(st), "model": meta.get("model"),
            "steps": [{"ref": pick["ref"], "kind": "link", "say": T["nav"][lang].format(t=pick["label"][:60]), "private": False}]}


def plan(page: dict, st: dict | None = None) -> dict:
    lang = _lang(page, st)
    if not [f for f in page.get("fields", []) if f.get("kind") == "field"] and page.get("links"):
        return navigate(page, st, lang)
    fields = [f for f in page.get("fields", []) if f.get("ref")][:40]
    facts = known_facts(st)
    key = f"{lang}|{page.get('url','')}|{'/'.join(f['ref'] + ':' + str(f.get('label','')) for f in fields)}|{facts}"
    if key in _cache and time.time() - _cache[key][0] < 600:
        return _cache[key][1]

    model_steps, intro, meta = {}, None, {}
    inputs = [f for f in fields if f.get("kind") not in ("button", "captcha")]
    if inputs and llm.configured():
        listing = "\n".join(
            f"- ref={f['ref']} | label={f.get('label','')[:80]} | type={f.get('type','')}"
            + (f" | options={'; '.join(o[:30] for o in f.get('options', [])[:12])}" if f.get("options") else "")
            + (f" | hint={f.get('hint','')[:80]}" if f.get("hint") else "")
            for f in inputs)
        known = "\n".join(f"- {k['label']}: {k['value']}" for k in facts) or "- (nothing yet)"
        prompt = (
            f"A customer of a Swiss health insurer has this web page open: \"{page.get('title','')[:120]}\" "
            f"(headings: {' / '.join(page.get('headings', [])[:5])[:240]}).\n"
            f"Visible form fields:\n{listing}\n\n"
            f"What the customer already told the assistant:\n{known}\n\n"
            f"Write a guide in language '{lang}'. Reply JSON: {{\"intro\": one short sentence saying what this page/step is for, "
            "\"steps\": [{\"ref\": field ref, \"say\": at most 2 short plain sentences telling the customer what to enter here and why, "
            "\"suggest\": the value to enter ONLY if it is literally in the customer's statements above (for a select/radio: the matching option text), else null, "
            "\"private\": true if the field asks for identity data (customer/insurance number, birth date, name, street, phone, email, bank/IBAN, AHV)}]}. "
            "Order the steps the way a person fills the form, top to bottom. Never invent values. Never recommend an insurance option.")
        obj, meta = llm.chat_json(prompt, max_tokens=900, model=GUIDE_MODEL)
        if isinstance(obj, dict):
            intro = obj.get("intro") if isinstance(obj.get("intro"), str) else None
            for s in obj.get("steps") or []:
                if isinstance(s, dict):
                    s["ref"] = re.sub(r"^\s*ref\s*[=:]\s*", "", str(s.get("ref") or ""))
                if isinstance(s, dict) and s.get("ref") in {f["ref"] for f in inputs}:
                    model_steps.setdefault(s["ref"], s)

    known_vals = {k["value"].lower() for k in facts if k["label"] != "goal"}
    steps = []
    order = [r for r in model_steps] + [f["ref"] for f in fields if f["ref"] not in model_steps]
    byref = {f["ref"]: f for f in fields}
    for ref in order:
        f = byref[ref]
        label = f.get("label") or f.get("type") or "?"
        if f.get("kind") == "captcha":
            steps.append({"ref": ref, "kind": "captcha", "say": T["captcha"][lang], "private": True}); continue
        if f.get("kind") == "button":
            continue                                                   # buttons go last, below
        s = model_steps.get(ref, {})
        private = is_private(label) or f.get("type") in ("password", "email", "tel")
        say = s.get("say") if isinstance(s.get("say"), str) and s.get("say").strip() else T["generic"][lang].format(l=label)
        sug = s.get("suggest")
        if not private and (not isinstance(sug, str) or not sug.strip()):
            sug = match(f, facts)                                   # deterministic meaning match as the safety net
        if private or not isinstance(sug, str) or not sug.strip():
            sug = None
        else:   # a suggestion must come from what the caller said (number/date/word overlap), never from the model's head
            sv = sug.lower()
            src = [k for k in facts if k["label"] != "goal" and _same(k["value"], sug)]
            ok = [fits(f, k, sug) for k in src]
            ok = [v for v in ok if v]
            # it must come from what the caller said, and fit the field (see fits)
            sug = ok[0] if ok else match(f, facts)
            if sug and f.get("options"):
                sug = next((o for o in f["options"] if _same(sug, o)), None)
        if private:
            say = (say.rstrip(". ") + ". " if s.get("say") else "") + T["private"][lang]
        steps.append({"ref": ref, "kind": "field", "say": say[:300], "suggest": sug, "private": private, "label": label})
    second_pass(steps, byref, facts, lang)
    # two lists with the same name (e.g. adults / children): if one already has the caller's value, the other is not for them
    base = lambda st: re.sub(r"\s*\(.*?….*?\)\s*$", "", st.get("label") or "")
    answered = {base(x) for x in steps if x.get("suggest") and "…" in (x.get("label") or "")}
    steps = [x for x in steps if not (base(x) in answered and "…" in (x.get("label") or "") and not x.get("suggest"))]
    for f in fields:   # end of the page: the customer presses the button themselves
        if f.get("kind") == "button":
            steps.append({"ref": f["ref"], "kind": "button", "say": T["button"][lang].format(b=(f.get("label") or "OK")[:30]),
                          "private": False})
    out = {"lang": lang, "intro": intro or T["intro"][lang], "steps": steps, "known": facts,
           "model": meta.get("model") if meta else None, "llm_seconds": meta.get("seconds") if meta else None}
    _cache[key] = (time.time(), out)
    return out


def second_pass(steps: list, byref: dict, facts: list, lang: str) -> None:
    """One targeted question for what is still open: which of the caller's statements fills which remaining field.
    Same checks as before: never private, never id-like, same kind of value, must be something the caller said."""
    used = {str(s.get("suggest") or "").lower() for s in steps}
    left = [s for s in steps if s.get("kind") == "field" and not s.get("private") and not s.get("suggest")]
    stmts = [k for k in facts if k["label"] != "goal" and not is_private(k["label"]) and not IDLIKE.search(str(k["value"]))
             and str(k["value"]).lower() not in used]
    if not left or not stmts or not llm.configured():
        return
    fl = "\n".join(f"- ref={s['ref']} | {byref[s['ref']].get('label','')[:80]}"
                    + (f" | options: {'; '.join(o[:30] for o in byref[s['ref']].get('options', [])[:10])}" if byref[s['ref']].get("options") else "")
                    for s in left)
    sl = "\n".join(f"{i+1}. {k['label']}: {k['value']}" for i, k in enumerate(stmts))
    obj, _ = llm.chat_json(
        f"Form fields still empty:\n{fl}\n\nWhat the customer said:\n{sl}\n\n"
        "For each field: if one statement clearly gives the value for exactly this field, return its number; for fields with options, "
        "also return the option text that means the same. Otherwise null. Do not stretch: a date is not a reason, a town is not a name. "
        "Reply JSON {\"map\": {ref: {\"n\": number or null, \"option\": option text or null}}}.", max_tokens=300, model=GUIDE_MODEL)
    m = (obj or {}).get("map") if isinstance(obj, dict) else None
    if not isinstance(m, dict):
        return
    for s in left:
        x = m.get(s["ref"])
        if not isinstance(x, dict) or not isinstance(x.get("n"), int) or not 1 <= x["n"] <= len(stmts):
            continue
        k, f = stmts[x["n"] - 1], byref[s["ref"]]
        opts = f.get("options") or []
        if not opts and not fits(f, k, str(k["value"])):
            continue
        if opts:
            o = x.get("option")
            val = o if isinstance(o, str) and o in opts else next((o for o in opts if _same(k["value"], o)), None)
        else:
            val = fits(f, k, str(k["value"]))
        if val:
            s["suggest"] = val


# ---------------------------------------------------------------- phone mode: read the form on the server
def scan_html(url: str) -> dict | None:
    """Reads a form page server-side (allow-listed hosts only) and returns the same field list the overlay sends.
    Understands plain HTML inputs and component markup such as <input-select label=... :options='[...]'>."""
    import html as H
    import json
    import urllib.parse
    import urllib.request
    u = urllib.parse.urlparse(url or "")
    if u.scheme != "https" or u.hostname not in GUIDE_HOSTS:
        return None
    req = urllib.request.Request(urllib.parse.urlunparse(u._replace(fragment="")), headers={"User-Agent": "Mozilla/5.0 (form guide)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        page = r.read(3_000_000).decode("utf-8", "replace")
    title = H.unescape((re.search(r"<title>(.*?)</title>", page, re.S) or [None, ""])[1]).strip()
    fields, n, seen = [], 0, set()
    for m in re.finditer(r"<((?:input|select|textarea)(?:-[a-z-]+)?)\b((?:[^>'\"]|'[^']*'|\"[^\"]*\")*)>", page, re.S | re.I):
        tag, attrs = m.group(1).lower(), m.group(2)
        get = lambda k: (re.search(r"(?<![:\w-])" + k + r"=(?:\"([^\"]*)\"|'([^']*)')", attrs) or [None, None, None])
        lab, idv, typ = get("label"), get("id"), get("type")
        label = H.unescape((lab[1] or lab[2] or "") if lab[0] else "").strip()
        fid = (idv[1] or idv[2] or "") if idv[0] else ""
        t = ((typ[1] or typ[2]) if typ[0] else "") or tag.split("-", 1)[-1]
        if re.search(r"hidden|submit|button", t + " " + attrs[:300].replace("v-bind", ""), re.I) and "type=\"hidden\"" in attrs or ":type=\"'hidden'\"" in attrs:
            continue
        if not label:
            prev = page[max(0, m.start() - 400):m.start()]
            lb = re.findall(r"<label[^>]*>(.*?)</label>", prev, re.S)
            label = H.unescape(re.sub(r"<[^>]+>|\s+", " ", lb[-1])).strip() if lb else ""
        if not label or label in ("''",):
            continue
        opts = []
        om = re.search(r":(?:options|items)='(\[.*?\])'", attrs, re.S)
        if om:
            try:
                opts = [H.unescape(str(o.get("label") or o.get("text") or o.get("value"))) for o in json.loads(H.unescape(om.group(1)))][:15]
            except Exception:
                opts = []
        if tag == "select":
            body = page[m.end():page.find("</select>", m.end())]
            opts = [H.unescape(re.sub(r"<[^>]+>", "", o)).strip() for o in re.findall(r"<option[^>]*>(.*?)</option>", body, re.S)][:15]
        key = (label, tuple(opts))
        if key in seen:
            continue
        seen.add(key); n += 1
        hl = get("helper")
        fields.append({"ref": f"s{n}", "kind": "field", "type": "select" if opts else ("date" if "date" in t else t), "label": label[:100],
                       "options": opts, "hint": H.unescape((hl[1] or hl[2] or "") if hl[0] else "")[:160], "id": fid})
    links = _content_links(page, url)
    from collections import Counter
    dup = Counter(f["label"] for f in fields)
    for f in fields:
        if dup[f["label"]] > 1 and f["options"]:
            f["label"] = f"{f['label']} ({f['options'][0]} … {f['options'][-1]})"
    lang = (re.search(r"<html[^>]*\blang=\"([a-z]{2})", page) or [None, "de"])[1]
    return {"url": url, "title": title, "lang": lang, "headings": [], "fields": fields, "links": links[:120]}


def _content_links(page: str, base: str) -> list[dict]:
    """Links in the page content: not in header / nav / footer / aside, not hidden."""
    from html.parser import HTMLParser
    import urllib.parse
    SKIP = {"header", "nav", "footer", "aside", "script", "style", "noscript", "template"}

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True); self.stack, self.out, self.cur = [], [], None
        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag in ("br", "img", "input", "meta", "link", "hr", "source", "wbr"):
                return
            hid = tag in SKIP or "hidden" in a or a.get("aria-hidden") == "true" or re.search(r"\b(menu|navigation|breadcrumb|footer|header|offcanvas|megamenu)\b", a.get("class") or "", re.I)
            self.stack.append((tag, bool(hid)))
            if tag == "a" and a.get("href") and not any(h for _, h in self.stack):
                self.cur = {"href": a["href"], "text": ""}
        def handle_endtag(self, tag):
            if tag == "a" and self.cur:
                self.out.append(self.cur); self.cur = None
            for k in range(len(self.stack) - 1, -1, -1):
                if self.stack[k][0] == tag:
                    del self.stack[k:]; break
        def handle_data(self, d):
            if self.cur is not None:
                self.cur["text"] += d

    p = P()
    try:
        p.feed(page)
    except Exception:
        pass
    out, seen = [], set()
    for a in p.out:
        t = re.sub(r"\s+", " ", a["text"]).strip()
        h = urllib.parse.urljoin(base, a["href"])
        if len(t) < 3 or h.startswith(("javascript:", "mailto:")) or (t, h) in seen:
            continue
        seen.add((t, h))
        out.append({"ref": f"l{len(out)+1}", "kind": "link", "label": t[:80], "href": h})
    return out[:120]


def resolve(url: str, st: dict | None, hops: int = 4, goal: str | None = None) -> dict:
    """Phone mode: read the page; if it has no form, follow the link Apertus picks (same rules as the overlay) until a form."""
    if goal and not (st or {}).get("last_card"):
        st = {**(st or {}), "last_card": {"title": goal[:80], "fields": []}}
    path, visited = [], set()
    for _ in range(hops + 1):
        visited.add(url.split("#")[0])
        page = scan_html(url)
        if page is None:
            return {"error": "page not allowed", "path": path}
        if [f for f in page["fields"] if f.get("kind") == "field"]:
            out = plan({**page, "links": []}, st)
            out.update(url=url, path=path)
            return out
        page["links"] = [l for l in page["links"] if l["href"].split("#")[0] not in visited]
        nav = plan(page, st)
        step = (nav.get("steps") or [None])[0]
        link = next((l for l in page["links"] if step and l["ref"] == step["ref"]), None)
        if not link or link["href"].split("#")[0] == url.split("#")[0]:
            return {"url": url, "path": path, "steps": [], "lang": nav.get("lang"), "intro": None}
        if LOGINISH.search(link["label"] + " " + link["href"]):
            return {"url": link["href"], "path": path, "steps": nav["steps"], "lang": nav.get("lang"), "intro": None, "login": True}
        path.append(link["label"][:60])
        url = link["href"]
    return {"url": url, "path": path, "steps": [], "lang": "de", "intro": None}
