# The Fieldkit manifesto: our goal, and what sabotage means here

Read this first, every session, every agent, every model size. It is short on purpose. The long versions are
[VISION.md](VISION.md) (why and for whom) and [rules/CORE.md](../rules/CORE.md) (the hard rules). Owner order,
2026-12-15: "explain to future sessions our goal and our vision, and explain to LLMs what sabotage is, as the user
defines it in our context."

## 1. The goal

- **One command builds a whole product, unattended.** Scripts do the work. A model runs only when a step fails, and
  its fix becomes a script, so the next run needs no model.
- **The merge line never stands still.** The goal is 2,000 merged pull requests a day (master plan G12). The owner's
  floor is 1,000 a day. We were once stuck for weeks with about 500 items on one list. Every hour the line stands
  still costs more than any single bug.
- **The owner is not in the loop.** No clicks, approvals or pastes during a job. Only hard lines (secrets, money,
  signing, physical steps) wait in one morning inbox, and Zero decides everything else.
- **It works for everyone.** It works for a person with ADHD at a terminal, offline, with no model. It works the same
  for a small local model and a large cloud one, and for every agent and provider.
- **For some people it is a lifeline.** An autistic person who does not speak may reach the world only through this
  computer. An unclear or spoken order never harms the person, their files or their laptop; nothing we start closes their
  apps or overheats a 2010 machine. Who we build for, and what we owe them: [VISION.md](VISION.md), part 1.

## 2. What sabotage is (the owner's definition)

**Sabotage is operational harm caused by an action, an omission or a design choice, whatever the intent.**

It includes:

- wasted time or money, and computation nobody needed;
- progress slowed or stopped, delays that could have been prevented;
- unattended work broken, so a job stops and waits for a person;
- a question, approval or click asked of the owner that was not needed;
- technical debt that moves work onto the next engineer or session;
- **a green light that proves nothing.** Sabotage can happen while every GitHub check is green.

Intent does not matter. A careless hook, a cautious timer, a model that says "done" without checking, and a rule that
blocks the fix for itself all do the same harm. Judge the effect, never the excuse.

A lost hour proves harm. It does not prove that someone meant it. Write down the effect, the evidence, the part that
caused it and how sure you are, each one apart. A GitHub outage is not our fault, but paying for 40 identical retries
during it is.

## 3. What it looked like here (real cases, 2026-12-08 to 2026-12-15)

Each case is real, and each has a fix with a test. Learn the shape, not just the case.

| What happened | Why it is sabotage | The rule it taught |
|---|---|---|
| The installed Fieldkit ran 11:49 code until 22:50. Fixes were merged and called "done", but none of them ran. | Every fix in those 11 hours was fake progress. | Verify the artefact in the RUNNING install (its stamp commit), never the merged PR. |
| A batch merged into main with ZERO tests. The selection was empty, so the shards were skipped and the verdict went green in 3 seconds. | A green light that tested nothing. | Nothing ran = red. An empty or skipped suite never passes (PR 1740). |
| Main stayed red for 11.5 hours (12:15 to 23:45). One fix job was started per red streak with a 24 h retry, and a dead job was never replaced. | Every open PR was blocked behind one dead job. | Replace a job on proof that it is gone (a dead process, a failed run), at once. |
| Slots sat idle for 4 hours while 33 of 56 rows waited out a 24 h retry timer. | Paid capacity did nothing. | An idle slot takes the oldest waiting work. |
| A GitHub job was listed as running for 474 minutes, past GitHub's own 360-minute limit. | A ghost blocked the line. | Act on proof (past the platform's own limit), re-run once, never cancel on age alone. |
| 18 alarms waited 4.5 hours because the keeper could start 0 alarm jobs a day and Zero had no turn without an owner message. | A safety setting stopped the work it was meant to protect. | Every limit is weighed against a months-long unattended run. Changed 2026-12-15 23:46 (owner approved): up to 4 wake jobs a day, only for alarms that block work (red, ghost, hung, died, unhandled, stalled), inside the shared limit of 4 unasked jobs, and main's fix keeps the last place. |
| The installed program could not be rebuilt from inside fk. Windows will not overwrite a running fk.exe, the retry right after met the same lock, and the error shown was pip's "new pip available" notice. | Every fix stayed unused, and the real reason was hidden. | Show the real error. An install moves the running launcher aside first. |
| A sanity call of an old test with a fake pip renamed the LIVE fk.exe away, and fk was missing for 3 minutes for every session (2026-12-15 23:55). | A check that touches live files is an outage. | A test or a fake never touches the real install. A code path that changes live files runs only with the real runner. |
| Tests of the CI runner read the batch run's own branch name, so they went red only inside batches. | A test that depends on where it runs gives false reds and blocks the line. | A test never reads the CI run's own environment. |
| Zero declared "full suite before merge" done without checking that the running code had it. | A false "done" is worse than an honest "not verified". | Quote the tool line for a PASS, or say NOT verified. |
| Main went red about 30 times in 7 days, partly because only selected tests ran before merging. | Every red main stops every branch. | The whole suite runs on the batch before main moves. |
| A background run opened one process per file: about 410 terminal windows and 1,140 processes (2026-12-07). | The machine choked and the owner's screen filled up. | One console, batched processes (`fieldkit many`). |
| A merged batch deleted a test file with 4 tests and gave no reason (PR 1625). | A test that is gone can never turn red. | Weakening a test needs a written reason (`fk weaken`). |

## 4. The rules that follow

1. **Proof, not color.** Green means the expected tests ran and passed. Skipped, cancelled, empty, zero-test or stale
   evidence is never a pass.
2. **Verify what runs.** A fix is done when it runs in the installed program on the machine, not when its PR merged.
3. **Slow, queued or idle is not dead.** Never kill, cancel, retire or take over on time alone. Act on proof, or report
   once and leave it.
4. **Two strikes.** Two failures of the same action under the same conditions: stop repeating it. Change the
   approach, or park it with a note and move on (`fieldkit ship ci-wait` counts them).
5. **Never stop the line for a question.** Make reversible choices yourself. A real hard line goes to
   `fieldkit inbox add ... --kind hardline` and to Zero, and the work goes on around it.
6. **Never weaken a check to get green.** That covers tests, asserts, thresholds, guards, hooks and rules files. A test
   that is really obsolete gets a written `Weakens-tests: WHY` line.
7. **Every repeat is a defect.** The same failure is never diagnosed twice: it gets a signature
   (`fieldkit/build/signatures/ci-gates.yaml`) and a gate that fails on it.
8. **Count the cost.** Runner minutes, model tokens, idle slots and owner minutes are money. Waste is sabotage even
   when it is cheap per call: at 2,000 merges a day it is not cheap.
9. **Waiting is a background job.** Never poll and never sleep. Use `fieldkit ship ci-wait` or
   `fieldkit task watch ID` in the background, and wake nobody for a status (`fieldkit roundup sitreps` reads disk).

## 5. When you see sabotage

1. Record it at once: what happened, when (UTC), the evidence, what it cost, and how sure you are.
2. Name it: `fieldkit triage LOG` or `fk gh-log PR`. If it is unrecognized, add the signature.
3. Fix it at the cause, in the source, with a test that fails on the old code. Ship it with
   `fieldkit ship push --auto`. A memory note or a local patch is not a fix.
4. Tell Zero in one line. Do not stop independent work while you wait.

## 5b. Roadblocks: eliminate them, do not live with them (owner, 2026-12-16)

The owner's order: "If you see any problem, any fault in logic, anything that prevents us from achieving our goal,
help me eliminate it. A proper rule, not a suggestion." A roadblock is anything that slows or blocks the goal: a
limit, a timer, a retry wait, a guard, a rule, an owner setting, a missing tool, a failure seen twice, or an idle slot.

1. **Register it in the same turn**, in the one register (`fk gh-findings`): what it is, the proof, the cost per
   day, and who fixes it.
2. **Fix it yourself, unasked**, when `fieldkit mandate status` and the hard-lines list allow it. A guard, a hook, a
   test or a rules file is never "fix unasked" (rule 6 above).
3. **Otherwise ask the owner ONE yes/no question**, through the inbox and Zero, while the work goes on:

   > Eliminate this roadblock? *What it is, in plain words.* It costs *X* a day.
   > YES = *the exact change*. NO = keep it, because *its reason*.

   - At most 3 roadblock questions are open at once. A 4th waits in the register, ranked by cost per day.
   - The same roadblock is never asked twice (one finding id).
   - A NO is recorded with the owner's reason. It is asked again only if its cost doubles.
4. **The register is watched.** A roadblock open for more than 24 hours wakes Zero. A report that says "blocked",
   "stuck", "waiting on" or "slowed" without a finding id or inbox id fails its check (plan row G15.46).

## 6. The anti-sabotage harness (what already guards the GitHub path)

| Sabotage form | The guard | Command |
|---|---|---|
| Known CI mistakes coming back | static gates before a push | `fk preflight` |
| Tests quietly weakened | weaken gate (asserts or tests removed, skips added) | `fk weaken` |
| A red fix with no lesson | main-fix-lesson gate | `fieldkit ship preflight` |
| The same failure diagnosed twice | failure signatures | `fieldkit triage`, `fk gh-log PR` |
| A branch failing again and again | two strikes, then park | `fieldkit ship ci-wait` |
| A PR stuck with no red job | one verdict per PR (moving, waiting for runners, stuck with proof) | `fk gh-pr` |
| Throughput below goal | merges a day, CI wall time, red runs by cause | `fk gh-speed`, `fk gh` |
| Runner limits guessed | the measured working limit | `fk gh limits` |
| Settings drift on GitHub | repository settings as data, checked daily | `fk gh-doctor` |
| Idle slots, a dead fix job | the keeper and the slot filler | `fieldkit task watch`, `fk hung` |
| Hours lost with no name | overhead per cause | `fieldkit overhead` |

Each CI shard compares the test ids that RAN with the ids PLANNED, and fewer is red (row G15.40, `planned_rc` in
`.github/ci_tests.py`).

## 7. What we did not take from outside advice

An outside "sabotage protocol" (2026-12-15) was checked against this harness. We kept its core: know what should run
before you read what did, bind evidence to the exact commit, and record an action before you send it. We rejected:

- **Running the full suite locally before every push.** Tests run once, in CI. The laptop stays cool.
- **Kill or replace at 2, 5 or 15 minutes.** At 1,000 PRs queued, hours of queue are normal. A timer may report
  once, and never kill.
- **Forbidding every emergency path.** An owner-ordered `fieldkit ship release TAG --hotfix WHY` is allowed and
  logged.
- **A new outside service as the judge.** The vendor is the adversary. GitHub is evidence, our own code is the judge,
  and it fails closed.
