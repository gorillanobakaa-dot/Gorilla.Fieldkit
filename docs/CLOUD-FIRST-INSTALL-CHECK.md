# Cloud session = a new user's first install (P133)

**Result wanted:** one cloud session, started on a Saturday before the weekly reset and only if tokens are left,
proves whether Fieldkit's hooks, loops and cost brakes reach a fresh machine. Not for production work until it passes.

Owner, 2026-12-15. A cloud session is the closest copy of a new user's first install: nothing of ours is there yet.

## Check first (in this order, stop at the first NO)

1. **Cost against quota.** Run `fk gh limits` and `fieldkit models menu`: is one cloud session cheaper than the tokens
   left in the plan this week? If not, skip this Saturday and say so in the sitrep.
2. **What `.claude` project settings carry.** This repository has no `.claude/settings.json`; hooks live in the
   user's own settings. Write down which hooks a fresh clone gets (none today) and which it would need.
3. **Setup script.** Does one command install Fieldkit in the cloud box (`pip install` of the release, then
   `fieldkit doctor`)? Write the exact command that worked.

## Then run one session and record

| Question | Pass looks like |
|---|---|
| Do hooks run? | the check-in and rotate hooks print their line |
| Do loops run? | a keeper tick is journalled |
| Do cost brakes run? | the spend guard refuses a premium model without a signed ladder |

Report the result as a checked file (`fieldkit sitrep check FILE`). A NO on any row becomes a plan row, fixed unasked.
