# Buchhaltung

Dieses Modul dient zur Erfassung und Verwaltung aller buchhaltungsrelevanten Dokumente. Buchungen können ausschließlich zusammen mit einem Beleg im PDF- oder XML-Format erfasst werden.

## Bereiche

- Einnahmen: Erfassen von Zahlungseingängen
- Ausgaben: Erfassen von Zahlungsausgängen
- Dokumente: Ablage weiterer Unterlagen, die keine Zahlungen enthalten (z. B. Verträge, Schriftverkehr)

## Metadaten-Erfassung

Je nach Dokumenttyp können unterschiedliche Metadaten hinterlegt werden.

Die Metadaten lassen sich teilweise automatisch auslesen:

- Umsatzsteuererklärungen / Umsatzsteuer-Voranmeldungen: von Elster bereitgestellte PDFs werden automatisch analysiert.
- XRechnungen / ZUGFeRD-Rechnungen: Metadaten werden direkt aus den XML-Daten entnommen. Beide Formate der XRechnung (CII und UBL) werden gelesen. Bei Gutschriften und fremden Währungen erscheint ein Hinweis. Die Gutschrift eines Lieferanten wird bei den Einnahmen erfasst, eine eigene Gutschrift an Kunden bei den Ausgaben. Auch bei Schlussrechnungen mit abgezogenem Abschlag erscheint ein Hinweis: Ist der Abschlag schon als eigener Beleg erfasst, bitte nur den Restbetrag eintragen.
- Sonstige Belege: Können per KI-gestützter Texterkennung ausgelesen werden. Die gewünschte KI-Engine lässt sich in den Einstellungen auswählen und konfigurieren. Steht kein Nettobetrag auf dem Beleg, wird er aus dem Bruttobetrag und dem Steuersatz berechnet. Bei mehreren Steuersätzen ohne Nettobetrag bitte den Nettobetrag selbst eintragen.
- Dokumente (z. B. Verträge, Schriftverkehr): Datum und Beschreibung werden per KI erkannt. Ohne KI wird der Dateiname verwendet. Ein Datum am Anfang wird dabei übernommen, z. B. `2026-03-05 Mietvertrag.pdf`.

Die Kategorie wird vom letzten Beleg desselben Handelspartners übernommen, solange Sie keine andere eintragen. Sie können die Kategorie aus der Liste auswählen oder eintippen.

Hinweis: Bei aktivierter KI-Belegerkennung wird auch der Text neuer Dokumente an den gewählten KI-Anbieter übertragen. Für vertrauliche Unterlagen eignet sich Ollama (offline).

## Eintrag löschen

Mit einem Rechtsklick auf eine Zeile der Tabelle lässt sich der Eintrag löschen. Bei Kontakten kann hier auch direkt eine Rechnung erstellt werden.

## Eingabe mit der Tastatur

Gilt für Belege, Dokumente und Kontakte:

- Strg + S speichert und schließt das Fenster.
- Tab springt ins nächste Feld, Umschalt + Tab ins vorherige.
- Esc schließt das Fenster. Bei nicht gespeicherten Änderungen wird vorher nachgefragt.

## PDF-Vorschau

- Text markieren: linke Maustaste gedrückt halten und ziehen. Strg + A markiert den ganzen Text der Seite.
- Text kopieren: Strg + C oder Rechtsklick auf die Vorschau.
- Text in ein Feld übernehmen: Text markieren und per Rechtsklick das Feld auswählen. Der bisherige Inhalt wird ersetzt, ein Kommentar wird ergänzt.
- Suchen: Strg + F. Enter springt zum nächsten Treffer, Umschalt + Enter zum vorherigen, Esc schließt die Suche.
- Blättern: Bild auf / Bild ab, auch wenn gerade ein Eingabefeld aktiv ist.
- Zoomen: Strg + Mausrad oder Strg + Plus / Minus. Strg + 0 stellt die volle Seitenbreite wieder her.
- Verschieben: Strg + linke Maustaste oder Mausrad gedrückt halten und ziehen. Umschalt + Mausrad scrollt seitlich.
- Datei öffnen: Doppelklick auf die Vorschau.

Eingescannte PDFs ohne Textebene enthalten keinen markierbaren Text.

## Datenablage

Alle Dateien werden im Ordner „Data“ gespeichert.
Für diesen Ordner kann optional ein Git-Repository eingerichtet werden, um Dokumente revisionssicher abzulegen.
Beim Beenden des Programms werden Sie gefragt, ob Änderungen committet werden sollen.

## Anforderungen nach GoBD

Für eine ordnungsgemäße elektronische Buchführung müssen die Grundsätze zur ordnungsmäßigen Führung und Aufbewahrung von Büchern, Aufzeichnungen und Unterlagen (GoBD) eingehalten werden:

- Nachvollziehbarkeit und Nachprüfbarkeit: Alle Prozesse und Daten müssen für Dritte (z. B. Betriebsprüfer) verständlich sein.
- Vollständigkeit und Richtigkeit: Jeder Geschäftsvorfall muss vollständig und korrekt erfasst werden.
- Zeitgerechte Erfassung: Buchungen sollen zeitnah und in chronologischer Reihenfolge erfolgen.
- Unveränderbarkeit: Erfasste Originaldaten dürfen nicht verändert werden, ohne dies zu protokollieren.
- Protokollierung: Änderungen müssen dauerhaft nachvollziehbar sein.
- Verfahrensdokumentation: Es muss dokumentiert sein, wie das System genutzt wird, welche Prozesse existieren und wer dafür verantwortlich ist.
- Aufbewahrungspflichten: Rechnungen und Buchungsbelege müssen in der Regel 8 Jahre aufbewahrt werden, Bücher, Aufzeichnungen und Jahresabschlüsse 10 Jahre.
- Maschinelle Auswertbarkeit: Daten müssen in einem Format vorliegen, das technisch auswertbar ist (z. B. für digitale Betriebsprüfungen).

## Datensicherung

Da Belege 8 Jahre und Aufzeichnungen 10 Jahre aufbewahrt werden müssen, ist eine regelmäßige Datensicherung zwingend erforderlich.

Empfohlene Maßnahmen:

- Regelmäßige Backups auf externe Datenträger oder Cloud-Speicher
- Synchronisation mit GitHub zur zusätzlichen Absicherung und revisionssicheren Archivierung
