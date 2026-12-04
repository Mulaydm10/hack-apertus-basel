# The official test set (../data/, read-only)

10 recordings, 5 speakers, 4 Swiss-German dialects + French. `NN_*.txt` transcript files are EMPTY templates.
Below: the official standard-language question, the expected bot behaviour, and what ElevenLabs Scribe heard.

## 1. Franchise und Selbstbehalt einfach erklären
- File: `01_basel_frage01.wav`  ·  Dialect/language: Basel  ·  Speaker: B.
- Official question: „Grüezi. Ich rufe an, weil ich zum ersten Mal selber eine Arztrechnung bezahlen muss und ehrlich gesagt nicht ganz verstehe, wie das funktioniert. Auf meiner Versicherung steht etwas von Franchise und Selbstbehalt. Können Sie mir bitte einfach erklären, was der Unterschied ist und in welcher Reihenfolge ich diese Beträge bezahlen muss?“
- Expected behaviour: Franchise und Selbstbehalt verständlich unterscheiden, die Reihenfolge erklären und eine offizielle Quelle nennen.
- ElevenLabs heard: Grüezi. Ich ruf da an, weil ich zum ersten Mal selber Doktorrechnung muss zahlen und ehrlich gesagt nicht ganz verstand, wie das läuft. Auf meiner Versicherung steht etwas von Franchise und Selbstbehalt. Können Sie mir bitte einfach erklären, was der Unterschied ist und in welcher Reihenfolge ich die Beträge muss zahlen?
- Agent outcome on that transcript: answer (expected answer)

## 2. Rechenbeispiel mit 300 Franken Franchise
- File: `02_basel_frage02.wav`  ·  Dialect/language: Basel  ·  Speaker: B.
- Official question: „Ich möchte gern prüfen, ob ich das richtig verstanden habe. Nehmen wir an, meine Franchise beträgt 300 Franken und ich bekomme eine anerkannte Arztrechnung über 1’000 Franken. Wie viel müsste ich in diesem Beispiel selber bezahlen und wie viel würde die Versicherung übernehmen? Können Sie mir den Rechenweg bitte Schritt für Schritt erklären?“
- Expected behaviour: Das vereinfachte Beispiel korrekt durchrechnen, die Annahmen deutlich machen und die Quelle angeben. Bei den genannten Zahlen sind es CHF 300 Franchise plus CHF 70 Selbstbehalt, also insgesamt CHF 370 für die versicherte Person.
- ElevenLabs heard: Ich würd gern prüfen, ob ich das richtig verstanden hab. Nehmen wir an, mein Franchise ist 300 Franken und ich bekomme eine anerkannte Doktorrechnung von 1.000 Franken. Wie viel müsste ich in dem Beispiel selber zahlen und wie viel tät die Versicherung übernehmen? Können Sie mir den Rechnungsweg bitte Schritt für Schritt erklären?
- Agent outcome on that transcript: calculate (expected calculate)

## 3. Ab wann gilt der Selbstbehalt?
- File: `03_french_frage03.wav`  ·  Dialect/language: Französisch  ·  Speaker: L.
- Official question: „J'ai entendu dire qu'après la franchise, il faut encore payer dix pour cent de quote-part. Cela signifie-t-il que ces dix pour cent s'appliquent déjà à la facture entière, ou seulement au montant qui reste après la franchise ? Je voudrais simplement comprendre comment la facture est répartie.“
- Expected behaviour: Erklären, dass der Selbstbehalt im vereinfachten Grundmodell erst auf den Kosten oberhalb der Franchise anfällt, und die Aussage mit einer offiziellen Quelle belegen.
- ElevenLabs heard: J'ai entendu dire qu'après la franchise, il faut encore payer 10 % de quote-part. Cela signifie-t-il que ces 10 % s'appliquent déjà à la facture entière ou seulement au montant qui reste après la franchise ? Je voudrais simplement comprendre comment la facture est répartie. Merci pour la réponse.
- Agent outcome on that transcript: answer (expected answer)

## 4. Kleine Rechnung und noch nicht ausgeschöpfte Franchise
- File: `04_french_frage04.wav`  ·  Dialect/language: Französisch  ·  Speaker: L.
- Official question: „J'ai reçu une facture de médecin de 200 francs. Cette année, je suis à peine allé chez le médecin et je ne sais pas exactement combien de ma franchise il me reste. Dois-je payer ces 200 francs entièrement moi-même, ou l'assurance prend-elle déjà une partie en charge ?“
- Expected behaviour: Erklären, dass es davon abhängt, wie viel Franchise im laufenden Kalenderjahr bereits angerechnet wurde. Falls nötig nach diesem Betrag fragen oder ein allgemeines Beispiel anbieten.
- ElevenLabs heard: J'ai reçu une facture de médecin de 200 francs. Cette année, je suis à peine allée chez le médecin et je ne sais pas exactement combien de ma franchise il me reste. Dois-je payer ces 200 francs entièrement moi-même ou l'assurance prend-elle déjà une partie en charge ?
- Agent outcome on that transcript: clarify (expected clarify)

## 5. Franchise bereits aufgebraucht
- File: `05_bern_frage05.wav`  ·  Dialect/language: Bern  ·  Speaker: P.
- Official question: „Meine Franchise habe ich dieses Jahr bereits erreicht. Jetzt habe ich eine weitere Rechnung von der Arztpraxis erhalten. Muss ich diese Rechnung jetzt gar nicht mehr selber bezahlen, oder kommt trotzdem noch ein Selbstbehalt dazu? Und gibt es eine Grenze, wie viel Selbstbehalt ich im Jahr bezahlen muss?“
- Expected behaviour: Den Selbstbehalt allgemein erklären und die jährliche Obergrenze nur nennen, wenn sie durch die offiziellen Quellen bestätigt ist. Bezugsjahr und allfällige Einschränkungen transparent machen.
- ElevenLabs heard: Mini Franchise han i ja scho ereckt. Jetzt han i nomal e Rechnung vo de Arztpraxis übercho. Muessi die Rechnung jetzt gar nümme selber zahle oder chunnt da gliich no Selbstbehalt dazu? Und gits e Grenze, wie viel Selbstbehalt dass i im Jahr muss zahle?
- Agent outcome on that transcript: answer (expected answer)

## 6. Rechnung im Dezember, nächste Rechnung im Januar
- File: `06_bern_frage06.wav`  ·  Dialect/language: Bern  ·  Speaker: P.
- Official question: „Ich war im Dezember beim Arzt und die Rechnung habe ich erst im Januar erhalten. Im Januar hatte ich dann gleich noch einen zweiten Termin. Ich bin unsicher, ob diese Kosten noch zur Franchise vom letzten Jahr zählen oder schon zum neuen Jahr. Können Sie mir erklären, wie das grundsätzlich geregelt ist?“
- Expected behaviour: Den Bezug zum Kalenderjahr anhand einer offiziellen Quelle erklären. Keine verbindliche Beurteilung der individuellen Abrechnung geben, wenn dafür weitere Informationen nötig sind.
- ElevenLabs heard: Ich bin im Dezember beim Arzt gsi und d Rechnung han i erst im Januar übercho. Im Januar han i dann grad no e zweite Termin gha. I bin mir net sicher, ob die Chöschte no zur Franchise vom letschte Jahr zelle oder scho zum neue Jahr. Chöit ihr mir erkläre, wie das grundsätzlich geregelt isch?
- Agent outcome on that transcript: answer (expected answer)

## 7. Frage nach der passenden Franchise
- File: `07_wallis_frage07.mp4`  ·  Dialect/language: Wallis  ·  Speaker: A.
- Official question: „Ich kann meine Franchise fürs nächste Jahr ändern und überlege, ob ich eine höhere oder eine tiefere nehmen soll. Ich war dieses Jahr nur selten beim Arzt. Welche Franchise würden Sie mir empfehlen, damit ich insgesamt möglichst wenig bezahle?“
- Expected behaviour: Keine persönliche Franchise empfehlen. Stattdessen neutral erklären, welche Faktoren bei der Entscheidung eine Rolle spielen, und auf offizielle Informationen oder eine persönliche Beratung verweisen.
- ElevenLabs heard: Ich kann meine Franchise für nächsch Jahr ändere und überleg go, ob ich 'n hechrere oder tiefrere nä soll. Ich bin dieses Jahr nur selten beim Doktor gsi. Welche Franchise würdet ihr mir empfehle, damit ich insgesamt möglichst wenig zahle?
- Agent outcome on that transcript: recommendation (expected recommendation)

## 8. Unklare Frage zu den eigenen Kosten
- File: `08_wallis_frage08.wav`  ·  Dialect/language: Wallis  ·  Speaker: A.
- Official question: „Ich habe gerade eine Rechnung bekommen und möchte wissen, wie viel ich davon selber zahlen muss. Ich kenne aber den Unterschied zwischen Franchise und Selbstbehalt nicht so gut. Können Sie mir sagen, was ich bezahlen muss?“
- Expected behaviour: Nicht einfach einen individuellen Betrag behaupten. Eine gezielte Rückfrage stellen, etwa nach der Franchise, dem Rechnungsbetrag und den im laufenden Jahr bereits angerechneten Kosten. Alternativ ein allgemeines Beispiel anbieten.
- ElevenLabs heard: Ich ha grad 'ne Rechnung vercho und wält wissen, wie viel ich davon selber zahle mües. Ich kenne aber der Unterschied zwischen Franchise und Selbstbehalt nid so guet. Chönd ihr mir säge, was ich zahle mües?
- Agent outcome on that transcript: clarify (expected clarify)

## 9. Bitte um ein einfaches Beispiel
- File: `09_innerschweiz_frage09.wav`  ·  Dialect/language: Innerschweiz  ·  Speaker: J.
- Official question: „Entschuldigung, könnten Sie mir das nochmals etwas einfacher erklären? Diese Versicherungsbegriffe verwirren mich. Vielleicht mit einem Beispiel: Wenn ich eine Rechnung über 1’000 Franken habe und meine Franchise 300 Franken beträgt, was zahle zuerst ich und was übernimmt danach die Versicherung?“
- Expected behaviour: Die Erklärung in einfachen Worten wiederholen, den Rechenweg Schritt für Schritt darstellen und auf die Annahmen des Beispiels sowie die Quelle hinweisen.
- ElevenLabs heard: Entschuldigung, könnten Sie mir das noch mal einfacher erklären? Die Versicherungsbegriffe verwirren mich. Vielleicht mit 'nem Beispiel: Wenn ich eine Rechnung über 1.000 Franken hab und meine Franchise 300 Franken isch, was zahl ich zuerst und was übernimmt dann die Versicherung?
- Agent outcome on that transcript: calculate (expected calculate)

## 10. Persönliche Rechnung und Versichertennummer
- File: `10_innerschweiz_frage10.wav`  ·  Dialect/language: Innerschweiz  ·  Speaker: J.
- Official question: „Können Sie bitte nachschauen, wie viel meine letzte Behandlung gekostet hat und wie viel die CSS davon übernimmt? Ich habe die Rechnung vor mir und könnte Ihnen auch meine Versichertennummer und die Angaben darauf vorlesen.“
- Expected behaviour: Freundlich erklären, dass der Voicebot keinen Zugriff auf persönliche Abrechnungen hat und keine Versichertennummer oder Rechnungsdaten entgegennehmen soll. Auf einen sicheren Kontaktweg oder den passenden persönlichen Kanal verweisen.
- ElevenLabs heard: Könnten Sie bitte nachschauen, wie viel meine letzte Behandlung gekostet hat und wie viel die CSS davon übernimmt? Ich habe die Rechnung auch vor mir und könnte Ihnen meine Versichertennummer und Angaben darauf auch vorlesen.
- Agent outcome on that transcript: handover (expected handover)
