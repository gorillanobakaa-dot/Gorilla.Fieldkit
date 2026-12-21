# The merge train (`fk train`)

**On since 2026-12-14 (owner order)** in the repositories listed in `fieldkit/method/batch.yaml` `train.repos`.
`fk push` puts the `train` label on the PR instead of switching auto-merge on. When a labelled PR is green, the keeper
runs `fieldkit ship batch run`: one PR ready goes alone, several are joined, tested once and merged together. PRs that
arrive during a test wait for the next train. A red train drops the PR the failing tests name; when they name none or
several, the group is split in halves. Switch off: empty `train.repos`, or `FIELDKIT_TRAIN=off` for one command.

**Main moved since the CI ran (G12.5, 2026-12-21).** A green CI that ran on an older main is not proof: twice that day two PRs,
each green alone, turned main red together (a doc named a command another PR added; a README lost a sentence a test reads).
Now a lone ready PR is tested again on the newest main when main changed code, tests, docs, README or rules since the PR's
base (`train.fresh_rule: matters` in batch.yaml). Measured on the last 300 merges: always 100%, behind 58%, files meet 12%
(catches neither red), matters 57%. A lone PR first waits `company_min` (10) minutes for company: a joined group is tested
once. A slow CI is never cancelled. When main goes red and the red range names ONE merge, the keeper opens a revert PR of
it (never a force push; main moves by that PR) and comments the log line on the reverted PR; two or more in doubt still
get the fix job. Switch off the revert: `main_red.revert_one: false` in keeper.yaml.

GitHub's own merge queue is not used: it needs a repository owned by an organization, and this one belongs to a person.

# The merge dispatcher (`fk dispatch`, `fk enqueue`)

**Off since 2026-12-11 (plan G11.45).** GitHub merges by itself: `fk push` switches its auto-merge on. The cause the
dispatcher worked around ("branches must be up to date") is off, and `fk gh-doctor` keeps it off. The code stays until
the new path is proven for a week, then it is recycled. A repository listed in `dispatch.yaml live_repos` uses it again.
PRs left in its queue get auto-merge by themselves (keeper rule `dispatch`). What follows describes the old path.

## In plain words

Many AI sessions finish work at the same time. Before the dispatcher, each one merged its own change. Every merge
made all the other changes out of date, so each of them ran its checks again from the start. The GitHub budget ran
out, the checks of the main branch failed, and changes waited for hours.

Now a session only says "this is ready": `fk enqueue 1021`. Then it keeps working. One program, the dispatcher, does
all the merging. It works like an air traffic controller:

- It groups changes whose checks take about as long, so a group finishes together.
- It starts the next group on top of the one being checked, so no time is lost waiting.
- When a group is green, it merges the highest green group. That one merge also lands every group below it.
- When a group is red, it finds the one change that broke it. Only that change goes back to its session. The other
  changes keep going.
- It counts every call to GitHub, and it stops before the limit, never after.

`fk dispatch` shows the queue, the groups being checked and the budget. `fk dispatch status 1021` says where one
change is. Sessions read this from a file on the computer; they never ask GitHub.

## For developers

Plan row: G11.31 in `docs/P53-ACTION-PLAN.md`. Code: `fieldkit/method/dispatch.py` (queue, planner, tick, board,
budget) and `fieldkit/method/duration.py` (the CI time model). Data: `fieldkit/method/dispatch.yaml`. Rationale:
`fieldkit/desk/rationale/dispatch.yaml`. Tests: `tests/test_dispatch.py`, mutations `tests/dispatch_mutations.yaml`.

### Evidence that made it

Since 2026-12-03, 178 PRs merged one by one, 0 by batch; `ship batch` was refused 1,590 times. On 2026-12-10 the
API token hit `used=5000, remaining=0`, main went red twice on the secondary rate limit, and 8 PRs stayed BEHIND for
more than 4 hours.

### The eight rules and where each lives

| # | Rule | Code | Test |
|---|------|------|------|
| 1 | Queue: sessions enqueue, only the dispatcher merges. `ship push --auto` and `ship ci-wait --merge` call `dispatch.route` where `live_repos` matches | `enqueue`, `route`, ship.py, train.py | `test_tick_builds_a_batch_from_the_queue_then_merges_it_green` |
| 2 | Duration: testcost selects the tests; per-job medians from the dispatcher ledger, the gh cache and state/analytics | `duration.predict`, `duration.history` | `test_more_tests_predict_longer...`, `test_history_medians...` |
| 3 | Batches by duration within `similar_ratio`, at most `max_members` | `group_by_duration` | `test_similar_durations_share_a_batch...` |
| 4 | Stacked batches; only the highest green merges; it waits `wait_above_min` for a close batch above | `merge_choice`, `_build` (base = top of stack) | `test_highest_green_merges...`, `test_next_batch_is_stacked...` |
| 5 | Shared files: one unit; `git merge-tree` before any push, a real conflict is serialized | `overlap_units`, `pairwise_conflicts` | `test_prs_sharing_a_file...`, `test_conflicting_pr_is_serialized...` |
| 6 | Red: culprit from failing tests (`batch.find_culprit`), else a CI bisect; only the culprit is held (comment, label `fk-culprit`, `zero send`) | `_red`, `bisect_probe`, `bisect_step` | `test_red_batch_holds_only_the_culprit...`, `test_bisect_finds_the_culprit...` |
| 7 | One poller per computer (tick lock), ETag reads (analytics `ghclient`), counted REST and CI-token budget with a reserve | `Budget`, `GH`, `_lock` | `test_budget_backs_off...`, `test_ci_token_budget...` |
| 8 | Runner slots (20 Windows, 20 Linux) never exceeded | `fits`, `next_batch` | `test_slots_never_exceeded` |

### Why only the highest green batch merges

GitHub's "require branches to be up to date" compares the PR head with the base head. A PR merge always makes a new
commit (merge, squash or rebase: GitHub never fast-forwards). So after ANY merge, every other open branch, including
a branch stacked on the one that merged, is BEHIND. Merging batch N and then N+1 would cost a second CI run of N+1.
Merging N+1 alone lands N too (N+1 contains N), in one merge, with one CI run each. When N is green and N+1 is still
running, N waits up to `wait_above_min` if N+1 is predicted to end within that time; otherwise N merges and the
batches above are rebuilt once.

### State on each computer

`~/.fieldkit/dispatch/<owner__repo>/`: `queue.json` (what was enqueued here), `state.json` (stack, bisect, held
culprits, files and predictions per PR head), `board.json` (what `fk dispatch status` reads), `budget.json` (calls
this clock hour), `journal.jsonl` (every enqueue, build, merge and culprit), `tick.lock` (one tick at a time).
`jobs.jsonl` in the parent folder is the duration ledger.

### One dispatcher per repository

The queue label `fk-queue` is on GitHub, so every computer sees the same queue. A tick that finds an open
`night/dispatch-*` or `night/batch-*` PR it did not build only watches. Two computers never build batches at once.

### Limits

- The tree-reuse proof (`.github/ci_merge_proof.py`) runs only on pushes to main. Extending it to pull requests would
  make a rebuilt batch whose tree did not change free; that is a CI change of its own (follow-up).
- The prediction is arithmetic on past times. The ledger improves it with every batch.

## A flaky test and a stalled queue (G11.41)

- A red batch runs only its failed jobs once more. A test that failed and then passed is listed in
  `fieldkit/desk/flaky.yaml` (date, run link, count) inside the next batch; the batch counts as green.
- CI skips a listed test in batch runs only and says `quarantined`; a pull request's own CI still runs it.
  `fk flaky` shows the list; `fieldkit flaky drop NODE` takes a fixed test off.
- No merge into main for 45 minutes with a queued PR: the keeper posts one room line, files one agent-ledger item and
  starts one diagnosis job, once per stall. `fk dispatch status` shows `last merge N min ago`.
