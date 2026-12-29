# Sicherheitsrichtlinie / Security Policy

Vielen Dank, dass du zur Sicherheit von **ElsterBooks** beiträgst. Diese Richtlinie
beschreibt, wie Schwachstellen gemeldet werden (Coordinated Vulnerability
Disclosure, CVD).

## Unterstützte Versionen

Sicherheitsupdates werden für die jeweils aktuelle Release-Version bereitgestellt.

| Version           | Unterstützt                                       |
| ----------------- | ------------------------------------------------- |
| Aktuelles Release | ✅                                                |
| Ältere Versionen  | ❌ (bitte auf das aktuelle Release aktualisieren) |

_English: Please report vulnerabilities privately via the link below, in German or English. Do not open a public issue._

## Schwachstelle melden

Bitte melde Sicherheitslücken **vertraulich** und **nicht** über öffentliche
[Issues](https://github.com/timounger/ElsterBooksHome/issues):

- [Schwachstelle vertraulich melden](https://github.com/timounger/ElsterBooksHome/security/advisories/new)
  (GitHub-Konto erforderlich; alternativ über den Reiter _Security_ → _Report a vulnerability_)

Bitte gib nach Möglichkeit an:

- betroffene Version (siehe `Hilfe → Über ElsterBooks`),
- Beschreibung und mögliche Auswirkung,
- Schritte zur Reproduktion,
- ggf. betroffene Funktion (z. B. KI-Belegerkennung, FinTS-Banking).

Bitte schicke keine echten Belege, Zugangsdaten oder API-Schlüssel mit. Prüfe auch
Logdateien (`app_log.log`) und Bildschirmfotos vorher auf persönliche Daten.

## Was du erwarten kannst

- **Eingangsbestätigung:** innerhalb von 72 Stunden.
- **Erst-Triage / Schweregradeinstufung (CVSS):** innerhalb von 7 Tagen.
- **Behebung:** kritisch/hoch möglichst innerhalb von 30 Tagen, andernfalls mit
  dem nächsten regulären Release.
- **Veröffentlichung:** nach Bereitstellung eines Fixes als Security Advisory
  (auf Wunsch mit Namensnennung des Melders).

Wir verfolgen keine rechtlichen Schritte gegen Personen, die im Rahmen dieser
Richtlinie gutgläubig Sicherheitsforschung betreiben und Schwachstellen
verantwortungsvoll offenlegen.

## Geltungsbereich

Diese Richtlinie gilt für das Produkt ElsterBooks und dessen offizielle
Auslieferung über die
[Release-Seite](https://github.com/timounger/ElsterBooksHome/releases).
