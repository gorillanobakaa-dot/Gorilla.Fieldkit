# Come l'harness impara da un errore

## Percorso semplice

Pensa a un negozio con un quaderno vicino alla cassa. Quando qualcosa va storto, qualcuno lo annota. Poi si
risolve la causa, si appende un foglio al muro ("mai più") e si aggiunge un passo alla lista di apertura.

Fieldkit tiene quel quaderno per te, in secondo piano. Succedono quattro cose:

1. L'errore viene annotato.
2. Si corregge alla fonte, con un test che fallirebbe se l'errore tornasse.
3. Si aggiungono una regola e un passo della lista, che il prossimo aiutante legge prima di agire.
4. La prossima versione porta la correzione a ogni installazione.

Non è un modello che si addestra da solo: è un harness che conserva ciò che ha imparato, così non devi ricordarlo
né spiegarlo due volte.

Non ancora fatto: un errore lo nota ancora una persona o un allarme. Righe aperte: G19.544 e G19.548, passo 8.

## Percorso sviluppatore

`fieldkit lessons mistake` → correzione nel codice con test (`fieldkit mutate`) → regola in
`fieldkit/method/dont.yaml` → passo in `cookbook.yaml` → riga del piano → prossima release pubblica.
Conteggio: `fk learned --days N`. Al 2026-12-29, in 365 giorni: 593 regole, 436 passi, 63 controlli, 318 firme.
