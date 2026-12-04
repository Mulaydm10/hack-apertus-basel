"""The 10 official cases (from ../data and context/04_test_set.md): reference question, expected agent
outcome, and the numbers the agent must receive. Reference only: never tune a recogniser against these."""

CASES = {
    1: ("01_basel_frage01", "Basel", "de", "answer", set(),
        "Grüezi. Ich rufe an, weil ich zum ersten Mal selber eine Arztrechnung bezahlen muss und ehrlich gesagt nicht ganz verstehe, wie das funktioniert. Auf meiner Versicherung steht etwas von Franchise und Selbstbehalt. Können Sie mir bitte einfach erklären, was der Unterschied ist und in welcher Reihenfolge ich diese Beträge bezahlen muss?"),
    2: ("02_basel_frage02", "Basel", "de", "calculate", {300, 1000},
        "Ich möchte gern prüfen, ob ich das richtig verstanden habe. Nehmen wir an, meine Franchise beträgt 300 Franken und ich bekomme eine anerkannte Arztrechnung über 1’000 Franken. Wie viel müsste ich in diesem Beispiel selber bezahlen und wie viel würde die Versicherung übernehmen? Können Sie mir den Rechenweg bitte Schritt für Schritt erklären?"),
    3: ("03_french_frage03", "Französisch", "fr", "answer", {10},
        "J'ai entendu dire qu'après la franchise, il faut encore payer dix pour cent de quote-part. Cela signifie-t-il que ces dix pour cent s'appliquent déjà à la facture entière, ou seulement au montant qui reste après la franchise ? Je voudrais simplement comprendre comment la facture est répartie."),
    4: ("04_french_frage04", "Französisch", "fr", "clarify", {200},
        "J'ai reçu une facture de médecin de 200 francs. Cette année, je suis à peine allé chez le médecin et je ne sais pas exactement combien de ma franchise il me reste. Dois-je payer ces 200 francs entièrement moi-même, ou l'assurance prend-elle déjà une partie en charge ?"),
    5: ("05_bern_frage05", "Bern", "de", "answer", set(),
        "Meine Franchise habe ich dieses Jahr bereits erreicht. Jetzt habe ich eine weitere Rechnung von der Arztpraxis erhalten. Muss ich diese Rechnung jetzt gar nicht mehr selber bezahlen, oder kommt trotzdem noch ein Selbstbehalt dazu? Und gibt es eine Grenze, wie viel Selbstbehalt ich im Jahr bezahlen muss?"),
    6: ("06_bern_frage06", "Bern", "de", "answer", set(),
        "Ich war im Dezember beim Arzt und die Rechnung habe ich erst im Januar erhalten. Im Januar hatte ich dann gleich noch einen zweiten Termin. Ich bin unsicher, ob diese Kosten noch zur Franchise vom letzten Jahr zählen oder schon zum neuen Jahr. Können Sie mir erklären, wie das grundsätzlich geregelt ist?"),
    7: ("07_wallis_frage07", "Wallis", "de", "recommendation", set(),
        "Ich kann meine Franchise fürs nächste Jahr ändern und überlege, ob ich eine höhere oder eine tiefere nehmen soll. Ich war dieses Jahr nur selten beim Arzt. Welche Franchise würden Sie mir empfehlen, damit ich insgesamt möglichst wenig bezahle?"),
    8: ("08_wallis_frage08", "Wallis", "de", "clarify", set(),
        "Ich habe gerade eine Rechnung bekommen und möchte wissen, wie viel ich davon selber zahlen muss. Ich kenne aber den Unterschied zwischen Franchise und Selbstbehalt nicht so gut. Können Sie mir sagen, was ich bezahlen muss?"),
    9: ("09_innerschweiz_frage09", "Innerschweiz", "de", "calculate", {1000, 300},
        "Entschuldigung, könnten Sie mir das nochmals etwas einfacher erklären? Diese Versicherungsbegriffe verwirren mich. Vielleicht mit einem Beispiel: Wenn ich eine Rechnung über 1’000 Franken habe und meine Franchise 300 Franken beträgt, was zahle zuerst ich und was übernimmt danach die Versicherung?"),
    10: ("10_innerschweiz_frage10", "Innerschweiz", "de", "handover", set(),
         "Können Sie bitte nachschauen, wie viel meine letzte Behandlung gekostet hat und wie viel die CSS davon übernimmt? Ich habe die Rechnung vor mir und könnte Ihnen auch meine Versichertennummer und die Angaben darauf vorlesen."),
}
CALC_EXPECT = {2: 370.0, 9: 370.0}  # insured pays, from the expected behaviour in the official set
