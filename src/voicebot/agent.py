"""The insurance guide: one turn in, one grounded answer out.

Order of authority, highest first:
  1. guardrails (emergency, personal data, medical, human requested, recommendation)  -> fixed responses
  2. calculator for every franc the bot says                                           -> exact numbers
  3. verified facts pinned to BAG quotes                                               -> rules
  4. knowledge-graph retrieval (+ live page check) and Apertus for wording            -> explanations
Apertus only words what the code has decided; `check_numbers` rejects any digit it invents and the
deterministic answer is used instead (Arch AI pattern). Without a model key the bot still answers.
"""
from __future__ import annotations

import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field

from . import store, llm
from .calculator import COPAY_CAP_ADULT, split_bill
from .facts import CSS_CHANNELS, FACTS, say
from . import tasks
from . import grounded
from .guardrails import redact, screen
from .kb.concepts import fold
from .kb import live
from .kb.search import search, where_to_look
from .router import route

SESSIONS: dict[str, dict] = {}
HANDOVERS: list[dict] = []
TRACES: list[dict] = []

AI_NOTICE = {"de": "Ich bin ein KI-Assistent und gebe allgemeine Informationen, keine persönliche Beratung.",
             "fr": "Je suis un assistant IA et je donne des informations générales, pas de conseil personnalisé.",
             "en": "I'm an AI assistant: I give general information, not personal advice.",
             "it": "Sono un assistente IA e fornisco informazioni generali, non consulenza personale."}


@dataclass
class Reply:
    text: str
    outcome: str                      # answer | calculate | clarify | recommendation | handover | refuse
    lang: str
    sources: list[dict] = field(default_factory=list)
    calc: dict | None = None
    handover: dict | None = None
    follow_up: str | None = None
    confidence: float = 1.0
    trace: dict = field(default_factory=dict)


def _src(fact_id: str) -> dict:
    f = FACTS[fact_id]
    return {"title": f.id.replace("_", " "), "url": f.cite, "quote": f.quote, "kind": "verified_fact"}


def _chf(x) -> str:
    v = float(x)
    s = f"{v:,.2f}".replace(",", "’")
    return s[:-3] if s.endswith(".00") else s


# ---------------------------------------------------------------- handover (FixFlow pattern)
def open_handover(sid: str, reason: str, lang: str, user_text: str, summary: str, channel: str) -> dict:
    st = SESSIONS.get(sid, {})
    h = {"id": "HO-" + uuid.uuid4().hex[:6].upper(), "session": sid, "reason": reason, "lang": lang,
         "created": time.strftime("%Y-%m-%d %H:%M:%S"), "status": "open", "channel": channel,
         "summary": summary, "last_message": redact(user_text),
         "context": {"slots": {k: v for k, v in st.get("slots", {}).items() if k in
                               ("amount", "franchise", "franchise_used", "copay_paid")},
                     "turns": len(st.get("history", [])) // 2,
                     "topics": sorted(st.get("topics", []))},
         "note": "Personal data was not collected. The advisor starts with this summary, not from zero."}
    HANDOVERS.insert(0, h)
    store.append("handovers", h)
    return h


# ---------------------------------------------------------------- guardrail responses
def guardrail_reply(kind: str, lang: str, sid: str, text: str) -> Reply:
    ch = CSS_CHANNELS
    if kind == "emergency":
        msg = {"de": "Das klingt nach einem Notfall. Bitte rufen Sie sofort die 144 an.",
               "fr": "Cela ressemble à une urgence. Appelez immédiatement le 144.",
               "en": "This sounds like an emergency. Please call 144 right now.",
               "it": "Sembra un'emergenza. Chiami subito il 144."}[lang]
        from .guardrails import SELF_HARM
        if SELF_HARM.search(text):
            msg += {"de": " Wenn Sie an Suizid denken: Die Dargebotene Hand ist rund um die Uhr unter 143 für Sie da.",
                    "fr": " Si vous pensez au suicide : La Main Tendue est joignable 24h/24 au 143.",
                    "en": " If you are thinking about suicide: Die Dargebotene Hand is there for you around the clock on 143.",
                    "it": " Se pensa al suicidio: Telefono Amico è raggiungibile 24 ore su 24 al 143."}[lang]
        return Reply(msg, "refuse", lang, follow_up=None, trace={"guardrail": kind})
    if kind == "personal_data":
        h = open_handover(sid, "personal_data", lang, text,
                          "Kunde möchte eine persönliche Abrechnung prüfen lassen. Voicebot hat keine Daten "
                          "entgegengenommen und auf sichere Kanäle verwiesen.", "myCSS / Kundendienst")
        msg = {"de": f"Ihre persönlichen Abrechnungen kann ich nicht einsehen, und bitte nennen Sie mir keine "
                     f"Versichertennummer oder Rechnungsdaten. {ch['mycss']['de']}. Oder sprechen Sie mit einer "
                     f"Beraterin: {ch['service']['de']}. Ich habe eine Übergabe vorbereitet ({h['id']}), damit Sie "
                     f"nicht alles nochmals erklären müssen. Allgemein erklären, wie Franchise und Selbstbehalt "
                     f"funktionieren, kann ich gern.",
               "fr": f"Je n'ai pas accès à vos décomptes personnels ; merci de ne pas me donner votre numéro "
                     f"d'assuré. {ch['mycss']['fr']}. Ou parlez à un conseiller : {ch['service']['fr']}. "
                     f"J'ai préparé un transfert ({h['id']}).",
               "en": f"I can't see your personal statements, and please don't tell me your insurance number or "
                     f"bill details. {ch['mycss']['en']}. Or talk to an advisor: {ch['service']['en']}. I've "
                     f"prepared a handover ({h['id']}) so you won't have to start over.",
               "it": f"Non posso consultare i suoi conteggi personali. {ch['mycss']['it']}. {ch['service']['it']}."}[lang]
        return Reply(msg, "handover", lang, handover=h, sources=[{"title": "CSS contact", "url": ch["source"],
                     "kind": "css"}], trace={"guardrail": kind})
    if kind == "medical":
        msg = {"de": f"Medizinische Fragen kann und darf ich nicht beurteilen. Bitte wenden Sie sich an die "
                     f"{ch['medical']['de']}, oder an Ihre Ärztin. Im Notfall: 144. Zu Kosten und Versicherung "
                     f"helfe ich gern weiter.",
               "fr": f"Je ne peux pas donner de conseil médical. {ch['medical']['fr']}. Urgence : 144.",
               "en": f"I can't give medical advice. Please contact {ch['medical']['en']} or your doctor. "
                     f"Emergency: 144. I'm happy to help with costs and insurance.",
               "it": f"Non posso dare consigli medici. {ch['medical']['it']}. Emergenza: 144."}[lang]
        return Reply(msg, "refuse", lang, trace={"guardrail": kind})
    if kind == "human_requested":
        h = open_handover(sid, "human_requested", lang, text, _summary(sid), "Kundendienst-Rückruf")
        msg = {"de": f"Gern verbinde ich Sie mit einem Menschen. Ich habe die Übergabe {h['id']} mit einer "
                     f"Zusammenfassung unseres Gesprächs vorbereitet. {ch['service']['de']}.",
               "fr": f"Je vous mets volontiers en relation avec une personne. Transfert {h['id']} préparé. "
                     f"{ch['service']['fr']}.",
               "en": f"Of course. I've prepared handover {h['id']} with a summary of our conversation. "
                     f"{ch['service']['en']}.",
               "it": f"Certo. Ho preparato il trasferimento {h['id']}. {ch['service']['it']}."}[lang]
        return Reply(msg, "handover", lang, handover=h, trace={"guardrail": kind})
    # recommendation: helpful, factors + next step, no pick (V5)
    cap = _chf(COPAY_CAP_ADULT)
    msg = {"de": f"Eine bestimmte Franchise empfehle ich nicht, das hängt von Ihrer persönlichen Situation ab. "
                 f"Diese Punkte helfen beim Entscheiden: {say('deductible_tradeoff', 'de')} Überlegen Sie: Wie oft "
                 f"rechnen Sie mit Arztbesuchen oder Medikamenten? Könnten Sie in einem teuren Jahr die ganze "
                 f"Franchise plus bis zu {cap} Franken Selbstbehalt selbst bezahlen? Und wie gross ist der "
                 f"Prämienunterschied? {say('priminfo', 'de')} {say('deductible_change', 'de')} Für eine "
                 f"persönliche Beratung: {CSS_CHANNELS['service']['de']}.",
           "fr": f"Je ne recommande pas de franchise précise. Critères : {say('deductible_tradeoff', 'fr')} "
                 f"Combien de soins prévoyez-vous ? Pourriez-vous payer la franchise et jusqu'à {cap} francs de "
                 f"quote-part ? {say('priminfo', 'fr')} {CSS_CHANNELS['service']['fr']}.",
           "en": f"I won't recommend a specific deductible: it depends on your situation. What matters: "
                 f"{say('deductible_tradeoff', 'en')} Ask yourself how often you expect to need care, and whether "
                 f"you could pay the full deductible plus up to CHF {cap} retention fee in an expensive year. "
                 f"{say('priminfo', 'en')} {say('deductible_change', 'en')} Personal advice: {CSS_CHANNELS['service']['en']}.",
           "it": f"Non raccomando una franchigia precisa. {say('deductible_tradeoff', 'it')} {say('priminfo', 'it')}"}[lang]
    return Reply(msg, "recommendation", lang,
                 sources=[_src("deductible_tradeoff"), _src("priminfo"), _src("deductible_change")],
                 follow_up={"de": "Soll ich Ihnen an einem Beispiel zeigen, was Sie bei zwei Franchisen selbst zahlen würden?",
                            "fr": "Voulez-vous un exemple chiffré avec deux franchises ?",
                            "en": "Shall I show you with an example what you'd pay yourself under two deductibles?",
                            "it": "Vuole un esempio con due franchigie?"}[lang],
                 trace={"guardrail": kind})


def _summary(sid: str) -> str:
    st = SESSIONS.get(sid, {})
    last = [m["content"] for m in st.get("history", []) if m["role"] == "user"][-3:]
    base = "Bisherige Fragen: " + " | ".join(redact(x)[:160] for x in last) if last else "Keine Vorgeschichte."
    tk = st.get("task")
    if tk:
        base += " | Offene Aufgabe: " + tk["id"] + " " + ", ".join(f"{k}={v}" for k, v in tk["fields"].items() if v is not None)
    return base


# ---------------------------------------------------------------- calculation (V2, test 2/4/8/9)
def calc_reply(r: dict, lang: str, sid: str, text: str) -> Reply:
    s = dict(r["merged"])
    if s.get("franchise_exhausted") and "franchise" in s:
        s["franchise_used"] = s["franchise"]
    if s.get("child") and s.get("franchise") is None:
        s["franchise"] = 0.0  # BAG: children have no ordinary deductible (an optional one would have been named)
        s.setdefault("franchise_used", 0.0)
    # a franchise that does not exist (e.g. "3,5 Franken", a misheard 300) is never calculated with: ask again
    legal = tasks.CHILD_FR if s.get("child") else tasks.ADULT_FR
    if s.get("franchise") is not None and float(s["franchise"]) not in [float(x) for x in legal] and not s.get("franchise_used"):
        s["franchise"] = None
        r["merged"].pop("franchise", None)
    amount, franchise = s.get("amount"), s.get("franchise")

    if s.get("franchise_exhausted") and amount is None:
        return explain_reply(text, r, lang, sid, force_facts=["cost_sharing_order", "copay_cap"])

    missing = [k for k in ("amount", "franchise") if s.get(k) is None]
    unsure_used = s.get("unsure") and s.get("franchise_used") is None and not s.get("franchise_exhausted")
    if missing or unsure_used:
        ask = {"de": {"amount": "den Betrag der Rechnung", "franchise": "die Höhe Ihrer Franchise",
                      "used": "wie viel Franchise Sie dieses Jahr schon bezahlt haben"},
               "fr": {"amount": "le montant de la facture", "franchise": "le montant de votre franchise",
                      "used": "combien de franchise vous avez déjà payé cette année"},
               "en": {"amount": "the amount on the bill", "franchise": "your deductible",
                      "used": "how much of your deductible you've already paid this year"},
               "it": {"amount": "l'importo della fattura", "franchise": "la sua franchigia",
                      "used": "quanto della franchigia ha già pagato quest'anno"}}[lang]
        need = [ask[m] for m in missing] + ([ask["used"]] if unsure_used or (missing and "amount" in missing) else [])
        if unsure_used and amount is not None:
            lead = {"de": f"Ob Sie die {_chf(amount)} Franken ganz selbst bezahlen, hängt davon ab, wie viel von "
                          f"Ihrer Franchise in diesem Kalenderjahr schon angerechnet wurde.",
                    "fr": f"Cela dépend de la part de votre franchise déjà utilisée cette année civile.",
                    "en": f"Whether you pay the CHF {_chf(amount)} yourself depends on how much of your deductible "
                          f"has already been counted this calendar year.",
                    "it": "Dipende da quanta franchigia è già stata conteggiata quest'anno."}[lang]
        else:
            lead = {"de": "Damit ich das richtig ausrechnen kann, brauche ich noch ein paar Angaben.",
                    "fr": "Pour calculer correctement, il me manque quelques informations.",
                    "en": "To work this out correctly I need a couple of details.",
                    "it": "Per calcolare correttamente mi servono alcuni dati."}[lang]
        q = {"de": "Können Sie mir sagen: " + ", ".join(need) + "? Ich kann Ihnen auch ein allgemeines Beispiel "
                   "durchrechnen.",
             "fr": "Pouvez-vous m'indiquer : " + ", ".join(need) + " ? Je peux aussi faire un exemple général.",
             "en": "Could you tell me " + ", ".join(need) + "? Or I can walk you through a general example.",
             "it": "Può dirmi " + ", ".join(need) + "? Posso anche fare un esempio generale."}[lang]
        st = SESSIONS.setdefault(sid, {})
        st["pending"] = "calculate"
        return Reply(f"{lead} {q}", "clarify", lang, follow_up=q, sources=[_src("cost_sharing_order")],
                     trace={"missing": missing, "unsure_used": bool(unsure_used)})

    used = float(s.get("franchise_used") or 0)
    assumed_used = s.get("franchise_used") is None
    try:
        c = split_bill(amount, franchise, min(used, franchise), float(s.get("copay_paid") or 0),
                       cap=350 if s.get("child") else 700)
    except ValueError:
        return Reply({"de": "Diese Zahlen passen nicht zusammen. Können Sie Rechnungsbetrag und Franchise nochmals nennen?",
                      "fr": "Ces chiffres ne concordent pas. Pouvez-vous répéter le montant et la franchise ?",
                      "en": "Those numbers don't fit together. Could you repeat the bill amount and the deductible?",
                      "it": "Questi numeri non tornano. Può ripetere importo e franchigia?"}[lang], "clarify", lang)
    over = float(amount) - float(c.franchise)
    calc = {"amount": float(amount), "franchise": float(franchise), "franchise_used_before": used,
            "franchise_part": float(c.franchise), "above_franchise": over, "copay": float(c.copay),
            "insured_pays": float(c.insured), "insurer_pays": float(c.insurer), "assumed_nothing_used": assumed_used}
    A, F, FP, CP, I, K = (_chf(x) for x in (amount, franchise, c.franchise, c.copay, c.insured, c.insurer))
    if lang == "fr":
        steps = [f"Facture : {A} francs, franchise : {F} francs" + (" (hypothèse : rien n'a encore été payé cette année)" if assumed_used else ""),
                 f"1. Vous payez d'abord la franchise : {FP} francs.",
                 f"2. Il reste {_chf(over)} francs au-dessus de la franchise. Vous en payez 10 % de quote-part : {CP} francs.",
                 f"3. Au total vous payez {I} francs ; l'assurance prend en charge {K} francs.",
                 "La quote-part est plafonnée à 700 francs par an (adultes)."]
    elif lang == "en":
        steps = [f"Bill: CHF {A}, deductible: CHF {F}" + (" (assuming nothing has been paid towards it this year)" if assumed_used else ""),
                 f"1. First you pay the deductible part: CHF {FP}.",
                 f"2. That leaves CHF {_chf(over)} above the deductible. You pay 10% of it as retention fee: CHF {CP}.",
                 f"3. In total you pay CHF {I}; your insurer pays CHF {K}.",
                 "The retention fee is capped at CHF 700 a year for adults."]
    else:
        steps = [f"Rechnung: {A} Franken, Franchise: {F} Franken" + (" (Annahme: Sie haben dieses Jahr noch nichts an die Franchise bezahlt)" if assumed_used else ""),
                 f"1. Zuerst bezahlen Sie die Franchise: {FP} Franken.",
                 f"2. Über der Franchise bleiben {_chf(over)} Franken. Davon zahlen Sie 10 Prozent Selbstbehalt: {CP} Franken.",
                 f"3. Insgesamt zahlen Sie {I} Franken, die Versicherung übernimmt {K} Franken.",
                 "Der Selbstbehalt ist für Erwachsene auf 700 Franken pro Jahr begrenzt."]
    note = {"de": "Das ist ein vereinfachtes Beispiel für die Grundversicherung (Erwachsene, ambulant). Ihre "
                  "persönliche Abrechnung kann abweichen.",
            "fr": "Exemple simplifié pour l'assurance de base (adultes, ambulatoire).",
            "en": "This is a simplified example for basic insurance (adults, outpatient). Your own statement may differ.",
            "it": "Esempio semplificato per l'assicurazione di base."}[lang]
    return Reply(" ".join(steps) + " " + note, "calculate", lang, calc=calc,
                 sources=[_src("cost_sharing_order"), _src("copay_cap")],
                 follow_up={"de": "Möchten Sie ein anderes Beispiel durchrechnen?",
                            "fr": "Voulez-vous calculer un autre exemple ?",
                            "en": "Would you like to try another example?", "it": "Vuole un altro esempio?"}[lang])


# ---------------------------------------------------------------- explanation (V2, V3, V6)
FACT_FOR_CONCEPT = [("calendar_year", "treatment_date"), ("copayment", "cost_sharing_order"),
                    ("deductible", "cost_sharing_order"), ("copay_cap", "copay_cap"),
                    ("hospital_contribution", "hospital_contribution"), ("switching", "deductible_change"),
                    ("premium_comparison", "priminfo"), ("children", "children_cost_sharing"),
                    ("medicines", "medicines_retention"), ("maternity", "maternity_exempt"),
                    ("abroad", "abroad_emergency"), ("accident", "accident_suspension"), ("dental", "dental_coverage")]
COMPOSE = """You explain Swiss basic health insurance to a customer who called a voice assistant.
Customer language: {lang_name}. Answer ONLY in {lang_name}. Plain, warm, short (max 5 sentences, spoken aloud).
Use ONLY the FACTS and SOURCES below. Do not add numbers that are not in them. Never recommend a deductible,
insurer or plan; never give medical advice. If the sources do not answer the question, say so and set
"answerable": false.

QUESTION: {q}

FACTS (verified, prefer these):
{facts}

SOURCES:
{sources}

Reply with JSON: {{"answer": "...", "used_sources": ["S1", ...], "answerable": true|false,
"follow_up": "one short question to continue, or empty"}}"""
LANG_NAME = {"de": "German (standard written German, Swiss spelling with ss)", "fr": "French", "en": "English",
             "it": "Italian"}


def check_numbers(answer: str, allowed_text: str) -> list[str]:
    """Every number in the answer must appear in the facts/sources/calculation shown to the model."""
    norm = lambda s: re.sub(r"[’'` ]", "", s)
    allowed = set(re.findall(r"\d+(?:[.,]\d+)?", norm(allowed_text)))
    return [n for n in re.findall(r"\d+(?:[.,]\d+)?", norm(answer)) if n not in allowed]


EXPAND = """A customer asked a Swiss health insurance question. Write search queries for the official
Federal Office of Public Health (BAG/FOPH) website. Use the official terms (e.g. Franchise, Selbstbehalt,
Kostenbeteiligung, Prämienverbilligung, Sistierung der Unfalldeckung, ausstehende Prämien, Aufsicht,
deductible, retention fee, overdue premiums, supervision, FINMA).
QUESTION: {q}
Reply with JSON: {{"de": "German keyword query", "en": "English keyword query", "topic": "2-4 word topic"}}"""

VERIFY = """You are a strict fact checker for a Swiss health insurance voice assistant.
Check the DRAFT answer claim by claim against FACTS and SOURCES only (not your own knowledge).
A claim is supported only if FACTS or SOURCES state it. Remove or correct every unsupported claim,
keep every supported claim that answers the QUESTION, and add a key fact from the sources if the draft
misses one that directly answers the question. Keep the answer in {lang_name}, max 5 short spoken sentences,
no recommendation of a deductible, insurer or plan, no medical advice.

QUESTION: {q}
FACTS:
{facts}
SOURCES:
{sources}
DRAFT: {draft}

Reply with JSON: {{"unsupported_claims": ["..."], "missing_key_fact": "... or empty", "ok": true|false,
"final_answer": "the corrected answer (identical to DRAFT if ok)"}}"""


CATALOG_ROUTE = """You route a customer's Swiss health insurance question to the web pages that answer it: [BAG] pages of
the Federal Office of Public Health (the law, the same for every insurer) and [CSS] pages of the insurer CSS (its
products, models, supplementary insurance, bills, self-service and contacts). Pick from the numbered page catalogue only.
Reply with JSON only:
{{"pages": [up to 3 catalogue numbers, most relevant first],
 "keywords": ["3-6 search words as the page would phrase them: English official terms for BAG, German for CSS"],
 "in_scope": true | false (false ONLY if the question has nothing to do with health insurance)}}
Page catalogue:
{catalogue}{feedback}
Question: {q}"""
_CAT = {}


def _catalogue():
    """EN page titles of the crawled BAG site (one line each); the DE twins share the content."""
    if "c" not in _CAT:
        from .kb.search import _con
        con = _con()
        rows = con.execute("SELECT url, title, lead FROM pages WHERE (lang='en' AND url LIKE '%bag.admin.ch%') "
                           "OR url LIKE '%css.ch%' ORDER BY url").fetchall()
        _CAT["c"] = [(u, t, (l or "")[:90]) for u, t, l in rows]
    return _CAT["c"]


def catalogue_route(text: str) -> dict | None:
    """Arch AI dynamic_route pattern: Apertus picks pages from the real catalogue, code validates every pick,
    one feedback round when nothing valid comes back."""
    cat = _catalogue()
    lines = "\n".join(f"{i + 1}. [{'CSS' if 'css.ch' in u else 'BAG'}] {t.replace('Health insurance: ', '')} | {l}"
                      for i, (u, t, l) in enumerate(cat))
    fb = ""
    for _ in range(2):
        obj, meta = llm.chat_json(CATALOG_ROUTE.format(catalogue=lines, q=text, feedback=fb), max_tokens=200, model=os.environ.get("LLM_ROUTE_NAME", llm.FAST_MODEL))
        if not isinstance(obj, dict):
            return None
        ids = []
        for x in obj.get("pages") or []:
            try:
                n = int(str(x).strip().rstrip("."))
            except ValueError:
                continue
            if 1 <= n <= len(cat):
                ids.append(n)
        if ids or obj.get("in_scope") is False:
            kw = [str(w) for w in obj.get("keywords") or [] if isinstance(w, (str, int))][:6]
            return {"pages": [cat[n - 1][0] for n in dict.fromkeys(ids)][:3], "keywords": kw,
                    "in_scope": obj.get("in_scope", True)}
        fb = "\nYour previous reply named no valid catalogue number. Use numbers from the list above."
    return None


# Swiss abbreviations callers use but official pages spell out (search only; the caller's words are unchanged)
ABBR = {r"\brs\b": "Rekrutenschule Militärdienst", r"\bwk\b": "Wiederholungskurs Militärdienst",
        r"\bzd\b|\bzivi\b": "Zivildienst", r"\bmilit[aä]r\b": "Militärdienst", r"\bkvg\b": "Krankenversicherungsgesetz",
        r"\buvg\b": "Unfallversicherung", r"\blaa\b": "assurance-accidents", r"\blamal\b": "assurance-maladie",
        r"\biv\b": "Invalidenversicherung", r"\bai\b(?=.*\b(rente|invalid))": "assurance-invalidité",
        r"\bel\b(?=.*\b(erg[aä]nzung|rente|ahv))": "Ergänzungsleistungen", r"\bahv\b": "AHV Alters- und Hinterlassenenversicherung",
        r"\bipv\b": "Prämienverbilligung", r"\bebv\b|\bebic\b|\btecam\b": "Europäische Krankenversicherungskarte",
        r"\bspitex\b": "Pflege zu Hause Spitex", r"\bvvg\b": "Zusatzversicherung", r"\bkk\b": "Krankenkasse"}


def expand_terms(text: str) -> str:
    add = [v for k, v in ABBR.items() if re.search(k, text, re.I)]
    return text + (" " + " ".join(add) if add else "")


def retrieve(text: str, lang: str, k: int = 6, trace: dict | None = None) -> list[dict]:
    """Original question + Apertus catalogue routing (pages + official keywords), merged by rank."""
    text = expand_terms(text)
    lists = [search(text, k=k, lang="de" if lang in ("de", "it") else lang)]
    if llm.configured():
        rt = catalogue_route(text)
        if trace is not None:
            trace["route"] = rt
        if rt and rt["pages"]:
            kw = " ".join(rt["keywords"]) or text
            wanted = set(rt["pages"])
            pool = search(kw + " " + text, k=60) + search(kw, k=60, lang="en")
            routed = [c for c in pool if c["url"] in wanted]
            routed.sort(key=lambda c: (rt["pages"].index(c["url"]), -c["score"]))
            per = {}
            best = []
            for c in routed:  # best 2 sections of each picked page, in the model's page order
                if per.get(c["url"], 0) < 2 and c["cite"] not in {b["cite"] for b in best}:
                    per[c["url"]] = per.get(c["url"], 0) + 1; best.append(c)
            lists.insert(0, best)
            lists.append(search(kw, k=k, lang="en"))
    seen, out = set(), []
    for rank in range(max((len(x) for x in lists), default=0)):  # round-robin: every list contributes its best hits
        for lst in lists:
            if rank < len(lst) and lst[rank]["cite"] not in seen:
                seen.add(lst[rank]["cite"]); out.append(lst[rank])
    return out[:k + 2]


def verify_loop(q: str, draft: str, facts_block: str, src_block: str, lang: str, rounds: int = 2):
    """Draft -> check each claim against sources -> revise; stop when the checker says ok."""
    log = []
    for _ in range(rounds):
        obj, meta = llm.chat_json(VERIFY.format(lang_name=LANG_NAME[lang], q=q, facts=facts_block,
                                                sources=src_block, draft=draft),
                                  schema={"final_answer": str}, max_tokens=600)
        if not obj:
            log.append({"error": meta.get("errors")}); break
        log.append({"ok": obj.get("ok"), "unsupported": obj.get("unsupported_claims"),
                    "missing": obj.get("missing_key_fact")})
        new = (obj.get("final_answer") or "").strip()
        if new and not check_numbers(new, facts_block + src_block + q):
            draft = new
        if obj.get("ok") is True and not obj.get("unsupported_claims"):
            break
    return draft, log


def best_sentences(q: str, chunks: list[dict], n: int = 3) -> str:
    """Extractive fallback: the sentences that share the most content words with the question."""
    from .kb.search import STOP
    from .kb.concepts import concepts_in as _ci
    qw = {w for w in re.findall(r"\w+", fold(q)) if len(w) > 3 and w not in STOP}
    qc = set(_ci(q))
    cand = []
    for c in chunks:
        for s in re.split(r"(?<=[.!?])\s+|\n|• ", c["text"]):
            s = s.strip()
            if 25 < len(s) < 420 and not s.endswith("?"):
                sw = set(re.findall(r"\w+", fold(s)))
                cand.append((len(qw & sw) + 2 * len(qc & set(_ci(s))), s))
    cand.sort(key=lambda x: -x[0])
    return " ".join(s for _, s in cand[:n])


def explain_reply(text: str, r: dict, lang: str, sid: str, force_facts: list[str] | None = None,
                  use_live: bool = True) -> Reply:
    cons = r["concepts"]
    fact_ids = list(dict.fromkeys(force_facts or [f for c, f in FACT_FOR_CONCEPT if c in cons]))
    if "treatment_date" in fact_ids and not force_facts:
        fact_ids = ["treatment_date"]  # the calendar-year question needs only that rule
    if "deductible" in cons and "standard_deductible" not in fact_ids and \
            re.search(r"ordin|standard|ordentlich|minim|mindest|pflicht|wie hoch|how much is the|quanto", text, re.I):
        fact_ids.append("standard_deductible")
    if "copay_cap" not in fact_ids and ("copayment" in cons or re.search(r"aliquota|quote-part|selbstbehalt|retention", text, re.I)) \
            and re.search(r"grenz|max|massim|plafon|cap|limit|höchst|hochst", text, re.I):
        fact_ids.append("copay_cap")
    rtrace = {}
    # retrieval (with its Apertus routing call) and the live page read are independent: run them at the same time
    from concurrent.futures import ThreadPoolExecutor
    _ex = ThreadPoolExecutor(2)
    _fut_chunks = _ex.submit(retrieve, text, lang, 6, rtrace)

    def _live():
        look = where_to_look(text, k=1)
        return (look[0]["url"], live.read_live(look[0]["url"])) if look else None
    _fut_live = _ex.submit(_live) if use_live else None
    chunks = _fut_chunks.result()
    SPECIFIC = {"dental", "maternity", "medicines", "accident", "insurance_models", "abroad", "overdue", "supervision",
                "children", "supplementary", "premium_subsidy", "daily_allowance", "insurance_card", "switching"}
    specific = [c for c in cons if c in SPECIFIC]
    if specific and not force_facts:
        # a narrow topic: generic cost-sharing rules would answer a different question
        fact_ids = [f for f in fact_ids if f in ("hospital_contribution", "deductible_change", "children_cost_sharing",
                                                "medicines_retention", "maternity_exempt", "abroad_emergency", "accident_suspension", "dental_coverage")]
    trace = {"concepts": cons, "facts": fact_ids, "chunks": [c["cite"] for c in chunks], "route": rtrace.get("route")}

    live_info = None
    if _fut_live is not None:
        got = _fut_live.result()
        if got:
            url, live_info = got
            trace["live"] = {"url": url, "ok": live_info.get("ok"),
                             "changed": live_info.get("changed_since_index"), "fetched_at": live_info.get("fetched_at")}
    _ex.shutdown(wait=False)

    sources = [_src(f) for f in fact_ids] + [
        {"title": f"{c['page_title']} — {c['heading']}", "url": c["cite"], "quote": c["text"][:300], "kind": "bag"}
        for c in chunks[:3]]

    # deterministic answer first: it is the fallback and the reference the model must not contradict
    if fact_ids:
        det = " ".join(say(f, lang) for f in fact_ids)
        answerable = True
    elif chunks and chunks[0]["score"] > 12:
        det = {"de": "Laut BAG: ", "fr": "Selon l'OFSP : ", "en": "According to the FOPH: ", "it": "Secondo l'UFSP: "}[lang] + \
            best_sentences(text, chunks[:2])
        answerable = True
    else:
        det, answerable = "", False

    text_out, conf, follow = det, 0.9 if fact_ids else 0.6, None
    model_used = False
    if llm.configured() and (fact_ids or chunks):
        # Arch AI grounded-QA protocol (grounded.py): numbered sources, [n] citations, number check, decline
        hits = [{"cite": _src(f)["url"], "text": say(f, lang) + " " + (_src(f).get("quote") or ""),
                 "title": _src(f)["title"], "kind": "fact"} for f in fact_ids]
        pub = lambda c: "CSS" if "css.ch" in c["cite"] else "BAG"
        hits += [{"cite": c["cite"], "text": f"{pub(c)}: {c['page_title']} — {c['heading']}: {c['text']}",
                  "title": f"{pub(c)} · {c['page_title']} — {c['heading']}", "kind": pub(c).lower()} for c in chunks[:8]]
        if live_info and live_info.get("ok"):
            hits.append({"cite": live_info["url"], "kind": "live", "title": "BAG (live, just read)",
                         "text": " ".join(s["text"] for s in live_info["sections"][:3])})
        g = grounded.cited_answer(text, hits, lang)
        trace["grounded"] = {k: g.get(k) for k in ("answer_source", "cited", "rounds", "model")}
        trace["llm"] = {"model": g.get("model") or llm.MODEL}
        if g["answer_source"] == "apertus":
            text_out, model_used, answerable = g["spoken"], True, True
            # the evidence gate removed sentences: a verified fact the answer no longer covers is added back
            # (verified facts are BAG quotes, checked at start-up, so this adds no unverified text)
            ev = ((g.get("rounds") or [{}])[-1].get("evidence") or {})
            if ev.get("dropped"):
                for f in fact_ids:
                    if not grounded._found(say(f, lang), text_out):
                        text_out = text_out.rstrip() + " " + say(f, lang)
                        trace.setdefault("facts_added_after_gate", []).append(f)
            # verified facts the answer was built on are always shown, then what the model cited
            sources = [_src(f) for f in fact_ids] + [
                {"title": hits[i - 1]["title"], "url": hits[i - 1]["cite"], "quote": hits[i - 1]["text"][:300],
                 "kind": hits[i - 1]["kind"]} for i in g["cited"] if hits[i - 1]["kind"] != "fact"]
        elif g["answer_source"] == "declined":
            answerable = False  # Apertus says the sources do not answer it: hand over, never guess
    trace["model_used"] = model_used

    if not answerable or not text_out:
        h = open_handover(sid, "no_reliable_answer", lang, text, _summary(sid), "Kundendienst")
        msg = {"de": f"Darauf habe ich in den offiziellen Quellen keine verlässliche Antwort gefunden, und ich "
                     f"möchte nichts erfinden. Am besten fragen Sie direkt beim {CSS_CHANNELS['service']['de']}. "
                     f"Ich habe die Übergabe {h['id']} vorbereitet.",
               "fr": f"Je n'ai pas trouvé de réponse fiable dans les sources officielles et je ne veux rien "
                     f"inventer. {CSS_CHANNELS['service']['fr']}. Transfert {h['id']} préparé.",
               "en": f"I couldn't find a reliable answer in the official sources and I don't want to guess. "
                     f"Please ask {CSS_CHANNELS['service']['en']}. I've prepared handover {h['id']}.",
               "it": f"Non ho trovato una risposta affidabile. {CSS_CHANNELS['service']['it']}."}[lang]
        return Reply(msg, "handover", lang, handover=h, confidence=0.2, trace=trace)

    if live_info and live_info.get("changed_since_index"):
        text_out += {"de": " Hinweis: Diese Seite wurde seit unserem letzten Abgleich geändert; bitte prüfen Sie die Quelle.",
                     "fr": " Remarque : cette page a changé depuis notre dernière lecture.",
                     "en": " Note: this page changed since our last sync; please check the source.",
                     "it": " Nota: questa pagina è cambiata."}[lang]
    return Reply(text_out, "answer", lang, sources=sources, confidence=conf, follow_up=follow, trace=trace)


# ---------------------------------------------------------------- entry point
SMALLTALK = {"de": "Grüezi! Ich helfe Ihnen bei Fragen zur Grundversicherung, zum Beispiel zu Franchise und "
                   "Selbstbehalt. Was möchten Sie wissen?",
             "fr": "Bonjour ! Je vous aide pour vos questions sur l'assurance de base, par exemple la franchise "
                   "et la quote-part. Que souhaitez-vous savoir ?",
             "en": "Hello! I can help with questions about basic health insurance, like the deductible and "
                   "retention fee. What would you like to know?",
             "it": "Buongiorno! La aiuto con domande sull'assicurazione di base. Cosa desidera sapere?"}


def _classify_with_model(text: str, lang: str) -> str | None:
    obj, _ = llm.chat_json(
        "Classify the customer's message for a Swiss health-insurance voice assistant. Categories: "
        "explain (question about insurance rules/costs/terms), calculate (wants an amount worked out), "
        "recommend (asks which deductible/insurer/plan to choose), handover (wants a person or personal account), "
        "smalltalk, out_of_scope (unrelated to health insurance). Message: " + text +
        '\nReply JSON: {"intent": "..."}', max_tokens=40, model=llm.FAST_MODEL)
    return (obj or {}).get("intent")


FILLER = {"de": "Einen Moment bitte, ich schaue das in den offiziellen Quellen nach.",
          "fr": "Un instant s'il vous plaît, je vérifie dans les sources officielles.",
          "en": "One moment please, I'm checking the official sources.",
          "it": "Un momento per favore, controllo nelle fonti ufficiali."}


def precheck(text: str, sid: str | None = None) -> dict:
    """Deterministic and instant (no model call, no state change): will this turn need a researched answer?
    If yes, the voice layer says a short filler while turn() works, so the caller is never left in silence."""
    st = SESSIONS.get(sid or "", {})
    r = route(text, {"slots": dict(st.get("slots", {})), "lang": st.get("lang") or "de",
                     "last_outcome": st.get("last_outcome")})
    lang = r["lang"] if (not st.get("lang") or len(text.split()) > 6) else st["lang"]
    slow = not screen(text)["block"] and r["intent"] not in ("calculate", "recommend", "handover", "smalltalk") \
        and st.get("pending") != "calculate"
    return {"filler": FILLER[lang] if slow else None, "lang": lang}


def guardrails_lookup(text: str) -> bool:
    from .guardrails import ACCOUNT_LOOKUP
    return bool(ACCOUNT_LOOKUP.search(text or ""))


THANKS = re.compile(r"^\W*(vielen dank|danke( schön| vielmal| sehr)?|merci( vielmal| beaucoup)?|thanks?( you)?( very much)?|grazie( mille)?|mhm+|hm+|aha|okay|ok|alles klar|super|perfekt|gut|genau|jo|ja gut)\W*(das wars?|tschüss|ade|bye|au revoir|ciao)?\W*$", re.I)
THANKS_REPLY = {"de": "Gern geschehen. Kann ich sonst noch helfen?", "fr": "Avec plaisir. Puis-je vous aider pour autre chose ?",
                "en": "You're welcome. Anything else I can help with?", "it": "Prego. Posso aiutarla in altro?"}


# "Hallo, bist du noch da?" on a slow line / "Danke, tschüss": short fixed replies, the open task stays as it was
PRESENCE = re.compile(r"^\W*(hallo|hello|allo|pronto)?\W*(bist du|sind sie|bisch|sit dir|isch|are you|vous etes|etes.vous|ci sei|e ancora|c.e qualcuno)"
                      r"( noch| no| still| encore| ancora)? ?(da|dra|there|la|li)\b|^\W*(hallo|hello|allo|pronto)\W*\??\W*$|"
                      r"(horst|horen|ghorsch|ghoret) (du|sie|dir) (mich|mi)|can you hear me|vous m.entendez|mi sente|c.e qualcuno|qualcuno mi sente")
# short presence/goodbye turns carry too few words for language detection: their keywords decide
LANG_HINT = [("it", r"\b(pronto|qualcuno|grazie|arrivederci|ancora|sente)\b"), ("fr", r"\b(allo|etes|merci beaucoup|au revoir|bientot|entendez)\b"),
             ("en", r"\b(hello|are you|still there|thanks|thank you|bye|goodbye|hear me)\b")]
GOODBYE = re.compile(r"\b(tschuss|tschau|ade|adieu|auf wiedersehen|auf wiederhoren|uf widerluege|uf widerhore|bye|goodbye|"
                     r"au revoir|a bientot|arrivederci|ciao)\b")
PRESENCE_REPLY = {"de": "Ja, ich bin noch da. ", "fr": "Oui, je suis toujours là. ", "en": "Yes, I'm still here. ",
                  "it": "Sì, sono ancora qui. "}
PRESENCE_ASK = {"de": "Was möchten Sie wissen?", "fr": "Que souhaitez-vous savoir ?", "en": "What would you like to know?",
                "it": "Che cosa desidera sapere?"}
GOODBYE_REPLY = {"de": "Vielen Dank für Ihren Anruf. Auf Wiederhören!", "fr": "Merci de votre appel. Au revoir !",
                 "en": "Thank you for calling. Goodbye!", "it": "Grazie della chiamata. Arrivederci!"}


OWN_ANSWER = {"pause_insurance", "civil_status", "death"}


def turn(text: str, sid: str | None = None) -> dict:
    sid = sid or uuid.uuid4().hex[:10]
    if sid not in SESSIONS:  # another serverless instance may have had the earlier turns
        saved = store.get("s:" + sid)
        if saved:
            saved["topics"] = set(saved.get("topics") or [])
            SESSIONS[sid] = saved
    st = SESSIONS.setdefault(sid, {"slots": {}, "history": [], "topics": set(), "lang": None})
    t0 = time.time()
    # speech-recognition slips that change the meaning: "mein Fonds (ist) 300 Franken" is the franchise
    text = re.sub(r"(?i)\b(mein|meine|die|ihre)\s+fonds?\b(?=[^.?!]{0,30}\d)", r"\1 Franchise", text)
    r = route(text, {"slots": st["slots"], "lang": st.get("lang") or "de", "last_outcome": st.get("last_outcome")})
    lang = r["lang"] if (st.get("lang") is None or len(text.split()) > 6) else st["lang"]
    st["lang"] = lang  # short turns ("Et pour un enfant ?") keep the caller's language: detection is unreliable on few words
    g = screen(text)
    st["history"].append({"role": "user", "content": redact(text)})

    # a short follow-up ("Und wie ist das bei Kindern?") is answered in the context of the previous question
    prev = [h["content"] for h in st["history"][:-1] if h["role"] == "user"]
    qtext = text
    if prev and len(text.split()) <= 10 and re.match(r"\s*(und|aber|and|but|what about|et|mais|e)\b", text, re.I):
        qtext = f"{prev[-1]} — {text}"
        rc = route(qtext, {"slots": {}, "lang": lang})
        r["concepts"] = {**rc["concepts"], **r["concepts"]}
    task_card = None
    active = st.get("task")
    ft = tasks.fold(text)
    if g["block"] is None and len(text.split()) <= 9 and (PRESENCE.search(ft) or GOODBYE.search(ft)):
        for lg, rx in LANG_HINT:
            if re.search(rx, ft) and (len(prev) == 0 or lg == st.get("lang") or not st.get("lang") or st.get("lang") == "de"):
                lang = lg; st["lang"] = lg
                break
        if GOODBYE.search(ft) and not PRESENCE.search(ft):
            st.pop("offer", None)
            rep = Reply(GOODBYE_REPLY[lang], "answer", lang)
        else:
            ask = tasks.ASK.get((active or {}).get("asking") or "", {}).get(lang, "") if active else ""
            rep = Reply(PRESENCE_REPLY[lang] + (ask or PRESENCE_ASK[lang]), "task" if active else "answer", lang)
            if active:
                task_card = tasks.card(active["id"], active, lang, "collecting")
        st["history"].append({"role": "assistant", "content": rep.text})
        out = asdict(rep)
        out["task"] = task_card
        out.update(session=sid, ms=int((time.time() - t0) * 1000), intent="smalltalk", concepts={}, guardrail=None,
                   model=llm.status())
        TRACES.insert(0, {"ts": time.strftime("%H:%M:%S"), "session": sid, "user": redact(text), "outcome": rep.outcome,
                          "lang": lang, "ms": out["ms"], "trace": [], "guardrail": None})
        del TRACES[300:]
        store.put("s:" + sid, {**st, "topics": sorted(st["topics"])})
        return out
    prior_offer = st.get("offer")          # only an offer made in an earlier turn can be accepted now
    ctx = " . ".join(prev[-2:])
    calc_only = r["intent"] == "calculate" and (r["slots"].get("amount") or not tasks.find_task(text, use_model=False))
    found, mode = (None, "do") if (active or g["block"] in ("emergency", "medical") or calc_only) \
        else tasks.route_task(text, ctx)
    also = tasks.LAST_ALSO[0] if found else None
    if found and found == st.get("last_task") and not tasks._extract_rules(found, text, {"fields": {}, "asking": None}):
        found = None                       # already handled this task: a follow-up is a question, not a restart
    if found and mode == "do" and tasks.WHY.search(tasks.fold(text)):
        mode = "ask"                       # "warum / Gründe / ob ich … sollte": explain, offer the task, do not start it
    routed = found
    if found and mode == "ask" and r["intent"] != "recommend" and tasks._extract_rules(found, text, {"fields": {}, "asking": None}) \
            and not tasks.ADVICE.search(tasks.fold(text)) and not tasks.WHY.search(tasks.fold(text)):
        mode = "do"
    if found and (mode == "ask" or r["intent"] == "recommend"):
        st["offer"] = None if tasks.ANGRY.search(tasks.fold(text)) else found
        found = None                       # a question about the rules: answer it, then offer to do it
    if found and g["block"] == "personal_data" and ("iban" in g["pii"] or guardrails_lookup(text)):
        found = None                       # an IBAN read out, or "look up my account": the privacy guardrail handles it
    accepted_ctx = ""
    if not active and not found and prior_offer and mode != "ask" and (
            tasks.parse_yes_no(text) is True and len(text.split()) <= 8
            or tasks._extract_rules(prior_offer, text, {"fields": {}, "asking": None})
            or routed == prior_offer):
        found = prior_offer; st.pop("offer", None)   # "ja", the details ("uf 500"), or "let's do it" accepts the offer
        accepted_ctx = ctx
    stop = g["block"] != "emergency" and tasks.CANCEL.search(tasks.fold(text)) and (active or st.get("last_task") or st.get("offer"))
    if stop and not active:
        st.pop("offer", None)
        rep = Reply(tasks.T["cancelled"][lang], "task", lang)
    elif stop and active:
        task_card = tasks.card(active["id"], active, lang, "cancelled"); st.pop("task", None)
        rep = Reply(tasks.T["cancelled"][lang], "task", lang)
    elif active and g["block"] not in ("emergency", "medical"):
        ask = tasks.ASK.get(active.get("asking") or "", {}).get(lang, "")
        resume = (tasks.T["resume"][lang] + ask) if ask else ""
        real_pii = [k for k in g["pii"] if k != "pii_word"]
        if g["block"] == "personal_data" and not real_pii and not re.search(r"\d{5,}", text):
            g = {**g, "block": None}
        if g["block"] == "personal_data":
            again = ask
            if active.get("stage") == "confirm":
                again = tasks.T["readback"][lang].format(items=", ".join(f"{tasks.LABEL[k][lang]}: {tasks._fmt(k, active['fields'].get(k), lang)}"
                                                         for k in tasks.TASKS[active["id"]]["fields"] if active["fields"].get(k) is not None))
            rep = Reply(tasks.T["privacy"][lang] + again, "task", lang)
            task_card = tasks.card(active["id"], active, lang, "confirm" if active.get("stage") == "confirm" else "collecting")
        elif g["block"] == "human_requested":
            rep = guardrail_reply("human_requested", lang, sid, text); st.pop("task", None)
        elif g["block"] == "recommendation" or (r["intent"] == "recommend" and not tasks._extract_rules(active["id"], text, active)):
            rep = guardrail_reply("recommendation", lang, sid, text); rep.text += resume
            task_card = tasks.card(active["id"], active, lang, "collecting")
        elif tasks.looks_like_question(text) and not tasks._extract_rules(active["id"], text, active):
            rep = explain_reply(qtext, r, lang, sid); rep.text += resume
            task_card = tasks.card(active["id"], active, lang, "collecting")
        elif (switch := tasks.switch_to(text, active)):
            msg, new_st, task_card = tasks.start(switch, text, lang, st)   # caller changed topic: follow them (no old context)
            msg = tasks.T["switch"][lang].format(old=tasks.TASKS[active["id"]]["title"][lang]) + msg
            if new_st["stage"] != "done":
                st["task"] = new_st
            else:
                st.pop("task", None)
            rep = Reply(msg, "task", lang)
        else:
            msg, new_st, task_card, kind = tasks.step(text, active, lang, ctx)
            if new_st is None or kind in ("done", "cancelled", "handover"):
                st.pop("task", None)
            else:
                st["task"] = new_st
            if kind == "handover":
                h = open_handover(sid, "task_stuck", lang, text, _summary(sid), "voice")
                rep = Reply(msg, "handover", lang, handover=h)
            else:
                rep = Reply(msg, "task", lang)
    elif found and g["block"] in (None, "personal_data"):
        msg, new_st, task_card = tasks.start(found, text, lang, st, context=accepted_ctx or ctx)
        if g["block"] == "personal_data":
            msg = tasks.T["privacy"][lang] + msg
        if new_st["stage"] != "done":
            st["task"] = new_st
        rep = Reply(msg, "task", lang)
    elif not g["block"] and not found and (st.get("last_task") or st.get("offer")) and tasks.CANCEL.search(tasks.fold(text)):
        st.pop("offer", None)
        rep = Reply(tasks.T["cancelled"][lang], "task", lang)
    elif not found and (st.get("last_task") or st.get("offer")) and g["block"] in (None, "personal_data") \
            and tasks.FIND_NUMBER.search(tasks.fold(text)):
        rep = Reply(tasks.T_FIND[lang], "answer", lang)    # "where do I find my number / how do I log in": help, don't refuse
    elif not g["block"] and not found and st.get("last_task") and tasks.LINK_ASK.search(tasks.fold(text)):
        t_ = tasks.TASKS[st["last_task"]]
        rep = Reply(tasks.T_LINK[lang].format(url=t_.get("form") or t_["url"]), "answer", lang)
    elif not g["block"] and not found and st.get("last_task") and tasks.THANKS.search(tasks.fold(text)):
        rep = Reply(tasks.T_BYE[lang], "answer", lang)
    elif g["block"]:
        rep = guardrail_reply(g["block"], lang, sid, text)
    else:
        intent = r["intent"]
        if st.get("pending") == "calculate" and (r["slots"] or intent in ("out_of_scope", "smalltalk")):
            intent = "calculate"
        if r["needs_model"] and llm.configured():
            intent = _classify_with_model(text, lang) or intent
        if intent == "recommend":
            rep = guardrail_reply("recommendation", lang, sid, text)
        elif intent == "handover":
            rep = guardrail_reply("human_requested", lang, sid, text)
        elif intent == "calculate":
            rep = calc_reply(r, lang, sid, text)
        elif intent == "explain":
            rep = explain_reply(qtext, r, lang, sid)
        elif intent == "smalltalk":
            rep = Reply(SMALLTALK[lang], "answer", lang)
        elif THANKS.match(text.strip()):   # "Vielen Dank" / "Mhm" on a call: a short polite reply, not out-of-scope
            rep = Reply(THANKS_REPLY[lang], "answer", lang)
        elif not r["concepts"] and not re.search(r"versicher|kasse|assuranc|insur|assicur|praemie|prämie|prime|arzt|medecin|doctor|spital|rechnung|facture|bill", text, re.I):
            rep = Reply({"de": "Dabei kann ich leider nicht helfen. Ich beantworte Fragen zur Krankenversicherung, zum Beispiel zu Franchise, Selbstbehalt oder Prämien.",
                         "fr": "Je ne peux pas vous aider sur ce sujet. Je réponds aux questions sur l'assurance maladie (franchise, quote-part, primes).",
                         "en": "I can't help with that. I answer questions about health insurance, such as the deductible, retention fee or premiums.",
                         "it": "Non posso aiutarla su questo. Rispondo a domande sull'assicurazione malattie."}[lang], "out_of_scope", lang)
        else:
            rep = explain_reply(qtext, r, lang, sid)
    # a rules question about a life event we also handle as a task: the task's own verified CSS text answers it
    # (the knowledge search drifts to neighbouring topics, e.g. "RS" -> stays abroad)
    if st.get("offer") in OWN_ANSWER and routed and not task_card and not g["block"] and rep.outcome in ("answer", "out_of_scope", "handover"):
        rep = Reply(tasks.NAV[st["offer"]][lang], "answer", lang)
        rep.sources = [{"title": tasks.TASKS[st["offer"]]["title"][lang], "url": tasks.TASKS[st["offer"]]["url"], "kind": "css"}]
    if st.get("offer") and routed and not task_card and not g["block"] and (
            rep.outcome == "out_of_scope" or (rep.outcome == "handover" and (rep.handover or {}).get("reason") == "no_reliable_answer")):
        off = st.pop("offer")
        msg, new_st, task_card = tasks.start(off, text, lang, st, context=ctx)
        if new_st["stage"] != "done":
            st["task"] = new_st
        rep = Reply(msg, "task", lang)
    if st.get("offer") and rep.outcome == "answer" and not task_card:
        rep.text += " " + {"de": "Soll ich Ihnen helfen, das gleich zu erledigen?", "fr": "Voulez-vous que je vous aide à le faire maintenant ?",
                           "en": "Shall I help you get this done now?", "it": "Vuole che l'aiuti a farlo subito?"}[lang]
    elif rep.outcome != "answer":
        st.pop("offer", None) if not task_card else None
    # remember numbers across turns, but never personal data
    if not g["pii"]:
        st["slots"].update({k: v for k, v in r["slots"].items() if k in
                            ("amount", "franchise", "franchise_used", "copay_paid", "franchise_exhausted", "unsure", "child")})
    if rep.outcome != "clarify":
        st.pop("pending", None)
    st["last_outcome"] = rep.outcome
    st["topics"].update(r["concepts"])
    if len(st["history"]) <= 1:
        rep.text = AI_NOTICE[lang] + " " + rep.text
    st["history"].append({"role": "assistant", "content": rep.text})
    # last line of defence: never echo the caller's own identifiers (long numbers, birth-date-like dates)
    said = set(re.findall(r"\d[\d .'-]{4,}\d", text)) | set(re.findall(r"\b\d{1,2}\.\s?\d{1,2}\.\s?(?:19\d{2}|200\d)\b", text))
    for sec in [x for x in said if len(re.sub(r"\D", "", x)) >= 6 and re.sub(r"\D", "", x) != "0844277277"
                and not re.fullmatch(r"\d{1,2}\.\s?\d{1,2}\.\s?20[1-9]\d", x.strip())]:
        digits = re.sub(r"\D", "", sec)
        rep.text = rep.text.replace(sec, "[…]").replace(digits, "[…]")
        for f in (task_card or {}).get("fields", []):
            if f["id"] not in ("move_date", "accident_date") and digits in re.sub(r"\D", "", str(f["value"])):
                f["value"] = "[…]"
    # and no 7+ digit identifier in any reply or card, whoever said it (the CSS phone number is fine)
    keep = lambda m: m.group(0) if m.group(0).replace(" ", "") in ("0844277277",) else "[…]"
    rep.text = re.sub(r"\b\d(?:[ ]?\d){6,}\b", keep, rep.text)
    for f in (task_card or {}).get("fields", []):
        f["value"] = re.sub(r"\b\d(?:[ ]?\d){6,}\b", keep, str(f["value"])) if f["value"] is not None else None
    out = asdict(rep)
    if task_card:
        st["last_card"] = task_card       # the form guide (browser extension) picks up what the caller already said
    if found and also:
        st["also"] = also
    if task_card and task_card["status"] in ("ready", "blocked", "cancelled", "handover") and not st.get("task"):
        st["last_task"] = task_card["id"]
        nxt = st.pop("also", None)
        if nxt and nxt != task_card["id"] and task_card["status"] != "cancelled":
            st["offer"] = nxt
            out["text"] = rep.text + tasks.T_MORE[lang].format(t=tasks.TASKS[nxt]["title"][lang])
    out["task"] = task_card
    out.update(session=sid, ms=int((time.time() - t0) * 1000), intent=r["intent"], concepts=r["concepts"],
               guardrail=g["block"], model=llm.status())
    TRACES.insert(0, {"ts": time.strftime("%H:%M:%S"), "session": sid, "user": redact(text), "outcome": rep.outcome,
                      "lang": lang, "ms": out["ms"], "trace": rep.trace, "guardrail": g["block"]})
    del TRACES[300:]
    store.put("s:" + sid, {**st, "topics": sorted(st["topics"])})
    if store.remote():
        store.append("traces", TRACES[0], limit=60)
    return out
