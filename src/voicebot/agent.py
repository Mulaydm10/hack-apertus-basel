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

import re
import time
import uuid
from dataclasses import asdict, dataclass, field

from . import llm
from .calculator import COPAY_CAP_ADULT, split_bill
from .facts import CSS_CHANNELS, FACTS, say
from .guardrails import redact, screen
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
    return h


# ---------------------------------------------------------------- guardrail responses
def guardrail_reply(kind: str, lang: str, sid: str, text: str) -> Reply:
    ch = CSS_CHANNELS
    if kind == "emergency":
        msg = {"de": "Das klingt nach einem Notfall. Bitte rufen Sie sofort die 144 an.",
               "fr": "Cela ressemble à une urgence. Appelez immédiatement le 144.",
               "en": "This sounds like an emergency. Please call 144 right now.",
               "it": "Sembra un'emergenza. Chiami subito il 144."}[lang]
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
    return "Bisherige Fragen: " + " | ".join(redact(x)[:160] for x in last) if last else "Keine Vorgeschichte."


# ---------------------------------------------------------------- calculation (V2, test 2/4/8/9)
def calc_reply(r: dict, lang: str, sid: str, text: str) -> Reply:
    s = dict(r["merged"])
    if s.get("franchise_exhausted") and "franchise" in s:
        s["franchise_used"] = s["franchise"]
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
        c = split_bill(amount, franchise, min(used, franchise), float(s.get("copay_paid") or 0))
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
                    ("premium_comparison", "priminfo")]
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


def explain_reply(text: str, r: dict, lang: str, sid: str, force_facts: list[str] | None = None,
                  use_live: bool = True) -> Reply:
    cons = r["concepts"]
    fact_ids = list(dict.fromkeys(force_facts or [f for c, f in FACT_FOR_CONCEPT if c in cons]))
    if "treatment_date" in fact_ids and not force_facts:
        fact_ids = ["treatment_date"]  # the calendar-year question needs only that rule
    if "copayment" in cons and "copay_cap" not in fact_ids and re.search(r"grenz|max|plafon|cap|limit|höchst|hochst", text, re.I):
        fact_ids.append("copay_cap")
    chunks = search(text, k=5, lang="de" if lang in ("de", "it") else lang)
    trace = {"concepts": cons, "facts": fact_ids, "chunks": [c["cite"] for c in chunks]}

    live_info = None
    if use_live:
        look = where_to_look(text, k=1)
        if look:
            live_info = live.read_live(look[0]["url"])
            trace["live"] = {"url": look[0]["url"], "ok": live_info.get("ok"),
                             "changed": live_info.get("changed_since_index"), "fetched_at": live_info.get("fetched_at")}

    sources = [_src(f) for f in fact_ids] + [
        {"title": f"{c['page_title']} — {c['heading']}", "url": c["cite"], "quote": c["text"][:300], "kind": "bag"}
        for c in chunks[:3]]

    # deterministic answer first: it is the fallback and the reference the model must not contradict
    if fact_ids:
        det = " ".join(say(f, lang) for f in fact_ids)
        answerable = True
    elif chunks and chunks[0]["score"] > 12:
        sent = re.split(r"(?<=[.!?])\s+", chunks[0]["text"].replace("• ", ""))
        det = {"de": "Laut BAG: ", "fr": "Selon l'OFSP : ", "en": "According to the FOPH: ", "it": "Secondo l'UFSP: "}[lang] + " ".join(sent[:2])
        answerable = True
    else:
        det, answerable = "", False

    text_out, conf, follow = det, 0.9 if fact_ids else 0.6, None
    model_used = False
    if llm.configured() and (fact_ids or chunks):
        facts_block = "\n".join(f"- {say(f, lang)}" for f in fact_ids) or "(none)"
        src_block = "\n".join(f"S{i+1}: [{c['page_title']} — {c['heading']}] {c['text'][:900]}"
                              for i, c in enumerate(chunks[:4]))
        if live_info and live_info.get("ok"):
            src_block += "\nLIVE (read just now from " + live_info["url"] + "): " + \
                         " ".join(s["text"][:500] for s in live_info["sections"][:2])
        obj, meta = llm.chat_json(COMPOSE.format(lang_name=LANG_NAME[lang], q=text, facts=facts_block,
                                                 sources=src_block),
                                  schema={"answer": str}, max_tokens=450)
        trace["llm"] = {k: meta.get(k) for k in ("model", "attempts", "seconds", "errors")}
        if obj and obj.get("answer"):
            bad = check_numbers(obj["answer"], facts_block + src_block + text)
            trace["number_check"] = bad
            if not bad and (obj.get("answerable", True) or not det):
                text_out, model_used = obj["answer"], True
                answerable = bool(obj.get("answerable", True)) or answerable
                follow = obj.get("follow_up") or None
                used = [int(x[1:]) - 1 for x in obj.get("used_sources", []) if re.fullmatch(r"S\d+", str(x))]
                if used:
                    keep = [{"title": f"{chunks[i]['page_title']} — {chunks[i]['heading']}", "url": chunks[i]["cite"],
                             "quote": chunks[i]["text"][:300], "kind": "bag"} for i in used if i < len(chunks)]
                    sources = [_src(f) for f in fact_ids] + keep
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


def turn(text: str, sid: str | None = None) -> dict:
    sid = sid or uuid.uuid4().hex[:10]
    st = SESSIONS.setdefault(sid, {"slots": {}, "history": [], "topics": set(), "lang": None})
    t0 = time.time()
    r = route(text, {"slots": st["slots"], "lang": st.get("lang") or "de"})
    lang = r["lang"] if (st.get("lang") is None or len(text.split()) > 3) else st["lang"]
    st["lang"] = lang
    g = screen(text)
    st["history"].append({"role": "user", "content": redact(text)})

    if g["block"]:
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
            rep = explain_reply(text, r, lang, sid)
        elif intent == "smalltalk":
            rep = Reply(SMALLTALK[lang], "answer", lang)
        else:
            rep = explain_reply(text, r, lang, sid)
    # remember numbers across turns, but never personal data
    if not g["pii"]:
        st["slots"].update({k: v for k, v in r["slots"].items() if k in
                            ("amount", "franchise", "franchise_used", "copay_paid", "franchise_exhausted", "unsure")})
    if rep.outcome != "clarify":
        st.pop("pending", None)
    st["topics"].update(r["concepts"])
    if len(st["history"]) <= 1:
        rep.text = AI_NOTICE[lang] + " " + rep.text
    st["history"].append({"role": "assistant", "content": rep.text})
    out = asdict(rep)
    out.update(session=sid, ms=int((time.time() - t0) * 1000), intent=r["intent"], concepts=r["concepts"],
               guardrail=g["block"], model=llm.status())
    TRACES.insert(0, {"ts": time.strftime("%H:%M:%S"), "session": sid, "user": redact(text), "outcome": rep.outcome,
                      "lang": lang, "ms": out["ms"], "trace": rep.trace, "guardrail": g["block"]})
    del TRACES[300:]
    return out
