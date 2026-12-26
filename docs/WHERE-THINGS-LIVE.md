# Where things live

One page that says where each kind of plan, idea, hand-over and brief is kept, so nobody has to search for it. Paths are
relative to the repository root. `state/` and `_private/` are git-ignored: they exist on the machine that made them
and are not published.

## Find it

| You are looking for | Where it is | In git | How to read it |
|---|---|---|---|
| Where the harness is going | `docs/VISION.md` | yes | open it |
| What is left to do (the to-do list) | `docs/HARNESS-PLAN.md` | yes | `fieldkit plan next` says the next step |
| A suggestion made while a job runs | `state/ideas/` (`ideas.json` is the store, `TODO.Features.Plan.md` is its readable copy) | no | `fieldkit ideas list`, `fieldkit review` |
| What waits for the owner | the inbox | no | `fk inbox` (at your own terminal: a full-screen list, newest first; Enter reads, a approve, f forget, d done, Space mark, A approve all), `fieldkit review` (the same list and keys; page `state/REVIEW.md`), `fieldkit inbox --all` |
| What each session did | the Board, `state/coordination/PLAN.md` | no | one row per session, with its id |
| Where the last session stopped | `state/coordination/HANDOFF.md` | no | read it first in a new session |
| Briefs sent to jobs | `state/briefs/`, `state/tasks-briefs/`, `state/coordination/BRIEF-*.md` | no | one file per job |
| How work gets done, as tools | `docs/METHODS.md` | yes | the numbered methods |
| Lessons turned into tools | `docs/LESSONS.yaml` | yes | open it |
| Findings and measurements | `docs/findings/` | yes | one file per finding |
| Rules for agents | `rules/CORE.md`, `AGENTS.md`; the long version is `docs/AGENTS-REFERENCE.md` | yes | `CORE.md` first |
| What a release contains | `releases/notes/vX.Y.Z/` | yes | `page.md` is the page |
| Closed briefs and hand-overs | `state/archive/` | no | nothing reads from it; it is only history |

## Where a new thing goes

1. A task that must be done goes to `docs/HARNESS-PLAN.md`, as one row, on its own branch.
2. A new suggestion while a job or plan runs goes to `fieldkit ideas add TITLE --why W`. It is never added to the
   running plan; the owner decides at `fieldkit review`.
3. Something only the owner may decide goes to `fieldkit inbox add TITLE WHY [COMMAND]`.
4. What a session did goes to its Board row in `state/coordination/PLAN.md`; if work continues, to `HANDOFF.md`.
5. Do not start a new status, to-do or ideas file anywhere else. If a new kind of list is needed, add its row to the
   table above first, in the same change.
6. ONE SOURCE OF TRUTH (owner, 2026-12-14): every project has one master plan and one count. A list that a user or
   agent starts anywhere else (a Desktop copy, a brief's own to-do list, a second plan file) is merged into the master
   plan the same day and then recycled; a copy kept for reading is generated from the plan, never edited by hand.

### What the letters in a plan row id mean (P135: plain labels)

"G" is only the 7th stage letter of an old plan; it now holds every owner order since 2026-12-09. Read a row id
`G17.25` as "owner orders, batch 17, item 25". `P132` is "a plan item the owner accepted as an idea". Say the plain
label to the owner, never the code; the code is only for finding the row (`fk master row ID`). The generated copy
prints these words beside every id; the ids themselves stay (open PRs and jobs name them).

## A successor session (rotation)

At 50% of the session budget the hook says so once; at 90% the tool writes the hand-over, the successor's brief
(`state/rotate/briefs/SID.md`) and its numbered title `[TAG] #NN HH:MM job` (`state/rotate/counter.json`). The successor
is always a VISIBLE desktop session (`start_session`, initiation `user_asked`). The app allows that only in a turn
the owner's own message started; a turn started by another session's message is refused. Then run
`fieldkit rotate successor --brief F --title T --origin session`. It (1) writes the refusal to
`state/rotate/successors.jsonl`, the line the owner sees. Then it (2) sends Zero, the top-level session the owner
drives, a flash note asking it to start the session visibly. Only when Zero cannot be reached does it (3) start the
job headless on Sonnet, pinned. A silent headless or Haiku fallback is never allowed. The model router
(`fieldkit/lifecycle/routing.yaml`, `floor`) never puts a brief about tests, mutations, rules, hooks or the
lifecycle below Sonnet.

## Closing a job

Once a job's pull request is merged, its brief is history. Move it to `state/archive/`; never delete it. The code reads
only `PLAN.md` and `NET.yaml` from `state/coordination/`, so the dated hand-overs (`rotate-*.md`, `ZERO-HANDOVER-*`,
`COMMAND-POST-HANDOVER-*`) and the `BRIEF-*` files can be archived once their work is merged.

## Gorilla.Toolbox: a backup copy of tools (read, never change)

`~/Documents/Gorilla.Toolbox/` (on the owner's machines) holds copies of some Fieldkit tools and other Gorilla
tools, kept by the owner as a precaution while Fieldkit is overhauled. Any agent may READ them to compare or recover a
working version of a tool. Never edit, move, delete or "clean up" anything there; a fix goes into the tool's own source
(Fieldkit or its repository), and the owner refreshes the backup. On another machine the folder may not exist: skip it.
