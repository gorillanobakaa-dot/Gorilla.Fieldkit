<!-- lang: ro, translated from GLOSSARY-PLAIN.md -->

# Glosar pe înțelesul tuturor: termeni din misiuni, cuvinte simple și termeni IT

În Fieldkit, multe denumiri vin din felul în care se lucrează într-o misiune. De exemplu, cine ia deciziile, ce se întâmplă când un post nu răspunde sau când un calculator e considerat „ars”. Pentru persoana care a creat Fieldkit, acești termeni sunt familiari. Aici găsești o explicație simplă pentru fiecare și termenul IT pe care l-ar căuta un programator.

Poți afla cum funcționează fiecare instrument cu `fieldkit explain TOOL`, de exemplu `fieldkit explain ship`.
Explicația se află în fișierul `fieldkit/desk/rationale/<tool>.yaml`.

| Termen din misiuni | Cuvinte simple | IT term |
|---|---|---|
| Lanț de comandă | Cine ia fiecare decizie și cine preia sarcina dacă lipsește cineva | Leader election, role hierarchy |
| Zero (coordonatorul) | Sesiunea care ține evidența tuturor sarcinilor și împarte lucrul | Coordinator, control plane |
| Un post care nu răspunde | Un calculator sau o sesiune nu mai răspunde. E posibil să nu mai funcționeze | Failed node, missed heartbeat |
| Verificarea prezenței și a legăturii | Ceri tuturor posturilor să răspundă ca să afli care mai funcționează | Health check, liveness probe |
| Preluarea comenzii | Alt post preia coordonarea dacă persoana sau sesiunea care o asigură nu mai e disponibilă | Failover |
| O perioadă stabilită la post | Păstrezi sarcina doar dacă anunți regulat că ești încă disponibil | Lease |
| Înlocuirea șefului care nu mai răspunde | După ce preia altcineva coordonarea, vechiul coordonator nu mai poate da comenzi | Fencing (fencing token, epoch) |
| Destule posturi sunt de acord | O decizie se aplică doar dacă o confirmă mai mult de jumătate dintre posturi | Quorum |
| Un calculator ars | Cineva ar fi putut prelua controlul calculatorului. De aceea, nu mai e sigur să te bazezi pe el | Compromised host, revoked trust |
| Anularea permisului | Faci ca o cheie furată sau dezvăluită să nu mai poată fi folosită | Key revocation, credential rotation |
| Ordine sigilate | Instrucțiunile sunt scrise din timp și se deschid doar când are loc un anumit eveniment | Pre-signed runbook, break-glass procedure |
| O țară care a căzut | Pierzi accesul la un furnizor întreg sau la o regiune întreagă dintr-odată | Regional outage, provider loss |
| Planul PACE | Ai patru căi de a lua legătura: cea obișnuită, una de rezervă, încă una dacă primele două nu merg și una pentru urgențe | Redundant channels, fallback paths |
| Cât se poate pierde | Cât din lucrul făcut recent îți poți permite să pierzi dacă ceva se strică | RPO (recovery point objective) |
| Cât durează repornirea | Cât timp îți poți permite să rămâi fără serviciu după o problemă | RTO (recovery time objective) |
| Cenzorul | Verifici ce urmează să trimiți ca să nu dezvălui informații confidențiale | Data loss prevention, secret scanning |
| Un singur punct de control pentru toate convoaiele | Toate schimbările trec prin același loc, unde sunt verificate la fel de fiecare dată | Gated CI pipeline, protected branch |
| Depozitul temporar | Ce ștergi rămâne o vreme într-un loc de unde îl poți recupera | Soft delete, recycle bin |
| Tava comandantului | Deciziile pe care le poate lua doar proprietarul așteaptă într-un singur loc. Restul lucrului continuă | Approval queue, human in the loop |
| O persoană care nu atrage atenția | Nu lași informații din care se poate afla cine a făcut lucrul | Anonymization, PII minimization |
| Orice legătură poate fi o cale de intrare | Orice cale de a trimite sau primi date poate fi folosită pentru un atac. Dacă o verificare eșuează, calea rămâne blocată | Attack surface, fail-closed design |
| Telefon de campanie între două posturi | O legătură privată între două calculatoare. Fiecare mesaj e semnat ca să poți verifica de unde vine | Authenticated point-to-point link (HMAC) |
| Raport de situație | Un rezumat scurt: de unde am pornit, ce am făcut, ce se întâmplă acum și ce a rămas | Status report |
| Două încercări nereușite | Dacă și a doua încercare eșuează, te oprești și lași sarcina pentru mai târziu | Retry limit, circuit breaker |

## Cum adaugi un termen

Adaugă un rând când explicația unui instrument sau alt document folosește un termen din misiuni care lipsește de aici. Explică-l în cuvinte simple. În ultima coloană, scrie exact termenul pe care l-ar căuta un programator.
