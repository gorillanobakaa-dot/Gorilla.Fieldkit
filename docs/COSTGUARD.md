# Cost guard: no cold wakes, an optional limit on money

## In plain words

Waking an AI session that has been quiet costs money before it does anything: it reads its whole history again. The
cost guard refuses the expensive wake-ups, gives the work to a fresh small job with a short note. You may also set a
daily and monthly money limit; none is set unless you set one.

- `fk wake-cost SESSION` shows what a wake would cost.
- `fk retire-session SESSION` writes its handover and retires it.
- `fk cap` shows what was spent. `fk cap 20 200` (typed by you) sets 20 dollars a day and 200 a month; `fk cap 0 0` removes it.

## For developers

Code: `fieldkit/lifecycle/costguard.py`; rules: `fieldkit/lifecycle/costguard.yaml`. Plan row G11.40.
Limits: dollar figures are list-price estimates; a set cap guards `fieldkit task start` (every keeper, guard and
escalation job), not a session a person types in; only transcripts on this computer are measured.
