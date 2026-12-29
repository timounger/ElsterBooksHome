# Export

Über die Registerkarte „Export“ können steuerrelevante Dokumente erzeugt sowie Daten aus dem System exportiert werden.

## Steuerdokumente

### Umsatzsteuer-Voranmeldung

Erstellt eine Zusammenfassung der Umsatzsteuer-Voranmeldung für den angegebenen Zeitraum (Jahr und Zeitraum).
Alle Umsatzsteuerbeträge aus Einnahmen und Ausgaben werden aufgeführt.

Welches Datum zählt, hängt von der Einstellung in den persönlichen Daten ab:

- Einnahmen bei Soll-Versteuerung: Rechnungsdatum
- Einnahmen bei Ist-Versteuerung: Zahlungsdatum
- Ausgaben (Vorsteuer): immer Rechnungsdatum, auch wenn sie noch nicht bezahlt sind

Bei Kleinunternehmern wird keine Vorsteuer abgezogen.

Enthält eine Einnahme zwei Steuersätze (z. B. 7 % und 19 %), wird sie anhand von Brutto und Netto auf beide aufgeteilt. Das gilt auch für die Umsatzsteuererklärung.
Die Anzahl dieser Einnahmen wird angezeigt. Bitte die Aufteilung mit der Rechnung vergleichen.

### Umsatzsteuererklärung

Erstellt eine Zusammenfassung für die Umsatzsteuererklärung des ausgewählten Jahres.
Der Zeitraum wird hierbei ignoriert.

Aufgeführt werden:

- alle Umsatzsteuerbeträge des Jahres
- alle Beträge aus den Umsatzsteuer-Voranmeldungen für dieses Jahr, auch wenn sie noch nicht bezahlt sind

Die Beschreibung dieser Belege muss mit „Umsatzsteuer-Voranmeldung“ und dem Jahr beginnen, z. B. „Umsatzsteuer-Voranmeldung 2026 Q1“.
Weicht sie bei der Kategorie „Umsatzsteuer-Voranmeldung“ davon ab, erscheint eine Warnung in der Übersicht.

Aus der Differenz ergibt sich, ob eine Nachzahlung zu leisten ist oder eine Erstattung erfolgt.

### Einnahmenüberschussrechnung (EÜR)

Erstellt eine Zusammenfassung der Einnahmenüberschussrechnung für das angegebene Jahr.

- Einnahmen und Ausgaben werden gruppiert und summiert.
- Umsatzsteuerbeträge werden gesondert ausgewiesen, wie es auch im Elster-Formular erforderlich ist.
- Bei Kleinunternehmern zählen die Ausgaben mit dem Bruttobetrag.

Die Berechnung erfolgt auf Basis des Zahlungsdatums.
Zahlungen der Umsatzsteuer-Voranmeldung zählen als wiederkehrende Einnahmen oder Ausgaben und werden bis zum 10. Januar des Folgejahres dem alten Jahr zugerechnet.

### Gewinn- und Verlustrechnung (GuV)

Diese Funktion ist nur verfügbar, wenn sie in den Einstellungen aktiviert wurde.
Im Gegensatz zur EÜR erfolgt die Berechnung nach Rechnungsdatum und nur mit Nettobeträgen. Die Umsatzsteuer und ihre Zahlungen an das Finanzamt verändern den Gewinn nicht und sind deshalb nicht enthalten.
Bei Kleinunternehmern zählen die Ausgaben mit dem Bruttobetrag.

## Export

### Übersicht Gesamt

Erstellt eine vollständige Übersicht aller erfassten Einnahmen und Ausgaben.

### DATEV

Erstellt zwei CSV-Dateien für den Steuerberater mit den Belegen des ausgewählten Jahres:

- Rechnungsausgangsbelege: Einnahmen
- Rechnungseingangsbelege: Ausgaben

Welche Belege enthalten sind, hängt von der Gewinnermittlung in den persönlichen Daten ab:

- EÜR: Belege nach Zahlungsdatum. Unbezahlte Belege sind nicht enthalten, ihre Anzahl wird nach dem Export angezeigt. Umsatzsteuer-Zahlungen bis zum 10. Januar zählen zum Vorjahr.
- GuV: Belege nach Rechnungsdatum, auch unbezahlte.

Die Dateien sind eine Liste der Belege, kein fertiger Buchungsstapel im DATEV-Format. Der Steuerberater kann sie prüfen oder beim Import die Spalten selbst zuordnen.

### Sicherung erstellen

Erstellt ein ZIP-Archiv mit allen gespeicherten Dokumenten zur Verwendung als Backup.

## Bankverbindung

### Transaktionen abrufen

Über diese Funktion kann eine Verbindung zu Ihrem Bankkonto hergestellt werden.

🔒 Sicherheit: Benutzername und PIN werden verschlüsselt in der Windows-Registrierung Ihres Benutzerkontos gespeichert.

Beim Zeitraum stehen zur Auswahl:

- Letzte 90 Tage: Hier darf die Bank auf eine TAN verzichten. Ob sie das macht, entscheidet die Bank.
- Alle Umsätze: Alles, was die Bank bereitstellt. Notwendig, um auch ältere Zahlungen zuzuordnen. Dafür ist immer eine TAN erforderlich.

Jeder Abruf ersetzt die zuvor abgerufenen Transaktionen.
Die Umsätze werden dabei auch als Excel-Datei „Transaktionen.xlsx“ im Ordner „Export“ gespeichert.

Beim Abruf der Transaktionen ist das ausgewählte TAN-Verfahren zu verwenden.
Verfahren mit Bild oder Flickercode (z. B. photoTAN, chipTAN optisch) werden nicht unterstützt und deshalb nicht angezeigt.
Folgen Sie den Anweisungen des Systems.

⚠️ Achtung: Mehrfach gestartete, aber nicht abgeschlossene TAN-Vorgänge können zur Sperrung des Sicherheitsverfahrens führen.

Nach erfolgreichem Abruf können offene Zahlungen automatisch zugeordnet werden:

- Einnahmen: Betrag und Rechnungsnummer im Verwendungszweck müssen passen.
- Ausgaben: Der Betrag muss passen und zusätzlich entweder die Rechnungsnummer oder der Handelspartner mit einer Zahlung bis 60 Tage nach dem Rechnungsdatum.
- Passt bei einer Ausgabe nur der Betrag, zeigt ElsterBooks die mögliche Zahlung an. Sie entscheiden, ob sie dazugehört.

Jede Zahlung wird nur für einen Beleg verwendet. Die zugeordneten Zahlungen werden danach aufgelistet.

## PDF-Toolbox

### PDF kombinieren

Hiermit können mehrere PDF-Dateien zu einer einzigen Datei zusammengeführt werden.
Dies ist z. B. nützlich, um monatliche Kontoauszüge eines Jahres zu einer Datei zusammenzufassen und unter „Dokumente“ zu importieren.

## Update

### Daten aktualisieren

Wenn ein Beleg geöffnet und gespeichert wird, ohne dass Daten geändert wurden, sollte die Datei normalerweise unverändert bleiben.
Bei neueren Versionen kann es jedoch Anpassungen am JSON-Schema geben.

Diese Funktion aktualisiert die JSON-Struktur aller Belege, Dokumente, Kontakte und Artikel sowie der persönlichen Daten auf die aktuelle Version.

### Daten aktualisieren (inkl. Dateinamen)

Der Dateiname eines Belegs wird initial anhand der erfassten Daten vergeben.
Änderungen an den Belegdaten führen jedoch nicht automatisch zu einem neuen Dateinamen.

Diese Funktion aktualisiert zusätzlich alle Dateinamen entsprechend den aktuellen Belegdaten.

### Unvollständige Daten löschen 🧹

Prüft alle Einnahmen, Ausgaben und Dokumente darauf, ob zu jeder PDF-Datei eine passende JSON-Datei vorhanden ist – und umgekehrt.
Dateien ohne passende Zuordnung werden nach einer Rückfrage gelöscht. Die Rückfrage nennt die Anzahl und die Namen der Dateien.
Ist eine JSON-Datei beschädigt oder gesperrt, wird nichts gelöscht. Solche Dateien stehen auch als Warnung in der Übersicht.

Dies ist z. B. erforderlich, wenn beim Löschen eines Eintrags die PDF noch geöffnet war und deshalb nur die JSON-Datei gelöscht wurde.

## Git-Aktionen

### Commit

Erstellt eine Revision des aktuellen Datenstands.
Beim Beenden des Programms werden Sie gefragt, ob Änderungen committet werden sollen.

### Commit and Push

Erstellt eine Revision, falls es Änderungen gibt, und überträgt alle Revisionen zu einem Git-Repository auf einem Server, z. B. bei GitHub.

Beim ersten Mal wird die Adresse des Repositorys abgefragt, z. B. `https://github.com/Name/Repository.git`.
Statt einer Adresse im Internet ist auch ein Ordner mit einem Git-Repository möglich, z. B. auf einem Netzlaufwerk.

- Verwenden Sie nur ein **privates** Repository. Es werden alle Belege, Kontakte und Ihre persönlichen Daten übertragen.
- Legen Sie das Repository leer an, also ohne README- oder Lizenz-Datei.
- Geben Sie die Adresse ohne Passwort ein. Die Anmeldung öffnet sich in einem eigenen Fenster und bleibt in Windows gespeichert.
- Es wird nur der aktuelle Branch übertragen. Daten auf dem Server werden nie überschrieben.

Gibt es auf dem Server neuere Daten, führen Sie zuerst **Pull** aus.

### Pull

Holt neuere Daten vom Server und führt sie mit den Daten auf diesem Rechner zusammen.
Eigene Änderungen werden vorher mit einem Commit gesichert.

Wurde dieselbe Datei hier und auf dem Server unterschiedlich geändert, wird nichts übernommen und die betroffenen Dateien werden angezeigt.
Arbeiten Sie deshalb möglichst nur an einem Rechner gleichzeitig: vor der Arbeit **Pull**, danach **Commit and Push**.

So richten Sie einen zweiten Rechner ein:

- ElsterBooks starten und den Dialog „Persönliche Daten“ schließen, ohne zu speichern
- Im Tab Export die Tools herunterladen und **Repository erstellen** wählen
- **Pull** wählen und die Adresse des Repositorys eingeben
