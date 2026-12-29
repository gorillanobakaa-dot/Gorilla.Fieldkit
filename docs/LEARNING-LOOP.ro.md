# Cum învață harness-ul dintr-o greșeală

## Calea simplă

Gândește-te la un magazin cu un caiet lângă casă. Când ceva merge prost, cineva notează. Apoi se repară cauza, se
lipește un bilet pe perete („niciodată din nou”) și se adaugă un pas în lista de deschidere.

Fieldkit ține acel caiet pentru tine, în fundal. Se întâmplă patru lucruri:

1. Greșeala este notată.
2. Se repară la sursă, cu un test care ar eșua dacă greșeala ar reveni.
3. Se adaugă o regulă și un pas în listă, pe care următorul ajutor le citește înainte să acționeze.
4. Următoarea versiune duce reparația la fiecare instalare.

Nu este un model care se antrenează singur: este un harness care păstrează ce a învățat, ca să nu trebuiască să
ții minte sau să explici de două ori.

Încă nefăcut: o greșeală este încă observată de o persoană sau de o alarmă. Rânduri deschise: G19.544 și G19.548, pasul 8.

## Calea pentru dezvoltatori

`fieldkit lessons mistake` → reparație în cod cu test (`fieldkit mutate`) → regulă în
`fieldkit/method/dont.yaml` → pas în `cookbook.yaml` → rând în plan → următoarea versiune publică.
Numărare: `fk learned --days N`. La 2026-12-29, în 365 de zile: 593 reguli, 436 pași, 63 porți, 318 semnături.
