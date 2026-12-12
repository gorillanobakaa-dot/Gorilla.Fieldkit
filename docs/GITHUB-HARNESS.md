# GitHub in the harness: audit and the one tool, `fk gh` (plan item W3)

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
| `ship batch *` (`method/batchwatch.py`, `train.py`) | PRs behind each other, CI | joins PRs into one | ~3 + per PR | keeper, dispatch | `fk gh pr` queue part |
| `dispatch` (`method/dispatch.py`) | queued PRs, CI | merges via the train | uses `Client` (reserve 1500) | sessions | `fk gh` queue view |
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

1. Three readers of the same PR checks (`ship watch`, `batchwatch`, `dispatch`) each decide freshness on their own. One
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
- Verbs and aliases: `fk gh`, `fk gh pr [N]`, `fk gh runs`, `fk gh branches`, `fk gh log RUN|PR`, `fk gh rerun`,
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
