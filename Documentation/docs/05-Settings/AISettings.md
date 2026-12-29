# KI-Einstellungen für intelligente Belegerfassung

In diesem Bereich konfigurieren Sie die Funktionen zur automatischen Belegerkennung und Datenextraktion.

## Verfügbare KI-Engines

- **Deaktiviert:** Keine KI-Unterstützung.
- **ChatGPT:** Nutzt die Online-API von OpenAI. Ein gültiger API-Key ist erforderlich.
- **Gemini:** Nutzt die Online-API von Google Gemini. Ein gültiger API-Key ist erforderlich.
- **Mistral:** Nutzt die Online-API von Mistral. Ein gültiger API-Key ist erforderlich.
- **Groq:** Nutzt die Online-API von Groq (sehr schnelle Inferenz, kostenloses Kontingent verfügbar). Ein gültiger API-Key ist erforderlich.
- **Ollama:** Arbeitet vollständig offline. Erfordert ausreichend Rechenleistung und Speicher.

## Modell

Hier geben Sie das jeweils verwendete Sprachmodell der ausgewählten KI-Engine an.

## API-Key

- Ein API-Key ist erforderlich, um die Online-Engine zu nutzen.
- Besuchen Sie die Plattform Ihrer gewählten KI-Engine:
  - ChatGPT: [https://platform.openai.com/account/api-keys](https://platform.openai.com/account/api-keys)
  - Gemini: [https://aistudio.google.com/api-keys](https://aistudio.google.com/api-keys)
  - Mistral: [https://console.mistral.ai/](https://console.mistral.ai/)
  - Groq: [https://console.groq.com/keys](https://console.groq.com/keys)
- Melden Sie sich an oder erstellen Sie ein Konto.
- Generieren Sie einen neuen API-Key und kopieren Sie ihn in das entsprechende Feld in den KI-Einstellungen.

### API-Key für Groq generieren

1. Öffnen Sie [https://console.groq.com/keys](https://console.groq.com/keys) und melden Sie sich an (Google-/GitHub-Konto oder E-Mail).
2. Klicken Sie auf **Create API Key**.
3. Vergeben Sie einen Namen (z. B. `ElsterBooks`) und bestätigen Sie.
4. Kopieren Sie den angezeigten Schlüssel (beginnt mit `gsk_...`) **sofort** – er wird nur einmal angezeigt.
5. Fügen Sie den Schlüssel in das Feld **API-Key** der KI-Einstellungen ein und wählen Sie als Engine **Groq**.

### Kostenlose Kontingente (Free-Tier)

Mehrere Anbieter bieten ein kostenloses Kontingent mit Nutzungslimits, das für die Belegerkennung in der Regel ausreicht:

- **Groq:** Free-Tier ohne Kreditkarte, großzügige Limits.
- **Mistral:** Free-Tier („Experiment") ohne Kreditkarte.
- **Gemini:** Free-Tier ohne Kreditkarte (nur Flash-/Flash-Lite-Modelle).
- **ChatGPT (OpenAI):** Kein dauerhaftes Free-Tier – es ist ein aufgeladenes Guthaben erforderlich.
- **Ollama:** Vollständig kostenlos, da lokal ausgeführt.

> ⚠️ **Hinweis:** Free-Tier-Konditionen und Limits ändern sich häufig. Prüfen Sie die aktuellen Angaben auf der Plattform des jeweiligen Anbieters.
>
> 🔒 **Datenschutz-Hinweis:** ChatGPT, Gemini und Groq sind US-Anbieter; Belegtexte können in Drittländer (z. B. USA) übertragen werden. Im **kostenlosen** Gemini-Tier darf Google die Eingaben zudem zum Modelltraining verwenden. Für datenschutzsensible Belege eignen sich daher **Ollama** (vollständig offline) oder **Mistral** (EU-Anbieter) besser.

## Speicherung der Einstellungen

Alle KI-Einstellungen und Zugangsdaten werden verschlüsselt in der **Windows-Registrierung** des aktuellen Benutzers gespeichert.
