# Don't be a cunt (no-sabotage check): developer track

Plain-language page: [DONT-BE-A-CUNT.md](DONT-BE-A-CUNT.md).

## The incident

| When | What | Evidence |
|---|---|---|
| 2026-12-13 | Concurrency measured: 40 jobs at once; owner sets the working limit at 85 % = 34 | `fieldkit/github/limits.yaml`, `fk gh limits` |
| 2026-12-24 02:11 | Commit `e388748a7` (pull request 2997) adds `.github/workflows/proofs.yml` with `max-parallel: 10` and a test asserting `<= 10` | `git log -S"max-parallel: 10" -- .github/workflows/proofs.yml` |
| 2026-12-24 to 27 | Each whole mutation-audit run (24 shards) executes in three waves; about 24 runners idle | whole run 52056550576: 94 minutes |
| 2026-12-27 07:44 | Owner asks; 9 jobs in progress against a working limit of 34 | `gh run view RUN --json jobs` |

The alarm path existed and failed at the last hop. `fieldkit/github/kpi.yaml` defines the KPI `slots` ("CI machines in
use vs limit"): the keeper, a rule loop with no model, alarms after 10 minutes below the working limit while work
waits, and `kpi.held_by_cap()` attributes queued jobs to our own `max-parallel`. `state/coordination/net-log.jsonl`
holds 34 such alarms between 2026-12-22 and 27 (13 on 2026-12-24); 18 alarms in the log name "jobs held by
max-parallel". The only consumer was the coordinating model session, whose acknowledgement closed the note. No action
was required to acknowledge, nothing escalated to the owner, and no report carried the count.

Root cause: the one-source rule for runner counts ("never type a runner number anywhere else", `limits.yaml`) was
enforced by a test that inspected three named files. Workflow files were outside it, and the commit shipped its own
test that pinned the wrong number, so CI was green.

## What is enforced now

| Rule | Where | Held by |
|---|---|---|
| No workflow has a `max-parallel` (owner decision 2026-12-27: no caps) | `fieldkit/github/limits.py` `caps()`; removed from `proofs.yml` and three jobs of `tests.yml` | `tests/test_gh_limits.py::test_no_workflow_caps_its_machines`, `tests/test_ci_e2e_pack.py`, `tests/test_ci_proofs.py` |
| A whole audit run has one shard for every runner of the working limit, read at run time | `.github/ci_proofs.py` `machines()`; `proofs.yml` passes no `--shards` | `tests/test_gh_limits.py::test_a_whole_audit_run_has_a_part_for_every_machine_of_the_one_file` |
| The checks themselves can fail | `tests/no_sabotage_mutations.yaml`: five mutations, the first re-plants `max-parallel: 10` | the proofs workflow (nightly and on change) |

`machines()` parses `limits.yaml` with regular expressions because the pick step runs before Python dependencies are
installed; a test holds it equal to `fieldkit.github.limits.working()["total"]`.

## Design notes

- **No priority queue exists on GitHub-hosted runners.** Jobs of all workflows share the account's concurrency and
  start as slots free up. So "use everything, all the time" means: no workflow caps itself, and GitHub's own queue
  shares the machines second by second. A count of free machines taken at the start of a run would be worse: a run
  that started beside busy pull requests would keep its small share after they ended.
- **What the removed caps were for.** `tests.yml` capped a run on main at 6 and 8 jobs (commit `361d722fe`,
  2026-12-22, after 91 of 121 waiting jobs were one main run and pull requests waited behind it). Without the cap a
  main run can again stand in front of pull requests for a few minutes; total throughput does not drop. If that wait
  is measured to hurt, the answer is fewer or shorter jobs, not an idle machine.
- **Refusal, not approval.** A refused commit costs the owner nothing. An approval prompt would be a human step in a
  run meant to go unattended for months.
- **Known residual risk.** A model can edit the test and the workflow in one commit. The mutation drill and the diff
  review by the coordinating session reduce that; they do not remove it. `fieldkit/github/kpi.py` `held_by_cap()`
  already counted jobs held by our own caps; nothing reported it unasked (see below).

## Built: third alarm, one cause (4b)

The third alarm of one cause files a repair row in `state/gaps/rows` by itself, once (`alarmladder._file_row`, held by
`tests/test_alarmladder.py`).

## Not built yet (plan row G19.229)

1. Escalation without a model: an alarm note can be closed only with an action record (plan row id or merged
   commit); with none after 20 minutes the keeper alerts the owner itself (spoken through the existing alert voice,
   once per cause, then at most hourly; and on screen). The same ladder for every keeper KPI.
2. A hash-chained, append-only alarm log (each record holds the SHA-256 of the previous one): alarm, recipient,
   answer, action. Verifiable by anyone; truncation or edits break the chain.
3. The count of alarms raised, acted on and ignored as the first line of every status report (`fieldkit sitrep gather`).
4. A register for every throttle in the code base (sleeps, timeouts, batch sizes, retry counts).
5. A one-time sweep of the history for typed throttles, with the findings filed as plan rows.
