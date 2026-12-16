<!-- lang: it, translated from GLOSSARY-PLAIN.md -->

# Glossario in parole semplici: termini sul campo, spiegazioni e termini informatici

Molte espressioni di Fieldkit vengono dalle operazioni sul campo. Per esempio, chi prende le decisioni, cosa fare quando una postazione non risponde o quando un computer è considerato «bruciato». Chi ha creato Fieldkit conosce bene queste espressioni. Qui trovi una spiegazione semplice per ognuna e il termine informatico che cercherebbe chi scrive codice.

Per sapere come funziona uno strumento, usa `fieldkit explain TOOL`, per esempio `fieldkit explain ship`.
La spiegazione si trova nel file `fieldkit/desk/rationale/<tool>.yaml`.

| Termine sul campo | Parole semplici | IT term |
|---|---|---|
| Catena di comando | Chi decide cosa e chi prende il posto di chi manca | Leader election, role hierarchy |
| Zero (chi coordina) | La sessione che segue tutte le attività e distribuisce il lavoro | Coordinator, control plane |
| Una postazione che non risponde | Un computer o una sessione non risponde più. Può darsi che non funzioni più | Failed node, missed heartbeat |
| Appello e prova della radio | Chiedere a tutte le postazioni di rispondere per capire quali funzionano ancora | Health check, liveness probe |
| Cambio di comando | Un'altra postazione coordina il lavoro se quella che lo faceva non è più disponibile | Failover |
| Restare al proprio posto per un tempo stabilito | Mantieni l'incarico solo se continui a far sapere che sei disponibile | Lease |
| Sostituire un comandante che non risponde | Quando subentra una nuova guida, chi coordinava prima non può più dare ordini | Fencing (fencing token, epoch) |
| Abbastanza postazioni sono d'accordo | Una decisione vale solo se la conferma più della metà delle postazioni | Quorum |
| Un computer bruciato | Qualcuno potrebbe aver preso il controllo del computer. Per questo non ci si può più fidare | Compromised host, revoked trust |
| Annullare un lasciapassare | Fare in modo che una chiave rubata o resa pubblica non si possa più usare | Key revocation, credential rotation |
| Ordini sigillati | Le istruzioni si scrivono in anticipo e si aprono solo quando succede una cosa precisa | Pre-signed runbook, break-glass procedure |
| Un paese caduto | Si perde di colpo l'accesso a un intero fornitore o a un'intera regione | Regional outage, provider loss |
| Piano PACE | Ci sono quattro modi per comunicare: quello di solito usato, uno di riserva, un altro se i primi due non funzionano e uno per le emergenze | Redundant channels, fallback paths |
| Quanto si può perdere | Quanto lavoro recente puoi permetterti di perdere se qualcosa si guasta | RPO (recovery point objective) |
| Quanto tempo serve per ripartire | Quanto tempo puoi permetterti di restare senza servizio dopo un guasto | RTO (recovery time objective) |
| Il censore | Controllare quello che si sta per inviare per evitare che escano informazioni riservate | Data loss prevention, secret scanning |
| Un solo posto di controllo per tutti i convogli | Tutte le modifiche passano dallo stesso punto, dove vengono controllate allo stesso modo ogni volta | Gated CI pipeline, protected branch |
| Il deposito temporaneo | Quello che cancelli resta per un po' in un posto da cui puoi recuperarlo | Soft delete, recycle bin |
| La vaschetta del comandante | Le decisioni che spettano solo al proprietario aspettano tutte nello stesso posto. Il resto del lavoro continua | Approval queue, human in the loop |
| Una persona che non si fa notare | Non lasciare informazioni che permettano di capire chi ha fatto il lavoro | Anonymization, PII minimization |
| Ogni via di comunicazione è una porta | Chi attacca può usare qualsiasi via per inviare o ricevere dati. Se un controllo fallisce, quella via resta chiusa | Attack surface, fail-closed design |
| Telefono da campo tra due postazioni | Un collegamento privato tra due computer. Ogni messaggio è firmato per poter controllare da dove arriva | Authenticated point-to-point link (HMAC) |
| Rapporto sulla situazione | Un breve riassunto di come abbiamo iniziato, cosa abbiamo fatto, cosa succede ora e cosa resta da fare | Status report |
| Due tentativi falliti | Se anche il secondo tentativo fallisce, ti fermi e lasci il lavoro per un altro momento | Retry limit, circuit breaker |

## Come aggiungere un termine

Aggiungi una riga quando la spiegazione di uno strumento o un altro documento usa un termine sul campo che qui manca. Spiegalo con parole semplici. Nell'ultima colonna scrivi il termine esatto che cercherebbe chi scrive codice.
