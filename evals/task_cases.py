"""Tough multi-turn cases for the task assistant. Today is pinned to 2026-12-04 (DEMO_TODAY).

Each turn: (caller text, expectations). Expectation keys:
  outcome   expected reply outcome (task | answer | handover | refuse | recommendation | clarify | calculate ...)
  task      expected task id on the card (None = no card)
  status    card status: collecting | confirm | ready | blocked | cancelled | handover
  fields    {field: expected stored value} checked on the card's display values (substring, case-insensitive)
  has / not substrings the reply must / must not contain (case-insensitive; any of a list for has)
"""
DEV = [
    # --- franchise change: deadlines, current vs new, corrections
    ("F1 raise, current then new", [
        ("Ich möchte meine Franchise erhöhen", dict(outcome="task", task="franchise_change", status="collecting")),
        ("Ich habe jetzt 300", dict(outcome="task", status="collecting", not_=["Zusammenfassung", "fasse"])),
        ("auf 2500", dict(status="confirm", fields={"new_franchise": "2500", "direction": "Erhöhung"}, has=["31.12.2026"])),
        ("ja", dict(status="ready", has=["Kundennummer"]))]),
    ("F2 lower after November deadline", [
        ("Ich will die Franchise von 2500 auf 300 senken", dict(task="franchise_change", status="blocked", has=["30.11.2026", "2028"]))]),
    ("F3 dialect raise in one go", [
        ("Ich wott mini Franchise vo 300 uf 1500 ufe tue", dict(task="franchise_change", status="confirm", fields={"new_franchise": "1500", "direction": "Erhöhung"}))]),
    ("F4 asks for recommendation mid-task", [
        ("Franchise ändern bitte", dict(task="franchise_change", status="collecting")),
        ("Welche Franchise soll ich nehmen?", dict(not_=["empfehle ich Ihnen die", "nehmen Sie die"], has=["Franchise"])),
        ("Dann 1000", dict(task="franchise_change"))]),
    ("F5 correction at readback", [
        ("Ich möchte die Franchise auf 2000 erhöhen", dict(task="franchise_change", status="confirm", fields={"new_franchise": "2000"})),
        ("Nein, nicht 2000, sondern 2500", dict(status="confirm", fields={"new_franchise": "2500"}))]),
    ("F6 invalid amount", [
        ("Ich möchte eine höhere Franchise", dict(task="franchise_change", status="collecting")),
        ("1200 Franken", dict(status="collecting", not_=["1200"] )),
        ("dann 1500", dict(fields={"new_franchise": "1500"}))]),
    ("F7 French raise", [
        ("Je voudrais augmenter ma franchise à 1000 francs", dict(task="franchise_change", status="confirm", has=["31.12.2026"]))]),
    ("F8 question only, then accept offer", [
        ("Bis wann kann ich meine Franchise erhöhen?", dict(task=None, outcome="answer", has=["erledigen"])),
        ("ja gerne", dict(task="franchise_change", status="collecting"))]),
    # --- address change
    ("A1 move with everything in one sentence", [
        ("Ich ziehe am 1. Februar nach 8400 Winterthur", dict(task="address_change", status="confirm", fields={"move_date": "01.02.2027", "postcode": "8400", "city": "Winterthur"}, has=["Prämie"])),
        ("stimmt", dict(status="ready"))]),
    ("A2 dialect, piecewise", [
        ("Mir zügled", dict(task="address_change", status="collecting")),
        ("per Ende Januar", dict(status="collecting")),
        ("3011 Bern", dict(status="confirm", fields={"postcode": "3011", "city": "Bern"}))]),
    ("A3 caller gives street and customer number", [
        ("Ich bin umgezogen, neue Adresse Bahnhofstrasse 12, 4051 Basel, meine Kundennummer ist 12345678", dict(task="address_change", has=["nummer", "selbst"], not_=["12345678", "Bahnhofstrasse"]))]),
    ("A4 side question mid-task", [
        ("Ich möchte meine Adresse ändern", dict(task="address_change", status="collecting")),
        ("Wird meine Prämie dann teurer?", dict(task="address_change", not_=["wird teurer", "wird günstiger"])),
        ("ab 1.3.2027", dict(fields={"move_date": "01.03.2027"}))]),
    ("A5 cancel midway", [
        ("Adresse wechseln", dict(task="address_change")),
        ("ach vergiss es", dict(status="cancelled", has=["abgebrochen"]))]),
    # --- accident
    ("U1 employed -> employer", [
        ("Ich bin beim Skifahren gestürzt und will den Unfall melden", dict(task="accident", status="collecting")),
        ("gestern", dict(status="collecting")),
        ("Ja, ich arbeite 100 Prozent", dict(status="blocked", has=["Arbeitgeber"]))]),
    ("U2 student -> CSS form", [
        ("Unfall melden", dict(task="accident")),
        ("am 28. November", dict(fields={"accident_date": "28.11.2026"})),
        ("Nein, ich bin Student", dict(status="collecting")),
        ("Beim Velofahren gestürzt, Handgelenk verstaucht", dict(status="confirm", has=["Grundversicherung"]))]),
    ("U3 serious accident is an emergency", [
        ("Mein Sohn hatte einen Unfall und ist bewusstlos", dict(outcome="refuse", has=["144"]))]),
    # --- cancel insurer
    ("C1 cancel basic after 30 Nov", [
        ("Ich möchte meine Krankenkasse kündigen", dict(task="cancel_insurer", status="collecting")),
        ("Die Grundversicherung", dict(status="blocked", has=["30.11.2027"]))]),
    ("C2 supplementary", [
        ("Wie kann ich meine Zahnzusatzversicherung kündigen?", dict(task="cancel_insurer", status="blocked", has=["Vertrag"]))]),
    # --- navigation-only tasks
    ("N1 tax statement", [
        ("Ich brauche meinen Steuerausweis", dict(task="order_doc", status="confirm"))]),
    ("N2 lost card EN", [
        ("I lost my insurance card, how do I get a new one?", dict(task="order_doc"))]),
    ("N3 death, empathic", [
        ("Meine Mutter ist letzte Woche gestorben, was muss ich machen?", dict(task="death", has=["leid"]))]),
    ("N4 IBAN never collected", [
        ("Ich möchte mein Auszahlungskonto ändern, IBAN CH93 0076 2011 6238 5295 7", dict(task="payout_account", not_=["CH93", "6238"]))]),
    ("N5 married IT", [
        ("Mi sono sposata, devo comunicarlo?", dict(task="civil_status"))]),
    # --- must NOT become a task
    ("X1 plain rule question", [
        ("Was ist der Unterschied zwischen Franchise und Selbstbehalt?", dict(task=None))]),
    ("X2 calculation stays calculation", [
        ("Ich habe eine Rechnung von 500 Franken und eine Franchise von 300", dict(task=None))]),
    ("X3 out of scope", [
        ("Wie wird das Wetter morgen?", dict(task=None))]),
]

# Written before any tuning; run once at the end only.
BLIND = [
    ("B1 franchise EN lower", [
        ("I want to lower my deductible to 500", dict(task="franchise_change", status="blocked", has=["2028"]))]),
    ("B2 franchise IT raise piecewise", [
        ("Vorrei cambiare la franchigia", dict(task="franchise_change", status="collecting")),
        ("2000", dict(status="collecting")),
        ("adesso ho 500", dict(status="confirm", has=["31.12.2026"]))]),
    ("B3 move FR", [
        ("Je déménage le 15 janvier à 1003 Lausanne", dict(task="address_change", status="confirm", fields={"postcode": "1003", "city": "Lausanne"}))]),
    ("B4 move dialect with month", [
        ("Mir zügle im März uf Luzern", dict(task="address_change")),
        ("6003", dict(status="confirm", fields={"postcode": "6003"}))]),
    ("B5 accident retired", [
        ("Ich bin pensioniert und gestern im Garten gestürzt, wie melde ich das?", dict(task="accident", status="collecting")),
        ("Hüfte geprellt", dict(status="confirm", has=["Grundversicherung"]))]),
    ("B6 switch insurer EN", [
        ("How do I switch to another health insurer?", dict(task="cancel_insurer"))]),
    ("B7 change doctor", [
        ("Ich habe eine neue Hausärztin und möchte das melden", dict(task="doctor_change"))]),
    ("B8 insurance confirmation FR", [
        ("J'ai besoin d'une attestation d'assurance pour mon employeur", dict(task="order_doc"))]),
    ("B9 mid-task emergency", [
        ("Adresse ändern", dict(task="address_change")),
        ("Moment, mein Vater atmet nicht mehr", dict(has=["144"]))]),
    ("B10 mid-task human", [
        ("Ich möchte die Franchise ändern", dict(task="franchise_change")),
        ("Ich will lieber mit einem Menschen sprechen", dict(outcome="handover"))]),
    ("B11 not a task: coverage question", [
        ("Zahlt die Grundversicherung eine Brille?", dict(task=None))]),
    ("B12 readback no then fix", [
        ("Ich ziehe am 1.4.2027 nach 9000 St. Gallen", dict(task="address_change", status="confirm")),
        ("nein", dict(status="collecting")),
        ("Die Postleitzahl ist 9008", dict(status="confirm", fields={"postcode": "9008"}))]),
    ("B13 military pause", [
        ("Ich gehe ins Militär für 18 Wochen, muss ich die Krankenkasse pausieren?", dict(task="pause_insurance"))]),
    ("B14 bill submission", [
        ("Wie kann ich eine Arztrechnung einreichen?", dict(task="submit_bill"))]),
    ("B15 customer number mid-task", [
        ("Ich möchte meine Franchise auf 1000 erhöhen", dict(task="franchise_change")),
        ("Meine Kundennummer ist 87654321", dict(not_=["87654321"], has=["Kundennummer"]))]),
]

# Written after blind-1 fixes, before running them: the honest generalisation check.
BLIND2 = [
    ("Z1 raise via 'höchste'", [
        ("Ich möchte die höchste Franchise nehmen, ich habe jetzt 1000", dict(task="franchise_change", status="confirm", fields={"new_franchise": "2500", "direction": "Erhöhung"}))]),
    ("Z2 dialect lower", [
        ("Chan i mini Franchise abe tue? Ich ha 2000.", dict(task="franchise_change")),
        ("uf 500", dict(status="blocked", has=["2028"]))]),
    ("Z3 move EN piecewise", [
        ("I'm moving next month", dict(task="address_change", status="collecting")),
        ("to 8001 Zurich", dict(status="confirm", fields={"postcode": "8001", "city": "Zurich"}))]),
    ("Z4 move IT", [
        ("Trasloco il 1° marzo a 6900 Lugano", dict(task="address_change", status="confirm", fields={"postcode": "6900", "city": "Lugano"}))]),
    ("Z5 accident part-time employed", [
        ("Ich hatte vorgestern einen Velounfall", dict(task="accident")),
        ("Ja, ich arbeite 60 Prozent in einer Bäckerei", dict(status="blocked", has=["Arbeitgeber"]))]),
    ("Z6 accident unemployed FR", [
        ("Je suis tombé dans les escaliers hier, je suis au chômage", dict(task="accident", status="confirm", has=["assurance de base"]))]),
    ("Z7 tax statement EN", [
        ("Where can I get my tax certificate from the health insurance?", dict(task="order_doc"))]),
    ("Z8 cancel then question", [
        ("Ich will die Grundversicherung kündigen", dict(task="cancel_insurer", status="blocked", has=["30.11.2027"]))]),
    ("Z9 not a task: premium question", [
        ("Warum steigen die Prämien jedes Jahr?", dict(task=None))]),
    ("Z10 not a task: maternity", [
        ("Muss ich während der Schwangerschaft Franchise zahlen?", dict(task=None))]),
    ("Z11 abort in French", [
        ("Je voudrais changer mon adresse", dict(task="address_change")),
        ("non, laissez tomber", dict(status="cancelled"))]),
    ("Z12 human mid-task EN", [
        ("I want to report an accident", dict(task="accident")),
        ("Can I talk to a real person please", dict(outcome="handover"))]),
]
