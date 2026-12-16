# Plain-language glossary: field terms, plain words, IT terms

Fieldkit's reasoning often starts from field operations: a chain of command, a post that does not answer, a
machine that gets "burned". Those words make sense to the person who designed the harness, but not always to a
reader. This page translates each one twice: into plain words, and into the IT term a developer would search for.

Also in: [Deutsch](GLOSSARY-PLAIN.de.md), [Română](GLOSSARY-PLAIN.ro.md), [Español](GLOSSARY-PLAIN.es.md), [Italiano](GLOSSARY-PLAIN.it.md), [Português](GLOSSARY-PLAIN.pt.md), [Français](GLOSSARY-PLAIN.fr.md).

Each tool's own explanation is one command away: `fieldkit explain TOOL` (for example `fieldkit explain ship`).
The explanation lives in the tool's rationale file, `fieldkit/desk/rationale/<tool>.yaml`.

| Field term | Plain words | IT term |
|---|---|---|
| Chain of command | Who decides what, and who takes over when someone is missing | Leader election, role hierarchy |
| Zero (the coordinator) | The one session that keeps track of every job and hands work out | Coordinator, control plane |
| A post that does not answer | A computer or session that has gone quiet and may be dead | Failed node, missed heartbeat |
| Roll call, comms check | Asking every station to answer, to find out who is alive | Health check, liveness probe |
| Taking command (succession) | Another station takes over when the coordinator is gone | Failover |
| Holding the post for a set time | You keep the job only while you keep checking in | Lease |
| Removing a commander who lost contact | Making sure the old coordinator cannot act after a new one takes over | Fencing (fencing token, epoch) |
| Enough stations agree | A decision counts only when most stations confirm it | Quorum |
| A burned machine | A computer that may be in an attacker's hands, so it is trusted no more | Compromised host, revoked trust |
| Revoking a pass | Making a stolen or leaked key useless | Key revocation, credential rotation |
| Sealed orders | Instructions written in advance and opened only when a set event happens | Pre-signed runbook, break-glass procedure |
| A fallen country | Losing a whole provider or region at once, not just one machine | Regional outage, provider loss |
| PACE plan | A primary way to talk, then an alternate, a contingency and an emergency one | Redundant channels, fallback paths |
| How much may be lost | How much recent work you can afford to lose after a failure | RPO (recovery point objective) |
| How long until back up | How long you can afford to be down after a failure | RTO (recovery time objective) |
| The censor | Reading what goes out before it leaves, so it gives nothing away | Data loss prevention, secret scanning |
| One checkpoint for every convoy | All changes leave through one gate with the same checks every time | Gated CI pipeline, protected branch |
| The holding store | Nothing is destroyed on the spot; it can be signed back out | Soft delete, recycle bin |
| The commander's tray | Decisions only the owner may take wait in one place; the rest carries on | Approval queue, human in the loop |
| Grey man | Leaving nothing that identifies the person behind the work | Anonymization, PII minimization |
| Every channel is a door | Any way in or out can be used against you, so each one fails closed | Attack surface, fail-closed design |
| Field telephone between two posts | A private line between two computers where every message is signed | Authenticated point-to-point link (HMAC) |
| Sitrep | A short report: where we started, what was done, what is going on, what is left | Status report |
| Two strikes | After a second failed attempt, stop and park the job instead of trying again | Retry limit, circuit breaker |

## Adding a term

Add a row when a rationale or a document uses a field term that is not here yet. Keep the plain words free of
jargon, and put the exact IT term a developer would search for in the last column.
