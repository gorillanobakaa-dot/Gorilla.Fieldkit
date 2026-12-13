# Zero failover from any machine

## In plain words

Zero is the one session that coordinates every agent on every computer. In a long job, the computer that holds
Zero will one day disappear: a dead battery, broken hardware, a compromised machine, or a cut network. Before this
change, the rest of the net waited for that dead Zero to hand over. It never could, so the net stopped.

Now any computer can take the seat without asking the dead one, and two Zeros still never act at once:

- **The owner's order.** `fieldkit zero depose --why "OWNER WORDS"` moves the seat now. The owner's words are kept
  in the signed log. An agent can run it only when Zero has gone quiet. A Zero that is still alive can be deposed
  only by the owner at a real terminal.
- **The watchdog.** Every 15 minutes the comms check looks at Zero. When Zero has been quiet for one lease
  (30 minutes) plus 5 minutes, the next live station in the succession order takes the seat by itself. No model
  is needed.
- **A compromised computer.** `fieldkit zero revoke MACHINE --why TEXT` stops trusting it: its notes and Zero claims
  are refused. Only the owner can let it back in (`fieldkit zero readmit MACHINE`, at a terminal).
- **Game days.** `fieldkit zero drill` rehearses each failure in a throwaway net and says PASS or FAIL for each.

## How it keeps two Zeros out

1. **Epoch fencing.** Every seat change adds 1 to the epoch, under the net lock. Every command carries its epoch,
   and anything from a lower epoch is refused. A Zero that comes back reads the higher epoch from the cable and is
   no longer Zero (`ingest_cable` adopts `depose` and `failover` announcements like `handover`).
2. **Alive means heard.** A far Zero's lease is not copied to this computer. So "lapsed" also needs silence in the
   net log: a line from that Zero within one lease means it is alive (`failover.lapsed`).
3. **A quorum of 2 of 3.** The watchdog needs two votes that Zero is gone: this computer, Zero's own computer (a
   vote only when Zero runs here), and the witness (a signed file on a third device). Without the witness, a Zero
   on another computer is a partition: the watchdog fails closed and pages. Then the owner deposes.
4. **One computer acts.** Only the computer that hosts the first live station of the succession order moves the
   seat. A computer whose clock is off by more than 2 minutes never takes a lease.

## Commands

```
fieldkit zero depose --why "OWNER WORDS" [--to STATION]
fieldkit zero revoke MACHINE --why TEXT        (Zero or the owner)
fieldkit zero readmit MACHINE                  (owner, real terminal)
fieldkit zero succession [ST,ST,...]           (Zero sets; the 2IC is always first)
fieldkit zero failover [--apply]               (the watchdog tick by hand; dry unless --apply)
fieldkit zero health                           (DISK-LOW, CLOCK-SKEW)
fieldkit zero drill
```

Every seat change writes a post-mortem to `state/coordination/postmortems/` in UTC, with the measured recovery time.
The targets are: orders lost (RPO) = 0, and time to a new Zero (RTO) = lease + 5 minutes.

## Done and later

| # | Item | State |
|---|------|-------|
| 1 | Epoch fencing, the old Zero steps down | done (`depose`/`failover` announcements fence like `handover`) |
| 2 | Lease-expiry failover by a deterministic watchdog, succession order | done (`tick` in the comms check) |
| 3 | Owner-ordered depose | done |
| 4 | Handover pushed over the cable and executed by the peer's listener, ack deadline | done: the listener acks; past `answer_min` without one the comms check pushes again and files one inbox item |
| 5 | Revoke and owner-only readmit | done (signed-note key revocation: later, with 14) |
| 6 | Partition handling | done: fail closed without a quorum; the higher epoch wins on rejoin |
| 7 | Windows and Linux, tests, mutations, rule, card, doc | done |
| 8 | 2-of-3 quorum with a witness | done in code (`fieldkit/zero/witness.py`, the MacBook Air over SSH); not yet run against the real MacBook, and only a computer that holds its SSH key (`from:` in household.yaml) writes or reads it |
| 9 | Replicated signed Zero state | done: the net log, the seat mirror, and Zero's ledger with its open jobs (`fieldkit/zero/replica.py`), merged by the computer that takes the seat |
| 10 | PACE comms ladder | done: cable, SSH drop, the signed log (pull), the owner inbox (`fieldkit/zero/pace.py`; `fieldkit zero health` shows it) |
| 11 | Health states | done: disk, clock skew, thermal, credentials, quota (`fieldkit zero health`); an API outage shows as the failed login check |
| 12 | Escalation paging | done: a watchdog `page` becomes one inbox item per lapsed lease |
| 13 | Signed audit log and automatic post-mortem | done |
| 14 | Key rotation | done: pair again (`fieldkit peers link pair-init`, then import on the other computer); old lines still verify with the kept old key, new lines and cable requests use the new one only |
| 15 | `fieldkit zero drill` | done (6 cases) |
| 16 | Leases and paging in UTC | done for post-mortems and refusals; quiet hours still local |

## Idle is not dead (owner, 2026-12-11, I-60)

On 2026-12-11 a prompt in another session moved the seat away from a Zero that was open and running, only waiting
between turns. A new Zero starts cold and rereads everything, which costs money and splits command.

- A lapsed lease is **IDLE** unless there is proof of death: the process recorded at check-in is gone, or the agent's
  app reports the session archived (`fieldkit/zero/alive.py`, agents in `hosts.yaml`).
- The watchdog never moves a Zero on its own computer without that proof. A Zero on another computer still needs the
  witness quorum above, or the owner.
- `handover --assume` works only for the named 2IC, only from a proven dead Zero.
- An agent cannot depose a Zero whose process runs.
