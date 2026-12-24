# Lessons: three days of red CI (2026-12-07 to 2026-12-10)

What went red, how often, and what now stops it before the push. The research behind the loop is in
[research/LEARNING-LOOP-SOURCES.md](research/LEARNING-LOOP-SOURCES.md); the rule is in [VISION.md](VISION.md),
"The learning loop".

**In one line:** about 20 sessions turned 175 workflow runs red in three days; the largest group (64 runs, 43 PRs)
was a new command or card missing from one of the lists that must name it, a check that takes seconds locally.

## Scope

- Gorilla.Fieldkit: 501 runs, 102 failed. Gorilla.Opencode: 288 runs, 54 failed. Gorilla.Web: 60 runs, 19 failed.
- 255 failed jobs, one log per failed job kind per run (the aggregator jobs left out), sorted by the first matching
  class in the order below. A log that shows two classes counts under the first.
- Plus what sessions and Zero recorded by hand on 2026-12-10 (the bottom table).

## Ranked by red runs

| # | Failure class | Red runs | Failed jobs | PRs | First seen (UTC) | Signature | Gate before the push |
|---|---|---|---|---|---|---|---|
| 1 | **Registry drift**: a new command, card or key not added to every list that names it (find_plain.txt, `fk` front, aliases, man pages, method catalogue, command docs) | 64 | 125 | 43 (Fieldkit 37, Opencode 6) | 12-07 03:31 | `ci-registry-drift` (new) | `find-plain`, `cmdtree` (new) |
| 2 | **Shard timeout or hang**: a shard ran to its deadline (exit 124), often a test waiting for input on the Windows runner's console | 31 | 52 | 22 | 12-07 13:31 | `ci-shard-timeout` (new) | test: injectable isatty and confirm (PR 1010) |
| 3 | **fieldkit-find end-to-end** (Linux, Windows, macOS) | 23 | 60 | 18 | 12-07 08:47 | `ci-e2e-find` (new) | `tests/test_main_red_causes.py` runs the e2e's pinned searches in seconds (P23, 2026-12-13) |
| 4 | Unclassified (no failure line in the kept part of the log) | 17 | 31 | 11 | 12-07 09:57 | none | none |
| 5 | **Generated file not regenerated** (cmdtree.json, settings and commands docs, golden screens) | 13 | 26 | 6 | 12-07 23:12 | `ci-generated-stale` (new) | `cmdtree`, `platform-index`, `parity-os` (new) |
| 6 | **Does not compile** (syntax error, undefined name) | 13 | 46 | 7 | 12-07 15:16 | `ci-compile-error` (new) | none yet (Opencode: `go vet` before push) |
| 7 | **Real behavior change** caught by a test | 8 | 14 | 3 | 12-07 04:23 | none (correct reds) | none needed: this is CI working |
| 8 | **Raw subprocess** flagged by the no-console scan | 6 | 8 | 5 | 12-07 12:09 | `ci-no-console` (new) | `no-console` (new) |
| 9 | **GitHub API refused** inside CI (secondary rate limit, 5xx, lost logs) | 4 | 16 | 4 | 12-09 19:10 | `ci-github-api` (new) | shared CI board: one poll per computer (`fk ci-board`) |
| 10 | **A loop starts one program per item** | 3 | 3 | 2 | 12-08 01:18 | `ci-loop-gate` (new) | `loop-gate` (new) |
| 11 | Hook modules not compiled within the time budget | 1 | 2 | 1 | 12-09 17:41 | none | none yet |

PRs per class (F = Fieldkit, O = Opencode, W = Web):

- Registry drift: F 861 862 863 867 869 874 876 879 884-887 889 905 911 913 921 936 943 945 957 959 960 963 964 967
  974 977 982 985 988 990 992 994 998 1002 1010; O 175 179 183 185 217.
- Shard timeout: F 862 905 915 920 922 926 932 947 952 959 963 964 966 967 968 977 981; O 189 194 197 198.
- fieldkit-find end-to-end: F 862 863 867 869 870 872 880 881 885-890 911 947 963 964.
- Generated file: F 904 930 963; O 183 187 200. Compile: F 878 959; O 183 192 198 199 200.
- Raw subprocess: F 867 960 967 992 995. GitHub API: F 959 963 967 and main. Loop gate: F 912 943.

## What sessions and Zero recorded by hand (2026-12-10)

| What failed | Count | Signature | Gate now |
|---|---|---|---|
| Main red (onestart INBOX_CALLERS): every open PR turned red with it | 1 main, ~13 PRs | `ci-main-red` (new) | `main-red`: a red main stops every push except `fix/main-*`, Zero told once |
| Up to 16 PRs BEHIND main for 50+ min; each merge made the rest BEHIND | many | none | batch by default (`ship batch run`); the board shows BEHIND |
| GitHub rate limit hit by many `ci-wait` callers polling alone | 2 (12-09, 12-10) | `ci-github-api` | one shared CI board per computer |
| Shard hung: `input()` waited on the Windows runner's console, blamed on "runner flakiness" for hours | many | `ci-shard-timeout`, `ci-prompt-hang` | conftest: stdin empty (PR 1010); getpass and msvcrt fail the test at once; faulthandler stack at 300 s. A CI hang with no log is a blocked-on-input suspect before it is "the runner" |
| Main "red" only because `durations` (push-to-main only, records timings) hit the hourly GitHub limit (240d200d) | 1 | `ci-main-red` | the main-red gate reads the failed job names; jobs in preflight.yaml `main_red.advisory_jobs` never stop the line |
| A new subcommand (`ship watch`) was a close spelling of one missing from the command tree (`ship batch`) | 1 | `ci-generated-stale` | every pre-dispatched ship subcommand is in ACTIONS and in cmdtree.json |
| A big PR went DIRTY 3 times while its CI ran (PR 1014: main moved on METHODS.md, P53 plan, find_plain, plan row G11.30 edited twice) | 3 | none | append-only shared rows; batch merges so main moves less often; small PRs |
| A new signature made another session's e2e count a planted error as known (analytics e2e, error[E0403]) | 1 | none | an e2e that plants errors asserts new + known, never new alone |
| The fix of a red main sat inside 2 bigger PRs for 1 h+ (PR 986 red, fixed alone in PR 1013) | 1 | `ci-main-red` | ship a red-main fix alone on a `fix/main-*` branch; the main-red gate lets only that branch push |
| A command handed to the owner untested (`models allow` with no MODEL) | 2 | none | `fieldkit cmd check` (cmdtree) on every owner command |
| `rules.yaml` unquoted colon, lint finding | 1 | none | `rules-lint` (new) |
| Cards without a rationale file; `fk man` re-reading tools.yaml per page | 2 (PR 985) | none | open PR 985 adds the checks; then a gate |
| Almost no worktree session kept its lessons file: the agent app refuses an editor write to the base checkout's state/coordination/lessons, so notes went to side folders or nowhere | most sessions of 12-10 | none | `fieldkit lessons add` (`fk lesson`) writes there through the shell from any worktree and any agent; `lessons collect` also reads the side-session notes (G11.32) |
| The installed `fk push` refused every branch that added a command: the find-plain gate read the installed copy's cards, not the branch's (found by PR 1021) | 1 | none | `find_plain_gate` passes the branch root to `findlist.export`; test in tests/test_ci_gates.py |
| e2e-many red 597/600 (threshold 598) on PR 1009: 2 failures are planted; the 3rd, an innocent `print(541)`, was stopped for "a visible window". `many.census` walked children by ppid alone; Windows keeps a dead parent's pid as ppid and reuses pids, so the new command (pid 760) adopted older orphans and their windows (131 processes counted under 2 workers) | 1 | none | a process older than its parent is not its child (start times in the census); threshold unchanged (tests/test_many.py) |
| e2e-ship-batch-collect drained the CI token: `batch collect` read every open PR's CI (2 calls each, about 50 PRs) on two runners per CI run, even past `--max`; PR 1002 waited on it | 1 | `ci-github-api` | `collect` reads no CI once the batch is full and stops at a read budget of max(2 x max, 4); the e2e runs `--max 1` (tests/test_batch.py) |
| Mined from 3,046 failed jobs (I-57): unmapped file (13 runs), crossos row (12 jobs), emerge inventory (11 jobs), parity doc stale (17 jobs) failed only in CI although each is a one-second file check | 53 jobs | `ci-unmapped-file`, `ci-crossos-row`, `ci-emerge-inventory`, `ci-parity-stale` (new) | `unmapped`, `crossos`, `emerge-inventory` (new), `parity-os` |

## How a lesson is kept

1. `fieldkit ship preflight` (`fk preflight`) runs every gate in `fieldkit/method/preflight.yaml` whose files changed;
   `fieldkit ship push` runs it first and refuses with the exact fix.
2. `fieldkit lessons record` reads a red log against `fieldkit/build/signatures/ci-gates.yaml` (called by
   `ship ci-wait` on every red) and counts each signature's sightings.
3. A signature seen a 2nd time must name its `gate:` (a preflight gate id or a test file); `fieldkit lessons check`
   fails until it does.
4. The repeat-failure rate (reds whose signature already had a gate) is shown in `fieldkit review`. Target: 0.

## Batch: why "fewer than 2 PRs are ready" (G11.27)

`fieldkit ship push --auto` started `ship batch run` whenever 2+ PRs had auto-merge on, counting the PR it had just
pushed, whose CI was still pending. `batch collect` takes only PRs green at their current head, so it answered "fewer
than 2 PRs are ready". The batch journal shows it: about 180 "its own CI is pending/none" refusals against 24 joins.
Fix: the push reads each PR's head and check rollup and counts only green heads (`ship.green_heads`), the same rule
the keeper already used. The batch now starts when it can take 2 PRs, and the keeper starts it later otherwise.

## Shard audit (G11.28, 2026-12-10)

| OS | Intended | Cap in `.github/ci.yaml` | Used on main (last 8 runs) |
|---|---|---|---|
| Windows | 20 | 16 | 1 in 6 runs, 5, 11 |
| Linux | 20 | 16 | 1 in 6 runs, 4, 10 |
| macOS | 5 | none | 0: no workflow has a macOS runner |

The shard count follows the work (`fieldkit ci plan`, about 180 s per shard), so a small PR uses 1 shard per OS by
design; the cap only matters for a full run. 20 + 20 + 5 = 45 jobs, over the 40-job account limit in `.github/ci.yaml`
(O-CI1). Decision: the caps stay 16/16 and no macOS job is added, because 45 jobs at once cannot fit 40 slots. Once the
limit is verified as higher, raise `budget` and `slots` in `.github/ci.yaml` (data, not code); the agent ledger holds
the item. Tools are written for Windows and Linux; macOS is SSH-only in the household and no card claims it.

## Merge dispatcher (G11.31, 2026-12-10)

Lessons from building the first merge dispatcher (removed 2026-12-24; the merge train does its work):

1. GitHub never fast-forwards a PR merge. With "require branches to be up to date", any merge makes every other
   branch BEHIND, stacked batches too. So only the highest green batch of a stack may merge; it lands every batch
   below it in one merge.
2. Job rows in state/analytics carry no end time. Real CI durations come from the job lists in the gh cache (1,000+
   samples) and from the dispatcher's own ledger; a job with fewer than 3 samples keeps its default.
3. Stopping `fieldkit mutate` mid-run leaves the current mutant in the source file. The hang came from a test loop
   (`while budget.allow()`) that a mutant made endless. Bound every test loop; after a killed mutate, diff the mutated
   files against HEAD first.
4. A tool-router refusal drops the whole shell call, including a patch written earlier in it. Write patch files
   first, and keep commands that might be refused in their own call.
5. A command reused as an alias parser (`enqueue` calling `dispatch.main`) made the command tree list
   `enqueue enqueue`. Each alias verb needs its own parser and entry point.
