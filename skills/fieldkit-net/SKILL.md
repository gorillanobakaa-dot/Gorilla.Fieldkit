---
name: fieldkit-net
description: "The agent net with fieldkit zero: who is Zero and 2IC, establish or hand over, roll call, comms check, orders, ack messages, net log. Use for \"zero\", \"roll call\", \"comms check\", \"who is doing what\", \"X is done\", a GROUND CLAIM refusal, or at session start."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) on Windows, Linux, macOS. Works offline; the only network is the paired cable peer through fieldkit peers link."
---

# fieldkit zero - the agent net

The owner is a former soldier and speaks radio procedure. Read the words as below; never ask what they mean.

| The owner says | It means | Run |
|---|---|---|
| "has Zero been established?", "zero?", "net?" | is there a net control station, and who | `fieldkit zero` |
| "establish Zero", "you are Zero", "open the net" | this session becomes net control | `fieldkit zero open --name "command post" [--2ic STATION]` |
| "roll call", "who is out there" | every station reports (the owner says "comms check" for this) | `fieldkit zero rollcall --wait 10` |
| "sitrep", "sit rep", "SITREP" (owner, 2026-10-31) | NOT the roll call: the owner wants four answers - where we started, what we have done, what is going on now, what is left. Write them with the fieldkit-sitrep skill (`fieldkit sitrep template`, `check`, `render --md`); read the running jobs first (`fieldkit task status`) | `fieldkit sitrep template` |
| "comms check", "radio check", "is everyone alive" (owner, 2026-10-31: "it will forever be comms check") | BOTH: liveness of every station and the cable, then the roll call (every station reports) | `fieldkit zero check`, then `fieldkit zero rollcall --wait 10` |
| "time sync", "check the clocks" | clocks of this computer and the cable peer | `fieldkit zero time` |
| "hand over Zero", "X is Zero now" | change of Zero, epoch +1 | `fieldkit zero handover --to STATION` |
| "2IC", "second in command", "who is 2IC" | the standby station that assumes Zero when Zero is MISSING (proven dead) | `--2ic STATION` / `handover --assume` |

`fieldkit net VERB` is the same command (`fieldkit net route|compare|kind|...` stay the network tool).

## Military -> IT

Zero = net control station = coordinator / leader / primary. 2IC (second in command) = standby / deputy for
failover. Station / outstation = a worker session. Epoch = fencing token: +1 on each change of Zero; an older epoch is
refused, so two Zeros never act (split-brain refused). Comms check = heartbeat; each check-in renews a lease (TTL =
2 x interval). SILENT = lease expired once (PLAN.md Board), MISSING = twice (`fieldkit inbox`). Net log = append-only,
hash-chained audit log (`state/coordination/net-log.jsonl`), signed with the cable key when there is one. Ack =
delivery receipt; unacked messages are retried, then listed (store-and-forward). Net discipline = 6 messages a minute
a station + quiet hours; FLASH = sent at once.

## Every station

- A Claude Code session is checked in by the room hook at every prompt and tool call; it sees its traffic there.
- `fieldkit zero hooks codex`, `fieldkit zero hooks gemini`, and `fieldkit zero hooks antigravity` report configuration
  and live hook check-ins. Add `--apply` at the CLI to install the named hook beside existing hooks. In Codex, review the
  new hook in the native hook UI. A new session checks in at the first hook, then receives pending messages as it works.
- Without a running hook, check in with `fieldkit zero checkin`. Use `--as AGENT:NAME` if the client supplies no
  session identity. Address replies to the station named on the received message.
- Answering a roll call (all six fields, one plain line each, `-` for none):

```
fieldkit zero checkin --ref R-xxxxxxxx --job "what you do" --state WORKING|BLOCKED|WAITING|DONE|IDLE \
  --branch "feat/x, PR #n" --waiting "who or what" --not-verified "what is not checked" --shared "shared ground touched"
```
- Leaving the net: `fieldkit zero checkin --off`.
- The ear (P28 A): `fieldkit peers link relay listen --as STATION --follow`, started with the Monitor tool (each line
  wakes the session); background Bash only as a fallback (it wakes only when the command ends).

## Zero

- Idle is not dead (owner, 2026-12-11). A Zero whose lease lapsed while its process runs, or whose process cannot be
  read, is IDLE: nobody takes the seat. MISSING needs proof: its process is gone or its session is archived. Only the
  named 2IC then assumes; with no 2IC the hook files one `net` ledger item and the owner moves the seat
  (`fieldkit zero depose`). Never "fix" an IDLE Zero by taking over: send it a message; the hook wakes it once when
  traffic waits 15 minutes. Name a 2IC: `fieldkit zero open --2ic STATION`.

- `fieldkit zero rollcall --wait 10`: ANSWERED / PENDING / LATE / MISSING per station, plus UNREGISTERED sessions found
  from their transcripts and OpenCode register, and NO STATION for a cable peer nobody answered from. An idle Claude
  Desktop session runs no hook: nudge it with your own send_message tool (the line names its local_ id).
- Two sessions on one computer: `fk send SESSION "TEXT"`. The receiver's hook shows it at its next tool call, inside
  the running turn. The app's own message box waits until that turn ends (30 minutes and more, 2026-12-23): use it only
  to wake a session that is idle.
- Zero is told by the hook, once per change, which stations went SILENT or MISSING.
- Rotating Zero: `fieldkit rotate handover` writes the relief's first command into the brief
  (`fieldkit zero handover --take`).
- Archiving Zero (moved here from every agent's rules file, owner 2026-10-31): Zero archives only into a new Zero:
  hand the seat over (`fieldkit zero handover --to ST`, or `fieldkit rotate handover` and the relief's `--take`), wait
  until the new Zero is UP, write state/coordination/HANDOFF.md, and `fieldkit zero retire` must exit 0 (the tool
  router refuses the archive until it does). A Zero that opens a PR turns the app's auto-archive off for it
  (`set_monitor auto_archive_on_close false`): the app archives on merge, where no hook sees it (2026-10-30 17:17).
- WAKE (P28 A, owner 2026-11-16): the ear supervisor (`fieldkit peers link relay wake`, run by every `--follow` ear
  and the hog 5-minute watch, no model) writes `WAKE <session id> <note id>` to Zero for each note older than 20 s
  that a deaf station has not read. Zero relays it at once with send_message to that session id: "note <id> waits
  for you on the net; run your ear". No reply or question first. `zero check` and `hog check` count deaf stations
  with a waiting note as WARN.
- Idle sessions eat RAM and CPU: Zero runs `fieldkit sessions sweep` on every watchdog wake and archives what it lists.
- `fieldkit zero schedule --apply` once per computer: the comms check every 15 minutes with nobody awake (revives the
  cable through `fieldkit peers link heal --revive`, retries unacked messages, writes the Board row).

## Command: orders, ground, drift, idle

| The owner says | It means | Run |
|---|---|---|
| "give X its orders", "X works on Y", "task X" | Zero gives a station its order: objective, ground (folders), what done looks like | `fieldkit zero task STATION --objective ".." --area PATH[,PATH] --done ".."` |
| "who is doing what", "orders" | every order with its sitrep, quiet minutes, idle query | `fieldkit zero orders` |
| "X is done", "free X's ground" | Zero closes the order | `fieldkit zero release STATION [--finished]` |

- Ground is a folder (give each station its own worktree: a worktree is a branch). Two live orders never overlap.
- A write (Edit / Write / MultiEdit / NotebookEdit, or git commit / reset / checkout / stash / merge / rebase ...) on
  ground another station holds, or on shared ground outside your own order, is REFUSED by the PreToolUse hook. Never
  work around it: `fieldkit zero send --to ZERO "need X"` and carry on inside your own ground. PLAN.md, temp,
  scratchpads, memory and notes are always free.
- The scheduled comms check flags DRIFT (changes outside the ground; WORKING with nothing moving for 45 min), asks an
  IDLE station once "why idle, what is blocking you" (answer with `fieldkit zero checkin` and the six fields), lists
  DONE stations whose session ended with no open PR for archiving, and wakes Zero with ONE message per NEW finding.
  Zero proven dead: an inbox item names the 2IC (`handover --assume`); an IDLE Zero is sent the finding. A quiet net sends nothing.
- Rotating with an order: `fieldkit rotate handover` writes the relief's first command into the brief:
  `fieldkit zero checkin --relieve OLD_STATION` (order and ground move to the relief).
- `fieldkit zero doctor` says whether the hook's matcher covers edits; the settings file is the owner's.

- A station needs its own ear: `fieldkit peers link relay listen --as STATION` as a background command. The comms
  check shows a station without one as DEAF.

Exit codes: 0 OK, 1 WARN, 2 ALARM, 3 no net, 4 REFUSED. Never edit NET.yaml or the net log by hand: `fieldkit zero log
--verify` finds a changed line.

Zero never sits idle: `fieldkit keeper status` shows the timer and its last actions; the Stop hook warns when Zero ends a turn with jobs in flight and no keeper timer.

## The chain of command (long unattended runs)

worker -> coordinator -> site Zero -> global Zero -> owner (inbox only, read once a day). A question goes up one
level; do not wait for the answer. When no answer comes, the program picks the level: with Zero silent and no 2IC named, the live station that has lived longest acts (`fieldkit zero check` names it). The levels are data in `rules/chain_of_command.yaml`.

```
fk zero chain                                    # who is above this session
fk zero escalate "one line"                      # send it one level up
fk zero escalate "why" --hardline "COMMAND"      # at the top only: the owner's inbox
```

## Zero is permanent: compact, never rotate

The seat holder is never told to rotate or hand over; `fieldkit rotate check` says COMPACT. What it must keep is the
anchor (`state/zero/ANCHOR.md`), put back around every compaction:

```
fieldkit zero anchor show
fieldkit zero anchor add plan|order|decision|succession "TEXT"
fieldkit zero anchor job SESSION --brief "TEXT" --branch B --pr N --state open
fieldkit zero anchor check --sitrep REPORT.md      # exit 3: an open job the report leaves out
```

Record every job as it is delegated and close it with `--state done`. Once per computer:
`python -m fieldkit.autopilot.room doctor --apply` wires the PreCompact and SessionStart hooks.

## The live net: the Gorilla Portable Network Hub (I-54/I-55)

`fieldkit hub start` opens the Hub with no radio (this computer, plus `--cable ADDR` for the second laptop); the window shows `#main`, private chats and who is on, with ZERO operating. Agents join and talk with `fk hub`:

```
fieldkit hub join                      # sign in as your station (members.key, HMAC); prints the last lines
fieldkit hub say "SITREP done 3"       # one short line to #main; --to @NAME for a private line
fieldkit hub read --wait 25            # the lines after your cursor, within your line limit
fieldkit hub who | check | answer      # who is on; ZERO calls a comms check; members answer
```

`fieldkit zero send` is bridged: with the Hub up, the message goes on the Hub (Zero to a station as a private line, `*` to `#main`) and nobody is woken; the reader pulls it. The hook shows new `#main` lines in a few bytes. With the Hub down, the old path (log plus wake) works as before.
