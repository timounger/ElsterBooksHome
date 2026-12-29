# Bankverbindung

## Transaktionen abrufen

Mit dieser Funktion können Sie eine sichere Verbindung zu Ihrem Bankkonto herstellen und Ihre Transaktionen abrufen.

??? info "Sicherheitshinweis"
    Benutzername und PIN werden **verschlüsselt** in der Windows-Registrierung Ihres Benutzerkontos gespeichert.

Beim Abruf der Transaktionen ist das gewählte TAN-Verfahren zu verwenden.  
Folgen Sie stets den Anweisungen Ihres Bankensystems.

??? warning "Gefahr: Sperrung des TAN-Verfahrens"
    Mehrfach gestartete, aber nicht abgeschlossene TAN-Vorgänge können zur Sperrung des Sicherheitsverfahrens führen.

Nach erfolgreichem Abruf können offene Zahlungen automatisch zugeordnet werden:

- **Einnahmen:** Betrag und Rechnungsnummer im Verwendungszweck müssen passen.  
- **Ausgaben:** Der Betrag muss passen und zusätzlich entweder die Rechnungsnummer oder der Handelspartner mit einer Zahlung bis 60 Tage nach dem Rechnungsdatum.  
- **Unsichere Zuordnungen:** Passt bei einer Ausgabe nur der Betrag, zeigt ElsterBooks die mögliche Zahlung an. Sie entscheiden, ob sie dazugehört.
