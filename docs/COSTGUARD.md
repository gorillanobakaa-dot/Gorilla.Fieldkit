# Cost guard: no cold wakes, a limit on money

## In plain words

Waking an AI session that has been quiet costs money before it does anything: it reads its whole history again. The
cost guard refuses the expensive wake-ups, gives the work to a fresh small job with a short note, and stops starting
jobs when you reach your daily or monthly limit.

- `fk wake-cost SESSION` shows what a wake would cost.
- `fk retire-session SESSION` writes its handover and retires it.
- `fk cap` shows what was spent. `fk cap 20 200` (typed by you) sets 20 dollars a day and 200 a month.

A new install starts at 10 dollars a day and 100 a month.

## GitHub mail

Fieldkit mutes the mail thread of each PR it queues. The mail for a failed run is an account setting that no program
may change for you: GitHub, Settings, Notifications, Actions, choose "Only notify for failed workflows" or switch
email off.

## For developers

Code: `fieldkit/lifecycle/costguard.py`; rules: `fieldkit/lifecycle/costguard.yaml`. Plan row G11.39.
Limits: dollar figures are list-price estimates; the brake guards `fieldkit task start` (every keeper, guard and
escalation job), not a session a person types in; only transcripts on this computer are measured.
