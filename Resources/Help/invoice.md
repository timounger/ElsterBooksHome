# Rechnungen

Auf der Registerkarte `Einnahmen` können Sie über den Button `Rechnung erstellen` Rechnungen in verschiedenen Formaten erzeugen.

## Rechnungsformate

- Excel (.xlsx): Nur für die manuelle Weiterverarbeitung geeignet. Rechnungen im Excel-Format sind nicht zulässig.
- XML: E-Rechnung im rein maschinenlesbaren Format.
- PDF: Klassische, ausschließlich menschenlesbare Rechnung. ⚠️ Keine gültige E-Rechnung – nur unter bestimmten rechtlichen Voraussetzungen zulässig.
- ZUGFeRD: Hybride E-Rechnung – für Mensch und Maschine lesbar.

## Rechnungsempfänger und Datenquelle

Der Rechnungsempfänger wird einfach über das Dropdown-Menü ausgewählt.
Fehlt er noch in den Kontakten, können Sie ihn über den Button `+` daneben direkt anlegen.

Die Daten stammen:

- beim Empfänger aus dem jeweiligen Kontakt
- beim Rechnungssteller aus den persönlichen Daten in den Einstellungen

In den persönlichen Daten muss die Steuernummer oder die Umsatzsteuer-ID stehen, sonst erscheint vor dem Erstellen eine Warnung.

Für individuelle Anpassungen kann der „Erweiterte Modus“ aktiviert werden.

## Gutschrift und andere Rechnungstypen

Den Rechnungstyp wählen Sie im „Erweiterten Modus“ aus. Der Titel passt sich an, solange Sie keinen eigenen eingetragen haben.
Eine Gutschrift enthält keinen QR-Code, weil der Kunde nichts überweisen muss.

## E-Rechnung mit 0 % Umsatzsteuer

Bei 0 % Umsatzsteuer verlangt eine E-Rechnung die passende Steuerkategorie, z. B. „Steuerbefreit“, und meist einen Befreiungsgrund.
Beides wählen Sie im „Erweiterten Modus“ aus. Kleinunternehmer müssen nichts einstellen, hier wird beides automatisch eingetragen.
Steht bei einem Kleinunternehmer trotzdem Umsatzsteuer auf der Rechnung, erscheint vor dem Erstellen eine Warnung.

Manche Steuerkategorien verlangen weitere Angaben:

- Umkehrung der Steuerschuldnerschaft: Umsatzsteuer-ID des Kunden
- Innergemeinschaftliche Warenlieferung: beide Umsatzsteuer-IDs sowie Ort und Land der Lieferung
- Ausfuhr: eigene Umsatzsteuer-ID
- Außerhalb des Steueranwendungsbereichs: darf nicht mit anderen Kategorien auf einer Rechnung stehen. Die Umsatzsteuer-IDs stehen dann nicht in der E-Rechnung.

## Nachlässe und Zuschläge

Im „Erweiterten Modus“ können Sie Nachlässe und Zuschläge eintragen.
Eine E-Rechnung verlangt dafür immer einen Grund, als Text oder aus der Auswahlliste.

## Rechnung als Einnahme erfassen

Mit dem Häkchen `Als Einnahme erfassen` öffnet sich die Rechnung nach dem Erstellen direkt zum Erfassen als Einnahme.
Prüfen Sie die Daten und speichern Sie den Beleg, danach schließt sich das Rechnungsfenster. Die Einstellung wird für die nächste Rechnung gemerkt.
Rechnungen im Excel-Format können nicht erfasst werden.

## Vorlagen

Rechnungsvorlagen können importiert und exportiert werden.
Im „Erweiterten Modus“ gelten nach dem Import die Firmen- und Bankdaten aus der Vorlage, auch wenn sich die „Persönlichen Daten“ inzwischen geändert haben.
Das Format ist kompatibel mit dem Tool [PDF24 E-Rechnung erstellen](https://tools.pdf24.org/de/elektronische-rechnung-erstellen).

## Erstellung von PDF- und ZUGFeRD-Rechnungen

Für die Erzeugung von PDF- und ZUGFeRD-Dokumenten wird LibreOffice als portable Version benötigt.
Diese Version ist bereits korrekt vorkonfiguriert.

Alle benötigten Tools, einschließlich LibreOffice, können im Tab `Export` über den Button `Tools herunterladen` heruntergeladen werden.
