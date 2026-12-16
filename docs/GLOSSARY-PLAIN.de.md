<!-- lang: de, translated from GLOSSARY-PLAIN.md -->

# Glossar in einfacher Sprache: Begriffe aus dem Einsatz, einfache Wörter und IT-Begriffe

Bei Fieldkit kommen viele Begriffe aus dem Einsatz. Es geht etwa darum, wer das Sagen hat, um einen Posten, der sich nicht meldet, oder um einen Rechner, der als „verbrannt“ gilt. Für die Person, die Fieldkit entwickelt hat, sind diese Begriffe vertraut. Hier steht zu jedem Begriff eine Erklärung in einfachen Worten und der IT-Begriff, nach dem Entwickler suchen würden.

Mit `fieldkit explain TOOL` kannst du dir jedes Werkzeug erklären lassen, zum Beispiel mit `fieldkit explain ship`.
Die Erklärung steht in der Datei `fieldkit/desk/rationale/<tool>.yaml`.

| Begriff aus dem Einsatz | Einfache Wörter | IT term |
|---|---|---|
| Befehlskette | Wer was entscheidet und wer übernimmt, wenn jemand fehlt | Leader election, role hierarchy |
| Zero (die Leitung) | Die Sitzung, die alle Aufgaben im Blick behält und die Arbeit verteilt | Coordinator, control plane |
| Ein Posten meldet sich nicht | Ein Computer oder eine Sitzung antwortet nicht mehr und ist vielleicht ausgefallen | Failed node, missed heartbeat |
| Antreten und Funk prüfen | Alle Stellen sollen sich melden, damit klar ist, welche noch erreichbar sind | Health check, liveness probe |
| Die Leitung übernehmen (Nachfolge) | Eine andere Stelle übernimmt, wenn die bisherige Leitung ausfällt | Failover |
| Einen Posten für eine feste Zeit besetzen | Du behältst die Aufgabe nur, solange du dich regelmäßig meldest | Lease |
| Eine Leitung ablösen, die sich nicht mehr meldet | Sobald die neue Leitung übernimmt, kann die alte nichts mehr tun | Fencing (fencing token, epoch) |
| Genug Stellen stimmen zu | Eine Entscheidung gilt erst, wenn mehr als die Hälfte der Stellen zustimmt | Quorum |
| Ein verbrannter Rechner | Jemand könnte den Computer übernommen haben. Deshalb kann man ihm nicht mehr vertrauen | Compromised host, revoked trust |
| Einen Ausweis sperren | Einen gestohlenen oder offengelegten Schlüssel unbrauchbar machen | Key revocation, credential rotation |
| Versiegelte Anweisungen | Die Anweisungen stehen vorher fest. Man öffnet sie erst, wenn ein bestimmtes Ereignis eintritt | Pre-signed runbook, break-glass procedure |
| Ein gefallenes Land | Ein ganzer Anbieter oder eine ganze Region fällt auf einmal aus | Regional outage, provider loss |
| PACE-Plan | Es gibt vier Wege, sich zu melden: den üblichen Weg, einen Ersatz, eine weitere Möglichkeit, falls beides ausfällt, und einen Weg für den Notfall | Redundant channels, fallback paths |
| Wie viel verloren gehen darf | Wie viel von der letzten Arbeit bei einem Ausfall verloren gehen darf | RPO (recovery point objective) |
| Wie lange der Ausfall dauern darf | Wie lange der Betrieb nach einem Ausfall höchstens unterbrochen sein darf | RTO (recovery time objective) |
| Die Kontrollstelle | Alles vor dem Verschicken lesen, damit keine vertraulichen Informationen herausgegeben werden | Data loss prevention, secret scanning |
| Ein Kontrollpunkt für alle Transporte | Alle Änderungen gehen durch dieselbe Stelle. Dort werden sie jedes Mal gleich geprüft | Gated CI pipeline, protected branch |
| Das Zwischenlager | Gelöschte Dinge bleiben zuerst in einem Zwischenlager und lassen sich zurückholen | Soft delete, recycle bin |
| Das Ablagefach der Leitung | Entscheidungen, die nur der Besitzer treffen darf, warten an einer Stelle. Die übrige Arbeit geht weiter | Approval queue, human in the loop |
| Eine unauffällige Person | Keine Angaben hinterlassen, an denen man die Person hinter der Arbeit erkennen kann | Anonymization, PII minimization |
| Jede Verbindung ist eine Tür | Über jede Verbindung kann jemand angreifen. Wenn die Prüfung fehlschlägt, bleibt die Verbindung gesperrt | Attack surface, fail-closed design |
| Feldtelefon zwischen zwei Posten | Eine private Verbindung zwischen zwei Computern. Jede Nachricht ist unterschrieben, damit man prüfen kann, woher sie kommt | Authenticated point-to-point link (HMAC) |
| Lagebericht | Ein kurzer Überblick: So fing es an, das ist fertig, das passiert gerade und das fehlt noch | Status report |
| Zwei Fehlversuche | Wenn es auch beim zweiten Mal nicht klappt, hör auf und leg die Aufgabe zur Seite | Retry limit, circuit breaker |

## Einen Begriff hinzufügen

Füge eine Zeile hinzu, wenn eine Erklärung zu einem Werkzeug oder ein anderes Dokument einen neuen Begriff aus dem Einsatz verwendet. Erkläre ihn ohne Fachsprache. Schreib den genauen IT-Begriff in die letzte Spalte, damit Entwickler ihn finden können.
