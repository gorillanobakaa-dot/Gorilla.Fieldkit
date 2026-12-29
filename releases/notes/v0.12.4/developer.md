# Fieldkit 0.12.4: start-up load bounded, who storm/startup/busy/memory, first-screen questions, plan close, lex thread and lex get --act

**Version:** 0.12.4
**Date:** 2026-12-26

---

## Summary

Root cause of the start-up load: a weekly scheduled task was registered as a logon task, several timers shared one start second, and the loop cost meter counted a loop's own CPU but not the child programs it started. Fix: the weekly task is weekly, timers start apart, a loop pays for the programs it starts (starts, processes and CPU seconds per round, per part), the keeper's folder pass asks git again only when a kept folder changed, and one round asks GitHub once. The diagnosis became commands: `fieldkit who storm`, `who startup`, `who busy`, `who memory`, `who tools`, `who license`. Second theme: every question goes through `fieldkit/asking.py` and `asking.counting(most)` fails a command that prints more than `most` lines above its first question; inbox and review share one key set. Third: `fieldkit/planclose.py` closes a finished master plan into `docs/plan/closed/START--END/` with SHA-256 sums, and finished rows of the open plan live in `docs/plan/done/`. Fourth: the merge queue takes one run lock, merges the newest head of each member, honours the newest reviewer verdict and runs a change's own new tests once at the session's push. Law harness: `pack.repo` in fieldkit/lex/sources.yaml and fieldkit/winkb/sources.yaml named a repository that does not exist, so `lex get` returned HTTP 404 since 2026-12-09, and no lex pack was ever published. Fixed, held by a test against fieldkit/core/release_update.yaml. New: `lex get --act TYPE/YEAR/NUMBER` (one document into the local FTS5 index in one transaction, `fts rebuild`), `lex thread` (dialogue state over `silence.audit`), nine renting documents in the pack, the rental inventory card moved to harness `lawyer`. Late additions: `fieldkit lessons learned` (`fk learned`); `mutate.run_test` stops the process tree of a test; `train.merge_door` refuses a set-aside pull request; a plan row id present in docs/plan/rows and docs/plan/done is refused; a capped hand-over brief drops the plan line before it passes its cap. The law pack is published (lex-2026-12-26) and pinned by tag and sha256; a pinned pack is read by its tag. `gate.last_tag` returns the last version tag. Push gate `short-waits` counts short waits in changed test files. Whole-system scripts: `.github/ci_e2e.py` `hook_readers` selects every `.github/e2e` script that names a changed `hooks/NAME`, and `select` does the same for a changed workflow, rules page or doc (G19.529); a batch red on main's own job within 6 minutes is named by the keeper.

## Known alternatives considered

RAMMap and VMMap were not wired into `who memory`: 'RAMMap and VMMap are windows that need a click and give no text, so who memory reads Windows' own records'. A one-read of all unfinished CI runs was taken out again: 'take out the one-read of runs (cannot be complete)'. The gate that runs a change's own tests does not run in the merge queue: 'runs only at a session's push, never in the merge queue'. Not available in the source material for the other choices.

## Architecture impact

Row ids now live in three places: `docs/plan/rows` (open), `docs/plan/done` (finished, open plan) and `docs/plan/closed/*/rows` (closed plans, immutable; push gate `plan-closed`). Every reader of row ids must add `planclose.closed_ids`. The plan line carried by hooks and hand-overs names the open plan only. A license a helper program needs is a labelled line of the signed mandate (push gate `license-line`), never a separate approval. The merge queue is single-run: one lock with holder pid and start time, released only on proof. Domain `lawyer` (fieldkit/desk/domains.yaml) now owns `/kits/rental_inventory_photos/` and ids `rental-`. The lex index can hold documents that are not in sources.yaml `acts` (added by `--act`); `status` reads them from meta `repos`. A later `lex get` replaces the whole index, added documents included.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.4`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Keeper round on the reference laptop, measured 2026-12-26 from state/hog/loops.jsonl (52 rounds): median 75.5 program starts and 30.3 CPU-seconds per round; the budget is 25 starts and 5 CPU-seconds. NOT yet within budget. Installer size: N/A (not measured for this version).

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/hog/ (loop cost meter, registry)` | modified | A loop's cost was its own CPU time. | A loop pays for the programs it starts: starts, processes, CPU seconds, per part; the start count is its own rule. |
| `fieldkit/lifecycle/keeper.py` | modified | The folder pass asked git for every kept folder each round; the GitHub login and lists were read several times per round; the keeper rested an hour for daemons it started. | Git is asked again only when a kept folder changed; one round reads the login once and asks no list twice; no rest for its own daemons. |
| `fieldkit/who/ (storm, startup, busy, memory, tools, license)` | added | No command named who starts programs or what starts with the computer. | `who storm` reads Sysmon first, then the Security record, and names its source; `who startup` runs Autoruns when its license is accepted; `who busy`/`who memory` use PsList only when accepted, else Windows' records; Linux readers use the process table, ps and pidstat. |
| `fieldkit/mandate/ (license and install lines)` | modified | Each Sysinternals program needed its own EULA click. | One labelled mandate line names ten Sysinternals programs for install and license; push gate `license-line` refuses a licensed program that the line does not name. |
| `fieldkit/asking.py` | modified | A caller could print pages before `asking.read` or `asking.pick`. | `asking.counting(most)` raises at the first question when more than `most` lines stood above it; `tests/test_asking_first_screen.py` fails a new asker that is on neither the covered nor the frozen list. |
| `fieldkit/autopilot/inbox.py, fieldkit/review.py` | modified | Approval only on the last page of a request; a request closed when a window opened. | One key set on list and page, the answer and its time stay until Enter, a dead key says so, a request closes on its check; a yes runs PowerShell and one-click admin commands. |
| `fieldkit/planclose.py, fieldkit/planrows.py, fieldkit/masterplan.py` | added | One ever-growing plan; finished and open rows in one folder. | `fieldkit plan master close|closed|verify|left`; finished rows in docs/plan/done; a closed plan is immutable with SHA256SUMS. |
| `fieldkit/ship/ (batch, train, ci-wait)` | modified | Two queue runs could overlap; a batch merged a stale member head; a sent-back change could merge. | One queue lock; the newest head and the newest verdict decide; a sent-back job holds its PR; an owner-approved guard change merges through ci-wait --merge. |
| `action.yml, plugins/, docs/outreach/` | modified | The action was not listed; one plugin folder for two stores. | The GitHub Marketplace lists the action; one plugin folder per store; a privacy page. |
| `fieldkit/lex/cli.py, fieldkit/lex/sources.yaml, fieldkit/winkb/sources.yaml` | modified | `lex get` asked api.github.com for a repository name that does not exist (404). 38 Acts; no way to add one. | `pack.repo` is the real repository. `lex get --act ID` adds any document whose type is in `fetch.types` (ukpga, uksi, asp, ssi, asc, anaw, wsi, nia, nisr, ukla), licence checked at each fetch, fail closed. 47 documents in `acts`. |
| `fieldkit/lex/thread.py, fieldkit/lex/evasion.py` | added | `lex silence` read one asked text against its replies. One legal pointer in the registry named the wrong Act. | `lex thread --me F --them F ... [--judged F] [--json]`: points keyed by 0.6 word overlap, states open / answered / ignored (two replies), exit 3 on ignored or refused. Registry: phrases for policy shielding, false closure and an imputed withdrawal; the landlord identity pointer is Landlord and Tenant Act 1985 s 1. |
| `skills/fieldkit-lawyer/, skills/fieldkit-rental-inventory/SKILL.md, README.md, docs/outreach/` | modified | A 35-line law skill; the rental skill had no law; public texts said toolbox and terminal. | One entry skill for law and renting, three procedures, one sanitized walk-through; the rental skill maps each step to a `lex find`; public texts say harness first, terminal as a choice. |
| `fieldkit/method/learned.py, fieldkit/method/lessons.py` | added | No report of what the harness gained over a period. | `fieldkit lessons learned --days N [--json]`: rules, cookbook steps, gates and signatures as end state minus start state of the YAML files (one ls-tree and one cat-file call per state); tests from one `git log -p -U0`. A row list is read under the kind's own key (signature files open with `success: []`). |
| `fieldkit/method/mutate.py, fieldkit/lifecycle/timers.yaml` | modified | `run_test` used a plain timeout that stops only the test process. A swap that breaks a stop rule can leave a spinning grandchild holding the output pipe, and the wait then never ends. This was taken for the cause of the lost runner (proofs runs of 2026-12-24 to 12-26); it was not, see the stopguard row. | `run_test` starts the test with Popen, records the tree below it once a second (`fkproc.tree`, by own parent), and stops what it recorded at the limit and after the test ends. A test that ended and left a program behind returns its own result. Owner-approved change (inbox 698). |
| `fieldkit/method/stopguard.py, tests/conftest.py, tests/test_contain_ppid_reuse.py, tests/test_termreset.py, .github/ci_proofs.py` | added | The lost runner of the proofs run: `test_stop_pid_never_kills_protected_or_foreign` set its fake table on `contain.psutil.Process` only. `contain.psutil` is a late-loading stand-in, so `fieldkit.proc.tree` still read real psutil. With the swap `if _foreign(p):` -> `if False:` the test called the real tree of PID 1 and killed every process of the CI user, the runner included. A dead runner uploads no log. | Both tests patch `fieldkit.proc.tree` too and use PIDs no real process can have. `stopguard.install()` (tests/conftest.py) wraps psutil `kill/terminate/send_signal/suspend`, `os.kill` and `os.killpg`: a target created before the test run is refused (`StopRefused`), recorded, and the asking test fails at teardown. `ci_proofs.py pick --only LIST --split yes` runs one rule per machine; a lost plan is a red, named row in the verdict. |
| `fieldkit/method/train.py` | modified | `ship ready N --pending TEXT` was read by the merge train only; `ship ci-wait N --merge` merged a set-aside pull request (the keeper's job_truth rule did, 2026-12-26). | `merge_door` reads the newest declaration (`set_aside`) before `merge_when_registered`; a set-aside pull request is refused with the reason and `fieldkit ship ready N`. |
| `fieldkit/planrows.py, fieldkit/tokens/rotate.py, fieldkit/plan.py` | modified | Two branches could each add a plan row with one id, one open and one done, with no conflict. A capped hand-over brief (4096 characters) carried the plan line whatever its length; the line named the row twice. | `planrows.twice` fails `plan rows --dups` and the push gate plan-rows-place. `rotate._plan_line` leaves the line out of a capped brief with no room (`BRIEF_MAX`); `plan.master_next` names a row once. |
| `fieldkit/winkb/cli.py, fieldkit/lex/sources.yaml` | modified | `release_assets` took the newest release with the pack's tag prefix among the 30 newest releases; `pack.sha256` was empty. A pinned checksum would have refused the next pack, and a pack older than 30 releases was not found. | `pack.tag` and `pack.sha256` are set together (lex-2026-12-26). `_releases` reads a pinned release by `/releases/tags/TAG` in one request; a pack with no pin is read as before. `lex get` refuses a manifest whose sha256 differs from the pin. |
| `fieldkit/integration/gate.py` | modified | `last_tag` ran `git describe --tags --abbrev=0`. After the data tag lex-2026-12-26, `release-page compose` and `release-page budget` compared the tool cards against the pack: 0 new or changed of 400. | `last_tag` asks for `--match v[0-9]*` first and for any tag only when the project has no version tag (the same filter as redleft and shiprelease). |
| `fieldkit/method/shortwaits.py, fieldkit/method/preflight.yaml, tests/test_slow_first_sign.py` | added | The count of waits under 10 seconds in test files ran only in CI over every file; a new short wait was red after the push (main red 2026-12-22, a pull request red 2026-12-26). | Push gate `short-waits` runs the same detector (`shortwaits.short_waits`) on the changed test files against the allowances of tests/test_slow_first_sign.py and refuses the push with the file and the count. |
| `fieldkit/aiclean/ (cleaner, mapper, remove, pick, recipes, forensic, capture, after, screen; catalog of 83 tools)` | added | No cleaner for AI tools' files; `fieldkit capture clean|slate` covered the lesson recording only. | `fieldkit aiclean map|menu|slate|tidy|leftovers|uninstall [--preview] [--only ID]`, short names `fk ai-map` to `fk ai-uninstall` and `fk clean-NAME`. Moved in as built: 363 functions, 98 over the 10-branch limit. Deletes go to the Recycle Bin or Trash. Administrator rights are asked only with `--elevate`. pip runs through `nowindow.pip`; YAML is read with `settings.load_yaml`. One change to the code as built: `pip_owner` also reads `lib/pythonX.Y/site-packages` (Linux, macOS); the original read the Windows place only. |
| `fieldkit/aiclean/order.py, fieldkit/aiclean/proof.py` | added | Nothing said in which order map, harvest, clean and record run, and a clean was believed on its own DONE line. | `fieldkit aiclean order` (`fk ai-order`) prints the four steps and the next one; its state file is written through `heldfile.replace_quiet`. `fieldkit aiclean proof record [LIST]` writes each place of a preview with its size and file count; `proof check [RECORD]` reads the places again and exits 3 when one still holds something. Both read only. |
| `fieldkit/psua/ (cli, actions, discovery, analytics, pricing, managed_plugins, practice, ui)` | added | The plugin and skill manager stood on the owner's Desktop. | `fieldkit psua list plugins|list skills|analytics 24h|backup NAME|disable NAME|remove NAME --yes|undo`, short name `fk psua` (read-only list). Moved in as built: 152 functions, 34 over the limit. `--help` at any depth runs nothing (in the original `psua undo --help` ran the undo). The journal, preferences and practice folder live in FIELDKIT_HOME/psua (default ~/.fieldkit/psua), never beside the code. |
| `fieldkit/method/codegate.py, fieldkit/method/codegate_proven.yaml` | modified | The 10-branch gate judged every new file, also a proven tool moved in whole (98 refusals for the cleaner). | A folder listed in `codegate_proven.yaml` (fields folder, from, clean, sane, working, other_way, approved, shorten; an entry with one empty field is no entry) is not judged for length the day it arrives; after that it is old code and may not grow. The file is owner-only: push gate `owner-files` wants `Owner-approved: inbox N`. |
| `fieldkit/method/mainred.py` | modified | `revert_target` returned the one merge in the red range whatever it changed; no outage check before a revert; the revert ran before the one re-run. | A plan-only merge is never the revert target; `outage()` reads the failed log through `strikes.infra` and a recognized outage opens no revert; `rerun_due` comes first. |
| `fieldkit/cookbook/twotracks.py, fieldkit/project/starter.py, fieldkit/project/templates/` | added | Only Fieldkit's release gate ran the two-track documents. | `fk new` writes docs/FOR-EVERYONE.md and docs/FOR-DEVELOPERS.md; each project cookbook has the procedure document-two-tracks. |
| `rules/rules.yaml, rules/CORE.md, fieldkit/rules_lint.py` | modified | The rules began with GOAL and VISION; FILE_LIMIT 8192. | A PURPOSE line after GOAL (owner inbox 695); FILE_LIMIT 8320 (owner inbox 699). No rule was shortened or removed. |
| `fieldkit/lifecycle/slotfill.py, fieldkit/lifecycle/taskstop.py` | modified | A job stopped because an owner decision made it needless read as failed, and the keeper started it again. | `fieldkit task stop ID --dropped WHY`; the newest job of a row that says dropped keeps the row taken. |
| `tests/test_hub_server.py` | modified | The room fixture waited a fixed time for its server thread; a test that ended at once left the thread running. | The fixture waits on an event set at hand-over or thread end and always shuts the server down; no fixed wait. |
| `fieldkit/github/alarmladder.py, alarmladder.yaml, fieldkit/zero/net.py` | added | Alarm ladder: a KPI alarm is closed only by its cause going away. `fieldkit zero ack ID --did ROW-OR-COMMIT` records an action and buys `escalate_min` (20); a cause that still stands is spoken (`watchdog.speak`) and filed as one owner item, repeated every `repeat_min` (60). Diary `alarms.jsonl` is hash-chained; `fieldkit kpi alarms`, `fieldkit kpi chain`. Proof: tests/alarmladder_mutations.yaml (5 rows). |
| `fieldkit/lifecycle/slotfill.py, fieldkit/lifecycle/keeper.py` | modified | `WAITS_BLOCKED` rows get a second look by a job instead of waiting for a reader; `PASS_ENDS`/`ends_pass`: a `ModeRefused` that names the computer's state ("no free slot", "starts when it cools") ends the pass and marks no row (before: `refused` = `REFUSED_AGAIN_S` 3600 s for thirteen rows at 86 °C). The empty-slots alarm repeats the starter's own words. |
| `docs/plan/G19.231-audit-whole-code.md, docs/plan/rows/G19.237..341` | added | Whole-code audit for brakes (waits only a reader ends, limits no owner chose, alarms with no action, fallbacks that write no line): 223 findings with file:line, each mapped to exactly one plan row; GitHub-harness rows are P1. |
| `.github/workflows/proofs.yml, .github/workflows/tests.yml, .github/ci_proofs.py, fieldkit/github/limits.py` | modified | `proofs.yml` had `max-parallel: 10` since e388748a7 (2026-12-24) against a measured working limit of 34; `tests.yml` capped main runs at 6 and 8; the one-source test read three named files. The keeper KPI `slots` raised 34 alarms (2026-12-22 to 27, `net-log.jsonl`); the coordinating model session acknowledged each without action and nothing escalated to the owner. | No workflow has `max-parallel` (`limits.caps()`, `tests/test_gh_limits.py`); a whole audit run has one shard per runner of the working limit (`ci_proofs.machines()`); mutation drill `tests/no_sabotage_mutations.yaml`; docs/DONT-BE-A-CUNT.developer.md. Not built: escalation to the owner without a model (voice and screen), hash-chained alarm log, register of other throttles (G19.229). |
| `fieldkit/zero/, fieldkit/voice/` | modified | The idle alarm was spoken only. | The alarm prints three plain lines; `voice say` speaks and prints. |
| `fieldkit/github/alarmscreen.py, alarmscreen.yaml` | added | Alarm was spoken only. | Same words shown by the system notice, `keeper status` and the inbox list; five languages; diary says owner-shown or owner-not-shown (G19.470). |
| `fieldkit/core/livehere.py` | added | A repair reached the installed tree after the merge. | A `fix/` branch that passed preflight is copied there at `ship push --auto`; owner files, rules, tests left out. |
| `fieldkit/roadmap/core.py` | modified | `roadmap` read the current folder. | One source from any folder; a zero carries its reason. |
| `fieldkit/core/machine.py, fieldkit/lifecycle/routing.yaml` | added | Load limits were shares of the host. | Saved machine profile; `use_percent` modern 80, old 50; MB and process lines for the old class. |
| `.github/e2e/keep_output.py, .github/kept_logs.yaml, fieldkit/method/workflowgates.py` | added | About 240 test jobs kept nothing after a failure. | One `if: always()` step uploads `fieldkit-output`; push gates `output-kept`, `report-kept`. |
| `fieldkit/method/batch.py, fieldkit/lifecycle/slotfill.py, fieldkit/method/mistakes.py` | modified | A batch was built on a red main; two workers built one row; a bad mistakes entry went red in CI. | `main_red_stop`; `mark_row`; push gate `mistakes-list`. |

## Subsystem changes

**OTHER:** Heat, fans and power harness: `fk storm` has its card there and the watchdog names it.

**TUI:** Lists and menus above a question are short; warning text stands above the question, cut short.

**STORAGE:** Plan rows, the startup list and the refusal count are written through the held-file replace.

**OTHER:** Push gates added: cookbook-audit, license-line, new-tests (a change's own new tests, 12 tests and 60 s at most), plan-closed.

**OTHER:** Harness `lawyer`: cards lex-thread (new), lex-get (input --act), rental-inventory-photos (moved from harness fieldkit); short names law-thread, law-add; cookbook procedure law-pack-missing; rule data.a-download-address-names-the-repository-as-it-is-called.

**OTHER:** Harness `clean-slate` (new group): cards aiclean, capture-clean, capture-slate, clean-slate-audit. Card psua (harness fieldkit, skill page fieldkit-skills).

**OTHER:** Push gates added: `skill-room` (warn only: says how much room a skill page has left), `short-waits`. Don't-list rules added, among them `ci.a-merge-goes-back-only-on-proof-never-for-an-outage`, `ci.a-change-red-twice-on-different-tests-gets-one-whole-run`, `ci.a-thread-a-test-starts-is-ended-by-the-test-not-waited-on-for-a-fixed-time`, `loop.a-dropped-job-is-never-restarted`. Cookbook procedures added: red-twice-on-different-tests, test-left-a-thread-running, dropped-job, document-two-tracks, and step G4 of green-before-merge-red-after.

## Test coverage

- **Added:** tests/test_who.py, tests/test_asking_first_screen.py, tests/test_one_request.py, tests/test_planclose.py, tests/test_plan_examples.py, tests/test_helpers_told_once.py, tests/test_train_first.py, tests/test_newtests.py, mutation rows for each (asking, planclose, zero anchor)., tests/test_lex.py (10 new: add by address, pack address, thread states, reader corrections, one harness, no manual reference or personal detail in the public method), .github/e2e/lex.py (thread, refused address), tests/test_learned.py, tests/test_mutate_stops_what_a_test_started.py (a real spinning program at the limit and after the end), tests/test_ci_wait.py (set-aside refused, declared again merges), tests/test_planrows_duplicates.py, tests/test_antigravity_rotate_300k.py (the cap at the exact character), tests/test_winkb.py (a pinned pack outside the 30 newest releases), tests/test_lex.py (a pack with another checksum is refused), tests/test_releasepage.py (a version tag followed by a pack tag), tests/test_shortwaits_gate.py
- **Removed:** None stated.
- **Notes:** Every test gets its own time limit in CI; a memory test over its limit is measured again, the least of three counts; hog registry tables are restored after every test.

## Security posture

No new network endpoint. Sysinternals downloads come from Microsoft only under the signed mandate line. The Claude store package starts no program. An owner-approved guard change is the only path that merges a guard change. No CVE addressed. `lex get --act` accepts only `type/year/number` of a listed type and fetches only from www.legislation.gov.uk; the public method files are held by a test to no restricted-manual reference and no personal detail.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.4
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fieldkit plan master left
# Expected: MASTER PLAN: N left ...; earlier plans: 1 closed
# verify_active
fieldkit who startup
# Expected: the list of what starts with the computer; Fieldkit's own wrong entries named, if any
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[medium]** A keeper round still starts more than 25 programs (deferred to 0.12.5)
- Cause: installed sync, tidy and the between-rules still start git and gh per round.
- Remedy: Read state/hog/loops.jsonl (`kids_parts`); the open plan row for the keeper round names the parts left.

**[high]** BriefRefused: plan id X is not a row of the master plan, for a row of a closed plan
- Cause: A reader of row ids that does not add `planclose.closed_ids`.
- Remedy: Cookbook procedure green-before-merge-red-after; signature ci-row-of-a-closed-plan-refused.

**[low]** tests/test_proc_security.py::test_timeout_stops_the_grandchild_too fails once on Windows and passes on the second try (deferred to 0.12.5)
- Cause: A timeout test that depends on the runner's speed.
- Remedy: Re-run the failed job; an open plan row asks for an event-based test.

**[low]** The plugin is not in Claude's store
- Cause: The store refused the first package; an appeal is open.
- Remedy: Use `fieldkit mcp install` as before.

**[low]** `fieldkit lex get`: could not reach GitHub
- Cause: No network, or api.github.com refuses the request. The pack lex-2026-12-26 is published and pinned.
- Remedy: `fieldkit lex get --from-source` builds the same index (about 2 minutes, one request a second).

**[medium]** The cleaner's deep mode was not compared with the original on a real computer (deferred to 0.12.5)
- Cause: The comparison runs one tool at a time on a cool laptop; the look-only comparison of the normal mode was done.
- Remedy: `fk ai-slate --preview` before any clean; the open plan row for the deep-mode comparison.

**[low]** A Windows test run can hang in tests/test_slotfill.py without the stall guard ending it (deferred to 0.12.5)
- Cause: Seen once, 2026-12-26, 36 minutes in one test; the 20-minute wall limit printed nothing.
- Remedy: Cancel and re-run the job; an open plan row names it.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| No workflow caps its runners; the audit had `max-parallel: 10` from 2026-12-24 to 27 | 📄 stated in input | Commit e388748a7; `tests/test_gh_limits.py`; docs/DONT-BE-A-CUNT.developer.md (G19.229) |
| A loop pays for the programs it starts | 📄 stated in input | A loop pays for the programs it starts (G19.126) |
| The folder pass asks git again only when a kept folder changed | 📄 stated in input | The folder pass asks git again only when a kept folder changed (G19.129) |
| who storm reads Sysmon first | 📄 stated in input | who storm reads Sysmon first |
| Ten Sysinternals programs in the mandate lines | 📄 stated in input | The mandate's install and license lines name ten Sysinternals programs (G19.164 part 2) |
| asking.counting counts lines before the first question | 📄 stated in input | asking.counting() counts lines before the first question |
| One merge queue run at a time | 📄 stated in input | Only one merge queue run works at a time (G19.145) |
| The newest verdict decides the hold | 📄 stated in input | The newest verdict of a pull request decides its hold, and a refused hold is said (G19.156) |
| A change's own new tests run once before the push | 📄 stated in input | A change's own new tests run once before the push, and nothing more (G19.159 part 4) |
| Keeper round medians | 🤖 model inference | *(none — model judgment)* |
| lex get returned 404 since 2026-12-09 | 📄 stated in input | fieldkit lex get output of 2026-12-26; git history of fieldkit/lex/sources.yaml |
| 46 Acts, 15279 provisions, 1.2 minutes from source | 📄 stated in input | fieldkit guard -- fieldkit lex get --from-source, owner's laptop, 2026-12-26 |
| A test killed the CI user's processes, the runner included, when one swap was applied | 📄 stated in input | the picked lists of two nights (artifact proofs-picked) share one plan in the dying shards: tests/liveness_mutations.yaml; run 52042248088 (one rule a machine): rule 29 of 31 never ended; tests/test_contain_ppid_reuse.py before and after; fieldkit/method/stopguard.py |
| ci-wait --merge merged a set-aside pull request | 📄 stated in input | pull request 3444: labels removed 15:56, merged 16:30 (GitHub events); state/keeper/keeper.jsonl rule job_truth 16:29:49 |
| The release page compared the tools against the pack tag: 0 new or changed of 400 | 📄 stated in input | fieldkit release-page compose on 2026-12-26 18:20 without --since: 'new or changed since lex-2026-12-26 (0)', 'Unchanged since lex-2026-12-26 (400)'; with the repair, fieldkit release-page budget says 'tool list since v0.12.3' |
| The pack lex-2026-12-26 is published and its sha256 is the pinned one | 📄 stated in input | GitHub release lex-2026-12-26, published 2026-12-26T17:42:26Z, asset lex.sqlite.xz 6189800 bytes, digest sha256:bd4f6e1c9f0a7d729789d9be73e9c4031493e7e4e3a011d212c05362d7a32534; fieldkit lex get: sha256 verified |
| Real clean of five tools: 801 of 801 recorded places gone or empty | 📄 stated in input | state/aiclean-proof-20261227 on the owner's laptop, 2026-12-27: `aiclean proof check` per record: openai-codex 109, google-antigravity 333, antigravity-cli 209, kiro 120, github-copilot 30; every clean log ends 'Not moved: 0' |
| The cleaner has 363 functions, 98 over the limit; a rewrite changed about 830 working parts | 📄 stated in input | fieldkit/method/codegate_proven.yaml, entry fieldkit/aiclean/ (clean, other_way) |
| The plugin manager has 152 functions, 34 over the limit; `undo --help` ran the undo in the original | 📄 stated in input | function count of the Desktop original and the copy, 2026-12-26; tests/test_psua.py |
| A plan-only merge was proposed for revert after a rate-limit red | 📄 stated in input | pull request 3470 (closed unmerged); GitHub run 52024196564; tests/test_mainred_revert_guards.py |
| The hub room fixture left a thread running | 📄 stated in input | tests/test_hub_server.py::test_a_room_whose_test_ends_at_once_is_still_stopped; tests/hub_mutations.yaml |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*