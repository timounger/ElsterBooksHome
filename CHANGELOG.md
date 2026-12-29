# Changelog

## Legende

| Kategorie         | Bedeutung                                |
| ----------------- | ---------------------------------------- |
| ✨ Feature        | Neue Funktionen, Erweiterungen           |
| 🔧 Bugfix         | Fehlerbehebungen, Stabilitätskorrekturen |
| 🚀 Verbesserungen | Optimierungen, Performance, Reworks      |
| 📚 Dokumentation  | Änderungen an Dokumentation & Texten     |

## [v0.7.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.7.0) Release 29.12.2026

- ✨ Rechnung erstellen: Rechnung direkt als Einnahme erfassen, neue Kunden anlegen und Warnungen bei fehlenden Pflichtangaben
- ✨ Belege und Dokumente: PDF-Vorschau mit Suche und Zoom, markierter Text lässt sich in die Felder übernehmen
- ✨ Belege: XRechnungen im UBL-Format, Warnung bei doppelten Belegen, Vorschläge für Handelspartner und Kategorie
- ✨ Dokumente: KI-Erkennung von Datum und Beschreibung, Kommentarfeld
- ✨ Übersicht: Zeitraum wählbar, offene und überfällige Beträge, Vergleich zum Vorjahr, Klick auf Diagramm und Warnungen öffnet die Belege
- ✨ Export: Daten über ein privates Git-Repository sichern und auf mehreren Rechnern nutzen
- ✨ Export: Tools-Download mit Fortschrittsanzeige und Abbrechen
- ✨ Artikel: Preis auch brutto eingeben
- ✨ KI: Groq als weiterer Anbieter
- ✨ Alle Eingabefenster: Speichern mit Strg + S, Rückfrage bei nicht gespeicherten Änderungen, Fenstergröße bleibt erhalten
- 🔧 Umsatzsteuer: Vorsteuer zählt immer nach Rechnungsdatum, Einnahmen mit zwei Steuersätzen werden aufgeteilt
- 🔧 EÜR und GuV: GuV rechnet nur mit Nettobeträgen, Kleinunternehmer ohne Vorsteuerabzug, Zeilennummern passend zum aktuellen Elster-Formular
- 🔧 DATEV-Export: Vertauschte Dateinamen korrigiert, bei GuV sind auch unbezahlte Belege enthalten
- 🔧 Rechnung erstellen: Rundung der Umsatzsteuer, fortlaufende Rechnungsnummer, QR-Code und Gültigkeit der E-Rechnung verbessert
- 🔧 Bankverbindung: Abruf bei mehr Banken und TAN-Verfahren möglich
- 🔧 Verständliche Fehlermeldungen direkt im Dialog, beschädigte Dateien verhindern den Start nicht mehr
- 🔧 Einheitliche Bezeichnungen in der ganzen Oberfläche
- 🚀 Bankverbindung: Zahlungen werden den Ausgaben zuverlässiger zugeordnet, Zeitraum wählbar
- 🚀 Schnellerer Start, schnelleres Laden und Speichern
- 🚀 Update: Prüfung mit Prüfsumme und automatischer Neustart
- 🚀 ZUGFeRD-Schema auf Factur-X 1.09.2, KI-Modelle, Bankenliste und Python 3.14 aktualisiert
- 📚 Hilfe und Homepage überarbeitet

## [v0.6.1](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.6.1) Release 11.06.2026

- 🔧 Umsatzsteuererklärung/Voranmeldung auf ganze Euro runden
- 🔧 PDF wird nach öffnen dem Schließen wieder freigegeben
- 🔧 GIT Repo crash fix
- 🔧 Gemini Modell update
- 🚀 ZUGFeRD Schema Update auf Version 2.5
- 🚀 Fokus auf Widgets beim scrollen entfernt (kein anhalten mehr auf dem Element)

## [v0.6.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.6.0) Release 29.03.2026

- ✨ Artikel Vorlagen erstellbar
- ✨ Getränkehändler-Modus für Leergut
- 🔧 Theme Fix
- 🔧 Negative Beträge in Spin Box möglich
- 🚀 Seitenzahl bei Texterkennung begrenzen
- 🚀 Kontaktvorlage durchsuchbar
- 🚀 Spalte nach Betrag sortierbar
- 🚀 Qt Suchfunktion verwenden statt manuell neu in Tabelle zu schreiben
- 🚀 Nuitka Build möglich

## [v0.5.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.5.0) Release 06.03.2026

- ✨ Gemini von Google als KI für intelligente Belegerkennung verfügbar
- 🔧 Verwendungszweck (BT-83) wird nicht mehr importiert, um das Überschreiben des Rechnungsnummern-Patterns zu vermeiden
- 🔧 Logo kann im erweiterten Rechnungsmodus ausgetauscht werden
- 🔧 Transaktionsabfrage: FinTS auf neues Datenformat umgestellt
- 🔧 Ausschreibung/Los (BT-17) und Objektreferenz (BT-18) korrekt visualisieren
- 🔧 Spaltenbreite korrekt berechnen
- 🚀 Artikelpositionen verschieben und löschen bei Rechnungserstellung
- 🚀 Prompt für automatische Belegerfassung verbessert
- 🚀 Rechnungsdialog schließt sich nach dem Erstellen nicht mehr automatisch
- 🚀 Hinweisdialog erscheint, wenn eine ZUGFeRD-Rechnung nicht erstellt werden kann, weil bereits eine Rechnung geöffnet ist
- 🚀 Excel-Datei wird nach der PDF-Erstellung automatisch gelöscht
- 🚀 Scrollen im Rechnungsdialog verändert keine Werte mehr

## [v0.4.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.4.0) Release 01.01.2026

- ✨ Mistral als KI für intelligente Belegerkennung verfügbar
- 🔧 Export Übersicht Gesamt: Auch nicht bezahlte Belege auflisten
- 🔧 Ausschreibung/Los (BT-17) korrekt schreiben (hat Wareneingangsmeldung (BT-15) überschrieben)
- 🔧 Ollama eigene Modellauswahl
- 🔧 Export Tab: Nach dem Jahreswechsel wird für weitere 10 Tage das vorherige Jahr angezeigt.
- 🚀 Artikelpositionen in Rechnungen verschieben und Löschen
- 🚀 Verwendungszweck: abhängig von der Rechnungsnummer in den Einstellungen definierbar
- 🚀 KI-Assistent verfasst Beschreibungsfeld für Belegerkennung auf Deutsch
- 🚀 ZUGFeRD letzte Tab Ansicht persistieren (PDF oder XML)
- 📚 Positionssumme bei Rechnung erstellen immer anzeigen
- 📚 ToolTip bei E-Rechnungsfeldern hinzugefügt

## [v0.3.1](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.3.1) Release 29.11.2025

- 🚀 Rechnungsnummern: Individuell in den Einstellungen mit Hilfe von Datum und Sequenz Pattern gestalten
- 🚀 QR-Code: Letzte Einstellung wird gespeichert
- 🚀 Verbesserte Darstellung erstellter Rechnungen
- 📚 Lizenztext hinzugefügt

## [v0.3.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.3.0) Release 09.11.2025

- ✨ Rechnungsvorlagen: Import von ZUGFeRD PDF oder XML möglich
- ✨ Integrierter Update-Mechanismus für zukünftige ElsterBooks-Versionen
- 🔧 Export Diagramme: Berücksichtigung der 10-Tage-Frist für wiederkehrende Zahlungen (identisch zu EÜR)
- 🔧 Transaktionen abrufen: Crash behoben bei Zuordnung und Löschen
- 🚀 Transaktionen: Daten-Löschen-Button hinzugefügt
- 🚀 Dialog „Belege öffnen“ beschleunigt (Initial-Ressourcen vorladen)

## [v0.2.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.2.0) Release 29.10.2025

- ✨ Bankanbindung über FinTS und automatische Transaktionszuordnung
- ✨ QR-Code für Rechnungen
- ✨ „Unvollständige Daten löschen“: Löscht Einnahmen, Ausgaben oder Dokumente, die nur Metadaten oder Anhänge enthalten
- ✨ Änderungsansicht im Commit-Dialog integriert („TortoiseGit Merge“-View)
- ✨ Update-Benachrichtigung hinzugefügt
- 🔧 Umsatzsteuer-ID-Format für alle bekannten Länder geprüft
- 🔧 Widget-Style zurückgesetzt (PyQt-Änderungen korrigiert)
- 🔧 Eingebettete XRechnungen in ZUGFeRD werden erkannt
- 🔧 Fälliger Zahlungsbetrag als optionaler Parameter behandelt
- 🔧 Gesamtbrutto statt Fälligkeitsbetrag bei E-Rechnungen importiert
- 🔧 Elektronische Adresse (BT-34, BT-49) schreiben.
- 🔧 Mengenangaben bei Artikeln korrekt importiert (Problem mit Exponentialschreibweise behoben)
- 🔧 Bankname-Label bei Rechnungen im erweiterten Modus korrigiert
- 🚀 Rechnungen direkt an Kontakte ausstellen (über Kontextmenü)
- 📚 Dokumentationshilfe für Export angepasst

## [v0.1.0](https://github.com/timounger/ElsterBooksHome/releases/tag/v0.1.0) Release 06.09.2025

- ✨ Initiale Testversion
