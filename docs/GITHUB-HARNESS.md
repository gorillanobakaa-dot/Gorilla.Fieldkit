# GitHub in the harness: audit and the one tool, `fk gh` (plan item W3)

**Start with `fk github`** (2026-12-24): the whole harness as one tree - administration, pull requests, tests, checks
before a push, merging, what runs by itself, releases, settings, limits, cookbook. `fk github admin` shows one branch,
`fk github WORD` runs a command, `fk github why is it red` searches. Data: `fieldkit/harness/trees/github.yaml`; a new
GitHub command that is not in the tree fails `tests/test_harness_tree.py`. `fk tree` shows every harness. The product
harnesses (Firefox, OpenCode, kernel) call the GitHub steps from their cookbooks: `fk github shared` says which.

**A new GitHub command or loop** starts with `fk dont design`: what already cost memory and processor time here, as
questions to answer first (ask once for all, only the fields you read, nothing when nothing changed).

Release must-include gate (plan item W8): the release commands read the must-include list
(`state/coordination/RELEASE-MUST-INCLUDE.md`, or `"release": {"must_include": PATH}` in `fieldkit.local.json`).
Each row's PR must be merged, and its merge commit (or the named commit) must be an ancestor of the release commit;
otherwise the tag is refused (exit 3) with the rows listed. `NOT IN THIS RELEASE: WHY` in a row skips it (printed).
No list file means the gate is skipped. `--hotfix` skips only the 24 h window, never this gate. A fresh install
follows `main` (`$Branch = 'main'`, no pinned version), so it gets the newest code.

Why this exists: an agent that wants to know "what is going on on GitHub?" writes a throw-away `gh api` script and spends
tokens and API calls. Fieldkit already has many GitHub tools; they overlap, and a model cannot find the right one quickly.
Goal: ONE verb, `fk gh`, that reads (sitrep) and acts, through ONE cached core. This file is Phase 1 (the audit) and the
design that Phase 2 follows.

Method: the inventory below comes from `rg "api.github.com|gh (api|pr|run|repo|release)"` over `fieldkit/`, the module
docstrings, and the cards in `fieldkit/desk/tools.yaml`. "API cost" is per call, estimated from the code path; the rows
marked ~ were not measured.

## 1. The shared plumbing that already exists (build on it, do not duplicate)

| Piece | What it gives | Use for `fk gh` |
|---|---|---|
| `fieldkit/analytics/ghclient.py` `Client` | GET and read-only GraphQL, on-disk ETag cache (304 is free), shared `ratelimit.json`, reserve of 2500 calls, 4 calls/s pacing, `Paused` when low | THE transport of `fk gh`. Add a 30 s answer cache on top. |
| `ship watch` / `ciwatch` | one shared CI board per computer: main plus every open PR's checks, 2 calls per 45 s | Source for the PR part; `fk gh` reads the same file, never polls again. |
| `lifecycle/keeper.py`, `method/batchwatch.py` | timer pass every 5 min; batch decision; stuck runs | Must read through the cached core. |
| `strikes.py` | counts own red CI runs, parks a branch (two strikes) | Used by `fk gh rerun`. |
| triage signatures | known failure patterns | `fk gh log` names the signature or says UNRECOGNIZED. |

## 2. Inventory: what talks to GitHub

Columns: reads / changes / cost per call / who calls it / alias and findability / overlap.

| Command (module) | Reads | Changes | API cost | Callers | Overlaps with |
|---|---|---|---|---|---|
| `ship` status/push/gh-release (`method/ship.py`, 20 call sites) | PRs, rules, required checks | pushes, PRs, auto-merge, releases | several per call | sessions, hooks | the only code allowed to change GitHub. KEPT as the actor. |
| `ship watch` (`method/ciwatch.py`) | main CI, open PR checks | none | 2 per 45 s per computer | sessions, hooks | `fk gh pr`, `fk gh runs` |
| `ship ci-wait` (`ship.py`, `strikes.py`) | one PR's checks | strike count | ~1 per poll | background, one per PR | `fk gh pr N` (view); ci-wait stays the WAITER |
| `ship batch *` (`method/batchwatch.py`, `train.py`) | PRs behind each other, CI | joins PRs into one | ~3 + per PR | keeper | `fk gh pr` queue part |
| `ship doctor` (`method/shipdoctor.py`) | repo settings, branch rules | applies settings as data | ~3 per repo | owner, sessions | branch-protection drift (here); `fk gh` only reports |
| `ship tags`, `ship prune/audit --all` (`method/shiptags.py`) | tags, branches, every owner repo | deletes branches (prune only) | ~2 per repo | owner | `fk gh branches` lists; prune stays the only deleter |
| `ship overlap`, `ship proof`, `ship ci-record`, `ship ci-local` | commit proofs, CI result for one head | records a proof | ~1 | ship | `fk gh pr` shows the proof |
| `ship release`, `gh-release`, `buildh/releasepublish.py`, `releasecover.py`, `releasecandidate.py`, `releasegate.py` | releases, draft releases, tags, runs by release event | publish release | ~3-6 | release flow | `fk gh --since` shows releases and tags |
| `ciaudit` (`method/ciaudit.py`) | test-workflow runs: selection line, queue time vs active time | none | 1 + per run | owner, sessions | `fk gh runs`, `--since` queue vs running |
| `ci durations/plan` (`method/ciplan.py`) | ci-durations artifact | none | 1-2 | CI itself | none (CI-internal); not merged |
| `analytics` (`analytics/*`) | every failed run of every repo, classified | none | paced, cached (budget 1000/round) | owner, keeper | `fk gh log` and `--since` flaky rate; the transport is shared |
| `mainred` (`method/mainred.py`) | main's last run, who broke it | opens a fix job | ~2 | keeper | `fk gh` main line (green/red since when) |
| `tidy status/prove/plan/run` (`tidy/*`) | local and remote branches, release proofs | reconcile (guarded) | ~1 per branch | owner | `fk gh branches` (read only part) |
| `sync` (`core/sync.py`) | main vs local, CI on both OSes | fast-forward | ~2 | session start and end | none; stays |
| `keeper tick` (`lifecycle/keeper.py`) | main head, PR events, stuck runs | opens jobs | ~3 per tick | timer every 5 min | `fk gh` core must serve it |
| `sitrep gather`, `roundup` (`sitrep/gather.py`) | PRs, CI for the report | none | ~3 | end of session, Zero | gets a `fk gh` section |
| `metrics`, `eta`, `progress`, `overhead` | run durations from GitHub | none | ~1-2 | owner | `--since` window overlaps |
| `override` | none (a local pass for a refused gate) | local pass | 0 | sessions | none |
| `nettriage` | none (the network, not GitHub) | none | 0 | sessions | named in the brief by mistake of scope; not a GitHub tool |
| `update`, `mac/releaseinstall.py`, `cookbook/registry.py`, `build/*` | latest release metadata | downloads | 1 | install flows | not merged (release consumers) |
| `autopilot/toolrouter.py`, `hardlines.py`, `preapprove.py` | the command text | refuse / allow | 0 | PreToolUse hook | gets the "hand-made `gh api` loop -> `fk gh`" hint |

Findability today: the commands are reachable as `ship ...` (skill fieldkit-ship) but no single verb answers "what is going
on". `fk what github` returns `bh-leakgate-ci`, `ship ci-local`, `ship ci-record`: none of them the sitrep.

## 3. Overlaps to merge

1. Three readers of the same PR checks (`ship watch`, `batchwatch`, `ship ci-wait`) each decide freshness on their own. One
   cached read in `fk gh` core; the three call it.
2. `ciaudit` and `analytics` both walk workflow runs; `analytics` already has the paced cache. `ciaudit` moves to `Client`.
3. `tidy status` and `ship prune/audit --all` both list stale branches. `fk gh branches` lists; prune deletes; tidy
   reconciles.
4. `sitrep gather`, `mainred`, `keeper` each ask "is main green?". One answer: the `fk gh` main line.

Old names keep working (scripts and hooks call them); each becomes a thin alias or prints one line pointing to `fk gh ...`.

## 4. Missing angles (no tool covers them today)

| Angle | In `fk gh` as |
|---|---|
| stale branches with no PR; merged but not deleted | `fk gh branches` |
| PRs open over N days and why; conflicting PRs; head behind main | `fk gh pr` verdict |
| runs cancelled, and by whom | `fk gh runs`, `--since` |
| flaky tests by rate | `--since` |
| red CI by failure kind over months; kinds with no local gate; reds no signature knows | `fk gh reds --since 180d` |
| API rate limit left | footer of every output |
| workflow minutes against the plan | `--since` (NOT MEASURED when the API does not say) |
| Dependabot and security alerts | sitrep line, counts only |
| releases and tags not on main; draft releases | sitrep line, `--since` |
| required checks against what the workflows really produce; branch protection drift | read from `ship doctor` data, shown as a line |
| self-hosted runners offline; runner slots | sitrep line (21 Linux, 20 Windows, 5 macOS) |
| artifact and cache quota | sitrep line |
| secrets expiring | metadata only (names and dates), never a value |
| every repository, not one | default scope: every repo the user owns or can push to, orgs too; `--owner`, `--repo` narrow |

## 5. Design of `fk gh` (Phase 2)

Module `fieldkit/ghsitrep/` (core, cache, verdicts, one file per verb). No owner or repo name in code.

- Transport: `ghclient.Client`; one GraphQL query for open PRs with their check rollup across repos; REST with ETag only
  where GraphQL does not reach. At most 4 readers, below-normal priority. Footer: calls used, rate limit left.
- Cache: one file per scope and window, 30 s, shared by sessions, hooks and the keeper. Past windows (`--since 48h|7d`)
  are cached by window and cost nothing when asked again. What the API cannot give is printed as NOT MEASURED.
- Verdict vocabulary (fixed, for small models): MOVING, WAITING FOR RUNNERS, STUCK WITH PROOF, RED: own fault,
  RED: not proven, STALE n days.
- LONG HORIZON: nothing acts on time alone. STUCK needs proof (runner gone, no log progress after the job's own timeout,
  or GitHub says failed). Otherwise WAITING plus how long. Cancel is never offered for a queued run.
- Actions (each logged with its reason): `rerun` (failed jobs, once per head), `update` (through the ship path), `close`
  (needs `--why` and `--carried-by N`). Hard lines unchanged: no push outside ship, no branch delete outside
  `ship prune`, no tag move.
- Verbs and aliases: `fk gh`, `fk gh pr [N]`, `fk gh runs`, `fk gh branches`, `fk gh speed`, `fk gh log RUN|PR`, `fk gh rerun`,
  `fk gh update`, `fk gh close`; all with `--json`, `NEXT:`, `--help` examples.

## 6. Order of PRs

1. This audit.
2. `fk gh pr` and `fk gh log` (core, cache, verdicts, fake-`gh` fixtures: busy, queued, red, conflicting, stale,
   rate-limited, not logged in, unreadable log; `fieldkit mutate`).
3. `fk gh runs`, `fk gh branches`, `--since`.
4. Actions: `rerun`, `update`, `close`.
5. Merge: old commands become thin aliases; keeper and hooks read the cached core.
6. Rules line ("GitHub state: fk gh, never a hand-made script") via `rules/rules.yaml`, `fk sitrep` section, router hint.

Phase 0 (job T-20261212-032250, `fk ci now`: slots, queue, verdict line) was still running when this audit was written;
step 2 builds on it once merged and does not repeat it.

## 7. Status (2026-12-12): what is built

| PR | What |
|---|---|
| 1163, 1164 | `fk gh` sitrep (slots, queue, verdict line), `fk gh pr`, `fk gh log` (reviewed, fixed, merged) |
| 1165 | `fieldkit/github/ghcore.py`: one reader (ETag cache, rate ledger, reserve), every reachable repository |
| 1167 | `fk gh runs`, `fk gh branches`, `fk gh --since 48h\|100h\|200h\|7d` |
| 1168 | `fk gh rerun`, `fk gh update`, `fk gh close`: proof-only, once per head, logged to `state/ghnow/actions.jsonl` |
| 1169 | the rules line, the router hint, the CI board's main runs through the cached core, `ship doctor` points to `--since`; a red rollup past the first 100 checks is never GREEN |
| 1175 | main, tag and schedule runs never cancel each other (own concurrency group) |
| 1176 | `sync --apply` takes the newest commit whose required checks are green, however deep (I-76) |
| 1177 | `zero send` to a busy session queues the note; never a second worker (I-75) |
| 1178 | pip cache keyed on the dependencies, only main saves; `fk gh cache` and its logged prune; cache line in `fk gh` |

API cost of `fk gh` itself: the first read 165 calls, the next 19 calls plus 150 free answers from the ETag cache (a
304 does not count against the limit). A 48 h look-back: 1593 calls the first time, 90 when asked again (finished
runs' jobs are kept on disk; they never change).

## 8. Throttling audit (2026-12-12)

What slows a months-long unattended run, measured from `fk gh`'s own cached reads (Gorilla.Fieldkit, 48 h, 217 pull
request runs and 68 main runs after the fast path landed on 11 Dec 11:30 UTC).

Throughput: 68 merged per day (136 in 48 h, 172 opened, 32 closed); `ship numbers` (7 d): 40 merges per day, 0.1 min
from green to merged, conflict share 0.7. Runs: 287 success, 197 failure, 139 cancelled (cancelled = superseded
pushes; who cancelled is NOT MEASURED, GitHub does not say). Re-runs: 26 of 58 passed (flaky share 45 %).

Queue: median wait 2.3 min, p90 11.8 min per pull request job; main 2.0 / 9.2 min. Main red to green: median 49 min
over 8 red spells.

API: the account used 705 core calls in the first 33 min of the current window (about 1270 per hour, every session,
the keeper and ship together); the ledger shows about 384 REST and 79 GraphQL per hour over its 2 samples. The limit is
5000 per hour; `ghcore.guard` stops a read under 100 left.

| Item | Measured | Setting or code | Fix |
|---|---|---|---|
| Required checks, up-to-date rule | ruleset "main" requires `test (ubuntu-latest)` and `test (windows-latest)`; strict is **off** | ruleset | none: strict on would force every PR behind main to re-run (one merge re-runs every open PR) |
| Merge queue | not offered on a user-owned repository | GitHub plan | none; `fk train` is the queue |
| Update branch button, auto-merge, delete on merge | `allow_update_branch` false, auto-merge true, delete on merge true | repo settings via `ship doctor` | none; `fk gh update` uses the compare API (behind_by), since `mergeable_state` says "behind" only under strict |
| Concurrency | a new push to a PR cancels its old run; before 1175 GitHub also cancelled a pending main run when a newer one queued (4 of 12 main runs) | `concurrency` in every workflow | fixed in 1175: a main, tag or schedule run has its own group (`github.run_id`), so none replaces another |
| Timeouts | PR shard 25 min (main 120), test step 10 min (main 90), selection 10 min | `tests.yml` | none: a hang ends within 25 min on a PR |
| Jobs per run | PR 28.9 Linux + 26.8 Windows + 0.8 macOS jobs, 77.8 job-minutes; main 23.8 + 20.8 + 0.7, 57.6 min | `.github/ci.yaml` budget 16 + 16 shards, target 180 s | see the next row |
| Shards against slots | 48 h, 148 green PR runs: 25+ shards wall median 11.2 min, slowest shard 5.1 min, shard queue median 0.1 min; 11-16 shards 8.9 / 3.9 / 0.5 min; 0-4 shards 4.1 / 1.6 / 0.0 min. Main (65 runs): 25+ shards 20.8 min wall, slowest shard 5.1 min | `.github/ci.yaml` `budget` 16 + 16 (data), `target_seconds` (owner decision O-CI2) | decided (part 2, 12 Dec): keep 16 + 16. The shard queue median is at most 1.1 min in every band, so slots are not short; the shards are under half of the wall time (the rest is selection, e2e and coverage around them). A smaller budget makes every full run longer and frees slots nobody waits for. No owner setting is needed. Re-measure with `fk gh --since 7d` |
| E2E fan-out | before 11 Dec 11:30 about 60 one-card e2e jobs in 40 % of PR runs; after, 0 to 6 (only the scripts the PR changes) | `.github/ci_e2e.py` (fast path G3) | fixed already; every e2e still runs on main and nightly |
| Actions cache | before: 146 entries, 10.0 GB (10.8 GB on 11 Dec), all setup-python `cache: pip` keyed on the whole pyproject.toml, one copy per PR scope (8.3 GB in PR scopes); after: 1 entry, 0.1 GB | `.github/actions/pip-cache` | fixed in 1178: the key is the dependency list and Python version, only main saves, PRs restore; `fk gh cache prune` removed the 145 orphan entries (9.9 GB, each logged in `state/ghnow/actions.jsonl`); `fk gh` shows the cache line |
| Artifact retention | repository default 90 days (the maximum); the workflow sets 7 days (selection) and 1 day (durations) | repo setting, `tests.yml` | none needed for throughput; 20 575 artifacts count against storage only |
| Path filters | the selection job picks the covering tests; a docs-only PR runs about 4 jobs | `ci_tests.py`, `ci plan` | none |
| PR behind main | strict off, so a behind PR merges on its own green; the keeper updates only on conflict | keeper `behind_update` | none |
| `sync --apply` sees about 10 commits (I-76) | the newest green commit was 25 below the tip | `fieldkit sync` | fixed in 1176: no walk cap; green means the ruleset's required checks |
| `zero send` starts a duplicate headless job (I-75) | the cost guard started a headless Follow-up job for a live, busy session | `fieldkit zero send` | fixed in 1177: a busy session, or a live holder of its folder, gets the note queued ("queued for a busy session"); no second worker |

## Don't be a cunt: the no-sabotage check

No job on GitHub types its own number of machines: the number comes from the owner's measurement (`fk gh limits`), and a number that makes work wait needs its paper (who, when, what was measured). Why it exists, in plain words: [DONT-BE-A-CUNT.md](DONT-BE-A-CUNT.md); for developers: [DONT-BE-A-CUNT.developer.md](DONT-BE-A-CUNT.developer.md).

## Why is a job held: `fk why-held` (row G19.230)

A job on GitHub that does not end is WAITING (queued), RUNNING, HELD or GONE. `fieldkit gh why RUN-or-PR [--repo FOLDER] [--json]` (short name `fk why-held`) reads the jobs of the run (one call; a run of 100 jobs or more is read page by page) and the annotations of all its running jobs (one GraphQL query for each 100 running jobs). A sibling is a finished job of the same matrix on the same system; a skipped or cancelled one does not count. The end time comes from the job's own entry in the workflow file of the checkout: `FIELDKIT_STEP_BUDGET_S` of the step that sets it (the test step of the shards in `.github/workflows/tests.yml`) and the job's `timeout-minutes`, whichever ends first. A job that fits no entry, or a job of another repository, says `end time not known`. HELD means older than three times the slowest finished sibling, past the step budget or its own time limit, or a GitHub error (`::error title=test part N/M held::`) on the job. A held job prints the error words, the step, the age, the siblings' times, the bound passed and the clock time at which it ends by itself. When the annotations could not be read, the line says `annotations NOT CHECKED: <GitHub's words>` and the exit is 1, unless another sign says HELD. Exit 0 nothing held, 3 HELD, 1 NOT CHECKED. It only reads: the rule LONG HORIZON still forbids ending a job on time alone. `fieldkit ship ci-wait` (a pull request or `--run ID`) and the merge train print the same line once per job, at most every five minutes.
