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

GUIDE_MODEL = os.environ.get("GUIDE_MODEL") or None     # field explanations (8B is fast enough)
NAV_MODEL = os.environ.get("NAV_MODEL") or None         # picking the next link: one short decision, main model

PRIVATE = re.compile(
    r"kunden|versicherten|versicherungsnummer|police.?nr|geburt|birth|naissance|nascit|iban|konto|bank|compte|conto|account|"
    r"stras|straß|street|rue\b|adress|address|indirizzo|anschrift|wohnadresse|\bvia\b|hausnummer|house number|numero civico|name\b|versicherungsn|versicherte person|empf[aä]nger|beneficiar|b[eé]n[eé]ficiaire|titulaire|intestatari|kontoinhaber|account holder|holder|inhaber|preneur d.?assurance|contraente|numero.{0,4}assicura|ausweis|identit|passport|passeport|passaporto|^\s*assur[ée]e?\s*$|^\s*assicurat[oa]\s*$|^\s*insured\s*$|insured person|personne assur|persona assicurata|^\s*n[or]?\.?\s*$|^\s*nr\.?\s*$|dossier|aktenzeichen|referenznummer|reference n|\bnom\b|\bnome\b|vorname|nachname|prenom|cognome|"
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


def is_private(label: str) -> bool:
    """Identity fields. 'Postcode of your address' asks for a postcode, not the street: not private."""
    if not PRIVATE.search(label or ""):
        return False
    if _groups(label) & {"postcode", "town"} and not STREETISH.search(label):
        rest = ADDRESS_ONLY.sub("", label)
        return bool(PRIVATE.search(rest))
    return True


HARD = {"date", "postcode", "town", "franchise"}   # kinds that must match exactly; topics like contact/format may be phrased loosely


def _groups(label: str) -> set:
    l = (label or "").lower()
    return {g for g, rx in GROUPS.items() if re.search(rx, l)}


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
        kg, kt = _groups(k["label"]), _tokens(k["label"])
        if ((kg & HARD) and not (kg & fg)) or ((fg & HARD) and not (kg & fg & HARD)):
            continue                      # a date never goes into a description field, a postcode never into a name ...
        sc = 3 * len(fg & kg) + len(ft & kt)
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
    v = best["value"]
    if opts:
        o = next((o for o in opts if _same(v, o)), None)
        return o
    return v


def _same(a: str, b: str) -> bool:
    na, nb = re.sub(r"[^0-9a-zà-ü]", "", str(a).lower()), re.sub(r"[^0-9a-zà-ü]", "", str(b).lower())
    if not na or not nb:
        return False
    da, db = re.sub(r"\D", "", na), re.sub(r"\D", "", nb)
    if da and db and da == db:
        return True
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
        if isinstance(obj, dict) and obj.get("ref") in {l["ref"] for l in links}:
            pick = next(l for l in links if l["ref"] == obj["ref"])
    if not pick:   # fallback: most words shared with the goal
        gt = _tokens(goal)
        pick = max(links, key=lambda l: len(gt & _tokens(l["label"] + " " + l.get("href", ""))))
        if not gt & _tokens(pick["label"] + " " + pick.get("href", "")):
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
            fg = _groups(label)
            # it must come from what the caller said, and from a fact of the same kind (a date for a date field ...)
            if not src or IDLIKE.search(sug) or any(((_groups(k["label"]) & HARD) and not (_groups(k["label"]) & fg))
                                                     or ((fg & HARD) and not (_groups(k["label"]) & fg & HARD)) for k in src):
                sug = match(f, facts)
        if private:
            say = (say.rstrip(". ") + ". " if s.get("say") else "") + T["private"][lang]
        steps.append({"ref": ref, "kind": "field", "say": say[:300], "suggest": sug, "private": private, "label": label})
    for f in fields:   # end of the page: the customer presses the button themselves
        if f.get("kind") == "button":
            steps.append({"ref": f["ref"], "kind": "button", "say": T["button"][lang].format(b=(f.get("label") or "OK")[:30]),
                          "private": False})
    out = {"lang": lang, "intro": intro or T["intro"][lang], "steps": steps, "known": facts,
           "model": meta.get("model") if meta else None, "llm_seconds": meta.get("seconds") if meta else None}
    _cache[key] = (time.time(), out)
    return out
