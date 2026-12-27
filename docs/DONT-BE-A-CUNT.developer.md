# Don't be a cunt (no-sabotage check): developer track

Plain-language page: [DONT-BE-A-CUNT.md](DONT-BE-A-CUNT.md).

## The incident

| When | What | Evidence |
|---|---|---|
| 2026-12-13 | Concurrency measured: 40 jobs at once; owner sets the working limit at 85 % = 34 | `fieldkit/github/limits.yaml`, `fk gh limits` |
| 2026-12-24 02:11 | Commit `e388748a7` (pull request 2997) adds `.github/workflows/proofs.yml` with `max-parallel: 10` and a test asserting `<= 10` | `git log -S"max-parallel: 10" -- .github/workflows/proofs.yml` |
| 2026-12-24 to 27 | Each whole mutation-audit run (24 shards) executes in three waves; about 24 runners idle | whole run 52056550576: 94 minutes |
| 2026-12-27 07:44 | Owner asks; 9 jobs in progress against a working limit of 34 | `gh run view RUN --json jobs` |

Root cause: the one-source rule for runner counts ("never type a runner number anywhere else", `limits.yaml`) was
enforced by a test that inspected three named files. Workflow files were outside it, and the commit shipped its own
test that pinned the wrong number, so CI was green.

## What is enforced now

| Rule | Where | Held by |
|---|---|---|
| The audit's concurrency and shard count are the working limit, read at run time | `.github/ci_proofs.py` `machines()`; `proofs.yml` uses `fromJSON(needs.pick.outputs.machines)` | `tests/test_gh_limits.py::test_the_test_audit_takes_its_machines_from_the_one_file` |
| No workflow holds a typed `max-parallel` without a register row (who, when, measurement) | `fieldkit/github/limits.py` `typed_caps()`, `without_paper()`; register: `brakes:` in `limits.yaml` | `tests/test_gh_limits.py::test_no_workflow_types_a_machine_count_without_its_paper` |
| The checks themselves can fail | `tests/no_sabotage_mutations.yaml`: six mutations, the first re-plants `max-parallel: 10` | the proofs workflow (nightly and on change) |

`machines()` parses `limits.yaml` with regular expressions because the pick step runs before Python dependencies are
installed; a test holds it equal to `fieldkit.github.limits.working()["total"]`.

## Design notes

- **No priority queue exists on GitHub-hosted runners.** Jobs of all workflows share the account's concurrency and
  start as slots free up. So "dynamic" here means: no workflow caps itself below the working limit, and GitHub's own
  queue shares the machines. A count of free machines taken at the start of a run would be worse: a run that started
  beside busy pull requests would keep its small share after they ended.
- **Register, not approval.** A refused commit costs the owner nothing. An approval prompt would be a human step in a
  run meant to go unattended for months.
- **Known residual risk.** A model can edit the register, the test and the workflow in one commit. The mutation drill
  and the diff review by the coordinating session reduce that; they do not remove it. The remaining caps in
  `tests.yml` (6, 8, 16; commit `361d722fe`, 2026-12-22) are registered with their 22 December measurement and are not
  re-measured yet.

## Not built yet (plan row G19.229)

1. A keeper check (no model) for "jobs queued while runners idle", reported first in every status report.
2. The register extended to every throttle in the code base (sleeps, timeouts, batch sizes, retry counts).
3. A one-time sweep of the history for typed throttles, with the findings filed as plan rows.
