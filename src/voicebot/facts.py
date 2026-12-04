"""Verified facts: the rules the bot may state without the model, each pinned to a BAG quote.

A fact is only usable if its quote is found, word for word, in the crawled index (`verify()`), the
same discipline Arch AI used: a claim whose source cannot be matched back is not trusted.
The calculator's constants come from here, so code and citation can never drift apart.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BAG = "https://www.bag.admin.ch"


@dataclass(frozen=True)
class Fact:
    id: str
    text: dict          # language -> plain-language statement
    url: str
    anchor: str
    quote: str          # verbatim substring of the crawled source

    @property
    def cite(self) -> str:
        return self.url + (f"#{self.anchor}" if self.anchor else "")


FACTS = {f.id: f for f in [
    Fact("dental_coverage",
         {"de": "Zahnarztbehandlungen zahlt die Grundversicherung grundsätzlich nicht. Ausnahmen gibt es nur, wenn die Behandlung durch eine schwere, nicht vermeidbare Erkrankung des Kausystems oder durch eine schwere Allgemeinerkrankung oder ihre Folgen nötig wird. Zahnschäden nach einem Unfall zahlt die Unfallversicherung oder, wenn Sie keine haben, die Grundversicherung. Für normale Zahnbehandlungen braucht es eine Zusatzversicherung.",
          "fr": "L'assurance de base ne prend en principe pas en charge les soins dentaires. Exceptions : lorsque le traitement est rendu nécessaire par une maladie grave et non évitable du système de mastication, ou par une maladie générale grave ou ses séquelles. Les dommages dentaires dus à un accident sont couverts par l'assurance-accidents ou, à défaut, par l'assurance de base. Pour les soins dentaires courants, il faut une assurance complémentaire.",
          "en": "Basic insurance generally does not pay for dental treatment. Exceptions apply only when treatment is needed because of a serious, unavoidable disease of the masticatory system or a serious general illness or its after-effects. Dental damage from an accident is paid by accident insurance or, if you have none, by basic insurance. Routine dental care needs supplementary insurance.",
          "it": "L'assicurazione di base in linea di principio non paga le cure dentarie. Eccezioni solo se il trattamento è necessario a causa di una malattia grave e non evitabile dell'apparato masticatorio o di una malattia generale grave o delle sue conseguenze. I danni ai denti dovuti a un infortunio sono pagati dall'assicurazione infortuni o, in mancanza, dall'assicurazione di base. Per le cure dentarie normali serve un'assicurazione complementare."},
         f"{BAG}/de/krankenversicherung-leistungen-und-tarife", "",
         "Vergütet werden lediglich zahnärztliche Behandlungen, die durch eine schwere, nicht vermeidbare Erkrankung des Kausystems oder durch eine schwere Allgemeinerkrankung oder ihre Folgen bedingt sind"),
    Fact("cost_sharing_order",
         {"de": "Zuerst zahlen Sie die Franchise: Das ist ein fester Betrag pro Kalenderjahr. Erst bei Kosten über der Franchise kommt der Selbstbehalt dazu: 10 Prozent der übersteigenden Kosten.",
          "fr": "Vous payez d'abord la franchise, un montant fixe par année civile. Ce n'est que sur les coûts qui dépassent la franchise que s'ajoute la quote-part de 10 pour cent.",
          "en": "First you pay the deductible, a fixed amount per calendar year. Only on costs above the deductible do you add the retention fee: 10 percent of the costs exceeding it.",
          "it": "Prima paga la franchigia, un importo fisso per anno civile. Solo sui costi che superano la franchigia si aggiunge l'aliquota del 10 per cento."},
         f"{BAG}/de/krankenversicherung-praemien-und-kostenbeteiligung", "FAQ-Kostenbeteiligung",
         "Diese Beteiligung besteht aus einem jährlichen fixen Betrag (Franchise) und 10 Prozent der diese Franchise übersteigenden Kosten (Selbstbehalt)."),
    Fact("copay_cap",
         {"de": "Der Selbstbehalt ist auf höchstens 700 Franken pro Jahr begrenzt (Kinder und Jugendliche unter 18: 350 Franken).",
          "fr": "La quote-part est plafonnée à 700 francs par an (enfants et jeunes de moins de 18 ans : 350 francs).",
          "en": "The retention fee is capped at CHF 700 per year (children and adolescents under 18: CHF 350).",
          "it": "L'aliquota è limitata a 700 franchi all'anno (bambini e giovani sotto i 18 anni: 350 franchi)."},
         f"{BAG}/en/health-insurance-premiums-and-co-payment", "Co-payment",
         "Retention fee: 10% of the costs exceeding the deductible, up to a maximum of CHF 700 per year (CHF 350 for children and adolescents under 18)."),
    Fact("children_cost_sharing",
         {"de": "Kinder und Jugendliche unter 18 sind von der ordentlichen Franchise befreit, und ihr Selbstbehalt ist auf höchstens 350 Franken pro Jahr begrenzt.",
          "fr": "Les enfants et les jeunes de moins de 18 ans sont exemptés de la franchise ordinaire, et leur quote-part est plafonnée à 350 francs par an.",
          "en": "Children and adolescents under 18 are exempt from the standard deductible, and their retention fee is capped at CHF 350 per year.",
          "it": "I bambini e i giovani sotto i 18 anni sono esenti dalla franchigia ordinaria; la loro aliquota è limitata a 350 franchi all'anno."},
         f"{BAG}/en/health-insurance-premiums-and-co-payment", "Co-payment",
         "Children and adolescents under 18 are exempt."),
    Fact("medicines_retention",
         {"de": "Für ein Medikament gilt 40 Prozent Selbstbehalt, wenn es ein austauschbares, deutlich günstigeres Medikament gibt, zum Beispiel ein Generikum. Verschreibt die Ärztin oder der Arzt das Originalpräparat ausdrücklich aus medizinischen Gründen, bleibt es bei 10 Prozent.",
          "fr": "Un médicament est soumis à une quote-part de 40 % s'il existe un médicament équivalent nettement moins cher, par exemple un générique. Si le médecin prescrit expressément l'original pour des raisons médicales, la quote-part reste de 10 %.",
          "en": "A medicine carries a 40 per cent retention fee when an interchangeable, clearly cheaper medicine exists, such as a generic. If the doctor expressly prescribes the original product on medical grounds, the retention fee stays at 10 per cent.",
          "it": "Per un medicamento si applica un'aliquota del 40 % se esiste un medicamento equivalente molto più economico, per esempio un generico. Se il medico prescrive espressamente l'originale per motivi medici, l'aliquota resta del 10 %."},
         f"{BAG}/en/health-insurance-premiums-and-co-payment", "",
         "If the doctor expressly prescribes an original product on medical grounds, despite the fact that a cheaper generic product exists, the retention fee is 10 per cent."),
    Fact("maternity_exempt",
         {"de": "Ab der 13. Schwangerschaftswoche bis 8 Wochen nach der Geburt zahlen Frauen für allgemeine ärztliche Leistungen keine Kostenbeteiligung, also weder Franchise noch Selbstbehalt, auch für Krankheiten, die nichts mit der Schwangerschaft zu tun haben.",
          "fr": "De la 13e semaine de grossesse jusqu'à 8 semaines après l'accouchement, les femmes ne paient aucune participation aux coûts (ni franchise ni quote-part) pour les prestations médicales générales, même pour une maladie sans lien avec la grossesse.",
          "en": "From the 13th week of pregnancy until 8 weeks after childbirth, women pay no co-payment (neither deductible nor retention fee) for general medical services, including treatment for illness not related to the pregnancy.",
          "it": "Dalla 13a settimana di gravidanza fino a 8 settimane dopo il parto, le donne non pagano alcuna partecipazione ai costi per le prestazioni mediche generali, anche per malattie non legate alla gravidanza."},
         f"{BAG}/en/health-insurance-co-payment-for-persons-resident-in-switzerland", "Services-not-subject-to-co-payment-",
         "From the 13th week of pregnancy until 8 weeks after childbirth, women are exempt from co-payment for general medical services."),
    Fact("abroad_emergency",
         {"de": "Die Grundversicherung zahlt nur notwendige Behandlungen bei vorübergehenden Auslandaufenthalten. In der EU/EFTA gilt die Europäische Krankenversicherungskarte. Ausserhalb der EU/EFTA werden Notfallbehandlungen, wenn Sie aus medizinischen Gründen nicht in die Schweiz zurückkehren können, höchstens bis zum doppelten Betrag vergütet, den die Versicherung in der Schweiz bezahlt hätte.",
          "fr": "L'assurance de base ne paie que les traitements nécessaires lors de séjours temporaires à l'étranger. Dans l'UE/AELE, la carte européenne d'assurance maladie s'applique. Hors UE/AELE, les traitements d'urgence, si vous ne pouvez pas rentrer en Suisse pour raisons médicales, sont remboursés au maximum jusqu'au double du montant que l'assureur aurait payé en Suisse.",
          "en": "Basic insurance only pays necessary treatment during temporary stays abroad. In EU/EFTA countries the European Health Insurance Card applies. Outside the EU/EFTA, emergency treatment when you cannot return to Switzerland for medical reasons is reimbursed up to a maximum of twice the amount the insurer would have paid in Switzerland.",
          "it": "L'assicurazione di base paga solo le cure necessarie durante soggiorni temporanei all'estero. Nell'UE/AELS vale la tessera europea di assicurazione malattia. Fuori dall'UE/AELS le cure d'urgenza, se non può rientrare in Svizzera per motivi medici, sono rimborsate al massimo fino al doppio dell'importo che l'assicuratore avrebbe pagato in Svizzera."},
         f"{BAG}/en/health-insurance-benefits-and-tariffs", "",
         "In countries outside the EU/EFTA area, costs of emergency treatments in cases where the insured person cannot return to Switzerland for medical reasons will be reimbursed up to a maximum of twice the amount that the insurer would have covered if the treatment had been provided in Switzerland."),
    Fact("accident_suspension",
         {"de": "Wer mindestens 8 Stunden pro Woche bei einem Arbeitgeber in der Schweiz arbeitet, ist nach dem Unfallversicherungsgesetz (UVG) über den Arbeitgeber voll gegen Unfall versichert. Deshalb können Sie bei Ihrer Krankenkasse die Unfalldeckung sistieren lassen.",
          "fr": "Les personnes qui travaillent au moins 8 heures par semaine pour un employeur en Suisse sont entièrement assurées contre les accidents selon la LAA. Elles peuvent donc demander à leur assureur maladie de suspendre la couverture accidents.",
          "en": "People who work at least 8 hours a week for an employer in Switzerland are fully insured against accidents under the UVG. They can therefore ask their health insurer to suspend accident cover.",
          "it": "Chi lavora almeno 8 ore alla settimana per un datore di lavoro in Svizzera è assicurato contro gli infortuni secondo la LAINF e può quindi chiedere alla cassa malati di sospendere la copertura infortuni."},
         f"{BAG}/en/health-insurance-insured-persons-eligible-to-suspend-accident-cover", "",
         "Persons working at least 8 hours per week for an employer in Switzerland are fully insured against the risk of accidents under the UVG. They can therefore apply to their health insurer for suspension of accident cover."),
    Fact("standard_deductible",
         {"de": "Die ordentliche Franchise beträgt 300 Franken pro Kalenderjahr. Erwachsene können eine Franchise zwischen 300 und 2500 Franken wählen; Kinder sind von der Franchise befreit.",
          "fr": "La franchise ordinaire est de 300 francs par année civile. Les adultes peuvent choisir une franchise entre 300 et 2500 francs ; les enfants en sont exemptés.",
          "en": "The standard deductible is CHF 300 per calendar year. Adults can choose a deductible between CHF 300 and CHF 2,500; children are exempt.",
          "it": "La franchigia ordinaria è di 300 franchi per anno civile. Gli adulti possono scegliere tra 300 e 2500 franchi; i bambini ne sono esenti."},
         f"{BAG}/de/krankenversicherung-praemien-und-kostenbeteiligung", "",
         "Die ordentliche Franchise beträgt 300 Franken je Kalenderjahr und der jährliche Höchstbetrag des Selbstbehaltes 700 Franken für Erwachsene."),
    Fact("treatment_date",
         {"de": "Massgebend ist das Behandlungsdatum, nicht das Datum der Rechnung: Eine Behandlung im Dezember zählt zur Franchise des alten Jahres, auch wenn die Rechnung erst im Januar kommt. Eine Behandlung im Januar zählt zum neuen Jahr.",
          "fr": "C'est la date du traitement qui compte, pas celle de la facture : un traitement en décembre compte pour la franchise de l'année écoulée, même si la facture arrive en janvier. Un traitement en janvier compte pour la nouvelle année.",
          "en": "What counts is the date of treatment, not the date of the bill: a treatment in December counts towards that year's deductible even if the bill arrives in January. A treatment in January counts towards the new year.",
          "it": "Conta la data del trattamento, non quella della fattura: un trattamento a dicembre conta per la franchigia dell'anno passato anche se la fattura arriva a gennaio."},
         f"{BAG}/de/krankenversicherung-praemien-und-kostenbeteiligung", "FAQ-Kostenbeteiligung",
         "Für die Erhebung der Franchise und des Selbstbehaltes ist das Behandlungsdatum massgebend."),
    Fact("hospital_contribution",
         {"de": "Bei einem Spitalaufenthalt kommt ein Beitrag von 15 Franken pro Tag dazu. Kinder, junge Erwachsene bis 25 in Ausbildung und Frauen bei Mutterschaftsleistungen sind davon befreit.",
          "fr": "En cas de séjour hospitalier s'ajoute une contribution de 15 francs par jour (exemptés : enfants, jeunes adultes jusqu'à 25 ans en formation, maternité).",
          "en": "For a hospital stay there is a contribution of CHF 15 per day (exempt: children, young adults up to 25 in education, maternity).",
          "it": "Per un ricovero si aggiunge un contributo di 15 franchi al giorno."},
         f"{BAG}/de/krankenversicherung-praemien-und-kostenbeteiligung", "Kostenbeteiligung",
         "Beitrag an die Kosten von Spitalaufenthalten von 15 Franken pro Tag."),
    Fact("deductible_tradeoff",
         {"de": "Eine höhere Franchise bedeutet tiefere Monatsprämien, aber Sie zahlen bei einer Behandlung zuerst mehr selbst. Eine tiefere Franchise bedeutet höhere Prämien und weniger eigene Kosten im Krankheitsfall.",
          "fr": "Une franchise plus élevée signifie des primes mensuelles plus basses, mais vous payez d'abord davantage vous-même en cas de traitement. Une franchise basse signifie des primes plus élevées.",
          "en": "A higher deductible means lower monthly premiums, but you pay more out of pocket first when you need care. A lower deductible means higher premiums and less to pay yourself when you are ill.",
          "it": "Una franchigia più alta significa premi mensili più bassi, ma in caso di cure paga prima di più di tasca propria."},
         f"{BAG}/en/premiums-and-costs-answers-to-frequently-asked-questions", "",
         "If you choose a higher deductible, you will have lower monthly insurance premiums, but you will initially have to pay more out of your own pocket each year for any medical care you receive."),
    Fact("deductible_change",
         {"de": "Die Franchise können Sie jeweils auf Anfang des nächsten Kalenderjahres ändern. Für einen Wechsel der Krankenkasse muss die Kündigung bis spätestens 30. November eintreffen.",
          "fr": "La franchise peut être modifiée pour le début de l'année civile suivante. Pour changer de caisse, la résiliation doit parvenir au plus tard le 30 novembre.",
          "en": "You can change your deductible for the start of the next calendar year. To switch insurer, your notice must reach the insurer by 30 November.",
          "it": "La franchigia può essere cambiata per l'inizio dell'anno civile successivo; per cambiare cassa la disdetta deve arrivare entro il 30 novembre."},
         f"{BAG}/de/praemien-und-kosten-antworten-auf-haeufige-fragen", "Fragen-zu-Krankenkassenwechsel-und-Versicherungsmodellen",
         "Die Kündigung muss bis spätestens am 30. November bei der Krankenkasse eintreffen."),
    Fact("priminfo",
         {"de": "Prämien und Franchisen vergleichen können Sie neutral auf priminfo.ch, dem Prämienrechner des Bundes (BAG).",
          "fr": "Vous pouvez comparer les primes et franchises de manière neutre sur priminfo.ch, le calculateur de primes de la Confédération (OFSP).",
          "en": "You can compare premiums and deductibles neutrally on priminfo.ch, the federal premium calculator (FOPH).",
          "it": "Può confrontare premi e franchigie in modo neutrale su priminfo.ch, il calcolatore della Confederazione (UFSP)."},
         f"{BAG}/en/health-insurance", "",
         "The site www.priminfo.ch is a neutral premium calculator provided by the FOPH"),
]}

# CSS contact channels, from css.ch (read 4 Dec 2026): used only for referrals, never as advice
CSS_CHANNELS = {
    "service": {"de": "CSS Kundendienst: 0844 277 277 (Mo–Fr, 8–18 Uhr) oder Ihre Agentur",
                "fr": "Service clientèle CSS : 0844 277 277 (lu–ve, 8h–18h) ou votre agence",
                "en": "CSS Customer Service: 0844 277 277 (Mon–Fri, 8am–6pm) or your local agency",
                "it": "Servizio clienti CSS: 0844 277 277 (lu–ve, 8–18) o la sua agenzia"},
    "medical": {"de": "24h medizinische Beratung der CSS: +41 58 277 77 77",
                "fr": "Conseil médical CSS 24h/24 : +41 58 277 77 77",
                "en": "CSS 24-hour medical advice: +41 58 277 77 77",
                "it": "Consulenza medica CSS 24h: +41 58 277 77 77"},
    "mycss": {"de": "Ihre persönliche Abrechnung sehen Sie sicher eingeloggt im Kundenportal myCSS",
              "fr": "Votre décompte personnel est consultable en toute sécurité dans le portail myCSS",
              "en": "You can see your personal statement securely after logging in to the myCSS portal",
              "it": "Il suo conteggio personale è consultabile in modo sicuro nel portale myCSS"},
    "emergency": {"de": "Im Notfall: 144 (Sanität)", "fr": "En cas d'urgence : 144", "en": "Emergency: call 144",
                  "it": "Emergenza: 144"},
    "source": "https://www.css.ch/en/about-css.html",
}


def say(fact_id: str, lang: str) -> str:
    f = FACTS[fact_id]
    return f.text.get(lang) or f.text["de"]


def verify() -> dict[str, bool]:
    """Every fact's quote must appear verbatim in the crawled index; run in tests and at server start."""
    db = ROOT / "kb" / "index.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
    out = {}
    for f in FACTS.values():
        row = con.execute("SELECT 1 FROM chunks WHERE url=? AND instr(text, ?) > 0", (f.url, f.quote)).fetchone()
        out[f.id] = bool(row)
    return out
