# Git-Aktionen

## Commit

Erstellt eine Versionierung des aktuellen Datenstands.  
Beim Beenden des Programms wird gefragt, ob Änderungen committet werden sollen.  

Sie ermöglicht die Nachverfolgung von Änderungen und stellt sicher, dass frühere Zustände bei Bedarf wiederhergestellt werden können.

## Commit and Push

Erstellt eine Revision, falls es Änderungen gibt, und überträgt alle Revisionen zu einem Git-Repository auf einem Server, z. B. bei GitHub.  
Beim ersten Mal wird die Adresse des Repositorys abgefragt.

- Das Repository muss leer angelegt werden, also ohne README- oder Lizenz-Datei.
- Die Anmeldung öffnet sich in einem eigenen Fenster und bleibt in Windows gespeichert.
- Daten auf dem Server werden nie überschrieben.

!!! warning "Nur private Repositorys verwenden"
    Es werden alle Belege, Kontakte und Ihre persönlichen Daten übertragen.

## Pull

Holt neuere Daten vom Server und führt sie mit den Daten auf diesem Rechner zusammen.  
Eigene Änderungen werden vorher mit einem Commit gesichert.

Wurde dieselbe Datei hier und auf dem Server unterschiedlich geändert, wird nichts übernommen und die betroffenen Dateien werden angezeigt.  
Arbeiten Sie deshalb möglichst nur an einem Rechner gleichzeitig: vor der Arbeit **Pull**, danach **Commit and Push**.
