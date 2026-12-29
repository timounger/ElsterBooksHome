# Einstellungen

## Persönliche Daten

Über den Button `Persönliche Daten ändern` können Sie die Daten Ihres Unternehmens bearbeiten.

Felder, die mit (BT-xx) gekennzeichnet sind, entsprechen den E-Rechnungsfeldern nach EN 16931 und werden beim Erstellen einer E-Rechnung automatisch verwendet.

## Buchhaltung

In diesem Bereich legen Sie fest, wie Ihr Unternehmen steuerlich eingeordnet ist.
Die Angaben sind erforderlich, um die Steuerdokumente EÜR, UStVA und USt-Erklärung korrekt zu berechnen.

Steuersätze werden mit Leerzeichen getrennt eingegeben, z. B. `19 7 0`. Der erste Steuersatz gilt für neue Artikel und Rechnungen.

## Standardwerte

Über die Standardwerte können bestimmte Felder automatisch mit vordefinierten Werten gefüllt werden.

`Bezahlt` und `Bar bezahlt` gelten für alle neuen Belege:

- `Bezahlt` angehakt: Neue Belege sind als bezahlt markiert, als Zahlungsdatum wird das Rechnungsdatum vorgeschlagen.
- `Bezahlt` nicht angehakt: Neue Belege sind offen. Beim Anhaken im Beleg wird das heutige Datum vorgeschlagen.

Steht in der erkannten Rechnung schon ein Zahlungsdatum, wird dieses übernommen.

Für neue Rechnungen wird die `Rechnungsnummer` nach einem Muster vorgeschlagen. Bleibt das Feld leer, gibt es keinen Vorschlag.

- `{YYYY}`, `{YY}`, `{Y}`, `{MM}` und `{DD}` werden durch das Rechnungsdatum ersetzt.
- `{SEQ}` ist der fortlaufende Zähler und muss enthalten sein.
- `{SEQ:yearly:3}` ist ein dreistelliger Zähler, der jedes Jahr neu beginnt. Möglich sind auch `monthly`, `daily` und `none`.

Beispiel: `RE-{YYYY}-{SEQ:yearly:3}` ergibt `RE-2026-001`. Das Ergebnis wird beim Eintippen neben dem Feld angezeigt.

## E-Mail-Vorlagen

Sie können individuelle E-Mail-Vorlagen erstellen.

Verfügbare Platzhalter werden im Format `[%tag_name%]` eingefügt:

- Der Tagname entspricht genau dem Feldnamen der zugehörigen JSON-Datei.
- Beim Versand werden die Tags automatisch mit den entsprechenden Daten ersetzt.

## KI-Einstellungen für intelligente Belegerfassung

Hier konfigurieren Sie die Funktionen zur automatischen Datenerkennung. Für die Online-Engines ist jeweils ein API-Key erforderlich, den Sie auf der Plattform des Anbieters erstellen:

- **ChatGPT** – Standard-Modell `gpt-6-luna` – API-Key: [platform.openai.com/account/api-keys](https://platform.openai.com/account/api-keys)
- **Gemini** – Standard-Modell `gemini-flash-lite-latest` – API-Key: [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)
- **Mistral** – Standard-Modell `mistral-small-latest` – API-Key: [console.mistral.ai](https://console.mistral.ai/)
- **Groq** – Standard-Modell `openai/gpt-oss-120b` – API-Key: [console.groq.com/keys](https://console.groq.com/keys)
- **Ollama** (lokale KI) – kein Key nötig, läuft offline

**Groq**, **Mistral** und **Gemini** bieten ein kostenloses Kontingent (Free-Tier) ohne Kreditkarte; **ChatGPT** erfordert ein aufgeladenes Guthaben.
**Ollama** funktioniert vollständig offline, erfordert jedoch ausreichende Hardwareleistung.
Im Feld `Modell` können Sie das Standard-Modell durch ein anderes Modell des Anbieters ersetzen.

Die KI-Einstellungen und Zugangsdaten werden verschlüsselt in der Windows-Registrierung des aktuellen Benutzers gespeichert.

Hinweis zum Datenschutz: ChatGPT, Gemini und Groq sind US-Anbieter; für datenschutzsensible Belege eignen sich Ollama (offline) oder Mistral (EU-Anbieter) besser.

## Logo

Für Rechnungen und Exportdokumente kann ein Firmenlogo hinterlegt werden.

Bitte beachten:

- Das Logo wird nicht automatisch skaliert.
- Wählen Sie daher ein Bild in einer ausreichend kleinen Auflösung, z. B. 150x50 Pixel
