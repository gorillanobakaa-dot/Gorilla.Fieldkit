# gorilla-audit

Read-only, deterministic folder and git audit (slices P1-P4 of the Gorilla.Audit proposal). No model calls except `review`, when asked for; only `audit`, `verdict` and `remote` read the network (git ls-remote and the gh CLI), and `--offline` turns that off.

Build only through emerge:

    python -m fieldkit emerge run gorilla-audit --var src=<worktree> --var exe=.exe

Commands:

- `read PATH` / `explain PATH`: inventory (files by extension, newest notes) plus every git repository's state.
- `git PATH [--since 7d]`: repository state only.
- `profile`, `doctor`: environment facts.
- `say "read this" PATH`: plain phrase mapped to a command.

`review` is off unless asked for (see below).

Git runs with `GIT_OPTIONAL_LOCKS=0`, fsmonitor off and hooks disabled, so nothing in the audited repo changes.
Exit codes: 0 fine, 1 error, 2 usage, 3 findings (unpushed, no upstream, diverged, conflicted, detached).
Add `--format json` for sorted JSON.

## Host profile and parallel work (P2)

`profile show` prints the machine, gorilla-size's `machine.json` (read, never written) and how many things run at once,
with where the number comes from. `profile calibrate [--repo R]` times 64 read-only Git calls with 1, 2, 4, 8 and all
logical CPUs, three rounds in changing order, and keeps the fewest workers within 5% of the best, for this machine
only. `--jobs N` is a ceiling. `fieldkit audit ... --guard` runs the program under `fieldkit guard`, which watches heat
and memory.

Measured on one Windows laptop (i7-1255U, 12 logical CPUs) on 2026-12-07, warm cache, one repository: 64 Git calls
took 1.91 s with 1 worker, 0.63 s with 8, 0.59 s with 12. The offline audit of that repository took 23.3 s with
`--jobs 1` and 9.8 s calibrated (medians of 3), with the same proof in every run.

No other I/O backend (overlapped reads, I/O rings, a parallel folder walk) was written or kept: none was shown to be
faster here. Not measured: cold cache, reading and hashing large files, other machines.

## Adapters to tools that exist (P4, P5)

* `fieldkit audit audit PATH --review-tools` (or `--review-tool code_review.py`): stage 8 copies the changed source files at HEAD into the run's folder and gives that copy to the review toolkit. No build file, manifest, hidden file or tool configuration is copied, so nothing of the audited project is started. At most 500 files of 1 MB and 200 findings, errors first; notes of severity `info` are only counted; what is left out is named and the stage is `partial`. It is run in Python UTF-8 mode: copies of the toolkit from before its commit acf1601 (2026-11-10) write their report in the Windows code page and stop at a warning sign (repaired in its own repository). The toolkit gets no model endpoint. Its findings (`review-tool`, P2 for an error, else P3) are candidates, not proof. Not the same as running it on the whole repository: a finding that needs the project's configuration is not seen.
* `fieldkit audit docs RUN --out DIR`: a fixed mapping (`audit-docs/1`, no model) fills the two documents of the documentation generator Fieldkit carries, one in plain words and one for a developer. If it fails, exit 3 and the run's own reports stay as they are.

## review (the model gateway, P5)

`gorilla-audit review RUN --endpoint http://127.0.0.1:PORT --model NAME`. Nothing else calls a model, and this does not without both options.

* Only a server on this computer (OpenAI-compatible, `/v1/chat/completions`). No cloud provider is built: a cloud address is refused.
* Limits, defaults 12 requests, 24,000 input and 4,000 output tokens (`--max-calls`, `--max-input-tokens`, `--max-output-tokens`). The worst case is reserved before a request (one byte is counted as one token), and a request that does not fit is not made. No retry. Use above the reservation or a failed request stops it. Findings without a note are listed as unresolved. `dry-run` makes no request.
* Sent: ID, rule, text and place of each finding, secrets redacted. No file content beyond what a finding quotes.
* The text is data. The answer can only become a note on a finding that was sent; it changes no finding, priority or report, and nothing in it is run. The notes are in `model-review/review.json`, marked as written by a model and not verified.
* The request asks for no hidden reasoning (`reasoning_effort: none`): without it a reasoning model used all 1,000 output tokens on reasoning, and the answer was refused as not in the asked form.
* Tested with a stand-in server in CI. One real trial (2026-12-07, this laptop, LM Studio): `gemma-4-26b-a4b-it`, 18 GB, loaded in 24 s; one request on 10 findings of the pilot below, 101 s, 1,065 input and 404 output tokens. By hand: 5 notes right, though they only repeat the finding; 5 wrong (they say a commit needs pushing although main already has its change). The smaller installed model (`lfm2.5-24b-a2b`, 9.5 GB) did not load.

## Pilot (P7), 2026-12-07

One real repository, read only (`Gorilla.Opencode`, `--since 14d`, with the review toolkit): 92 findings in 109 s, no model; branches, files, stashes and `.git` listing the same before and after. The first try did not finish: `git grep` with 773 patterns had used 4,500 s of processor time. The references are now searched in one pass per repository.

37 of the 92 findings were checked by hand:

| Findings | Checked | Right and useful | True but noise | Wrong |
|---|---|---|---|---|
| changed files not in a commit | 6 of 6 | 1 | 5 (tool logs, test data) | 0 |
| commits on no remote | 10 of 10 | 2 | 8 (main already has the change, by `git cherry`) | 0 |
| repository only on this computer | 3 of 3 | 1 | 2 (test samples) | 0 |
| review toolkit: possible secret | 6 of 6 | 0 | 0 | 6 (documented public client secrets; 4 in build copies) |
| plans against code | 12 of 67, every sixth | 1 | 0 | 11 (third-party changelogs, review rule texts, a commit ID, a descriptive sentence) |
| total | 37 | 5 | 15 | 17 |

Not checked in that run: the other 55 plan findings, and what the audit may have missed. The pilot of the proposal (its folder and three projects) was not done.

### What is left out now

The causes of noise found above are repaired. Nothing disappears unseen: the report has a section "Left out" with a count and a reason for each, and the stage records name up to 20.

* Documents of third-party code (`vendor`, `third_party`, `node_modules`, `site-packages`), review rule texts (`rule_docs`), changelogs and release notes are not plans.
* A repository that was only found under `dist`, `build`, `target` or `out` is a build copy; under `e2e`, `testdata` or `fixtures` it is test data. `--repo` keeps anything.
* A branch whose commits are all in `origin`'s main branch as the same changes (`git cherry`) is not unpublished. A branch with a merge commit stays a finding.
* Tool logs and test data among the changed files are one line per repository, priority 3.
* A plan line that names only a commit ID or a wildcard, or that describes and asks for nothing, is not missing code.
* The secret check is unchanged. One finding is accepted only by its ID in `.gorilla-audit-accept` in the audited
  folder, one line each: `ID-or-its-first-8-characters  why`. A line without a reason accepts nothing. Accepted
  findings are left out of the totals and listed under "Left out" with the reason. Run `audit --fresh` after editing
  the file: a resumed run keeps the stage it already has.

### Second run, same repository

12 findings in 30 s (92 before), repository unchanged, all 12 checked by hand. The 5 useful findings of the first run are all there.

| Findings | Checked | Right and useful | True but noise | Wrong |
|---|---|---|---|---|
| changed files not in a commit | 1 of 1 | 1 | 0 | 0 |
| commits on no remote | 2 of 2 | 2 | 0 | 0 |
| repository only on this computer | 1 of 1 | 1 | 0 | 0 |
| tool logs, grouped | 1 of 1 | 0 | 1 | 0 |
| review toolkit: possible secret | 2 of 2 | 0 | 0 | 2 (documented public client secrets) |
| plans against code | 5 of 5 | 1 | 1 | 3 |
| total | 12 | 5 | 2 | 5 |

The rule for release notes was added after the first of the new runs on this repository showed them, so this table is on a repository the rules were tuned on.

### Second repository, not tuned for

`Fieldkit` itself: **poor**. 729 findings in 1,410 s. Its documents name other folders, so the audit also read other repositories, among them whole Firefox source trees. An even sample of 40 was checked by hand:

| Findings | Checked | Right and useful | True but noise | Wrong |
|---|---|---|---|---|
| missing dependency | 22 | 0 | 0 | 22 (vendored Rust crates ship without their examples and benches) |
| state of Git (changes, branches, repositories) | 8 | 2 | 6 (test workspaces, a build tree, a merged branch) | 0 |
| no check was run | 1 | 0 | 1 | 0 |
| plans against code | 5 | 0 | 1 | 4 (copies of notes under `state/`, a service name, a file name) |
| review toolkit | 4 | 1 | 0 | 3 |
| total | 40 | 3 | 8 | 29 |

Of the 729, 410 are "missing dependency". Not repaired: that check reads third-party folders; test workspaces under other names count as projects; copies of notes under `state/` count as plans; the folders a document names are all audited; the run is slow. "Unchanged" was not proven for this run: other sessions and this work committed to the repository while it ran. Not checked: the other 689, and what the audit may have missed.

### Last measurement (2026-12-07, after the repairs)

`Fieldkit`, a fresh clone: 210 findings in 155 s (before: 729 in 1,410 s). The clone was unchanged afterwards. The audit
also read the working copy of the same repository that a document names, so some findings appear twice, and that copy
was in use, so it was not proven unchanged. A random sample of 40, checked by hand:

| Findings | Checked | Right and useful | True but noise | Wrong |
|---|---|---|---|---|
| commits on no remote | 5 | 4 | 1 (a snapshot kept on purpose) | 0 |
| merged branch with local commits | 2 | 0 | 2 | 0 |
| new lines that say something is left to do | 2 | 0 | 0 | 2 (a list of the words, test data) |
| plans against code | 6 | 0 | 0 | 6 (a manual or a release note read as a requirement) |
| review toolkit | 24 | 0 | 8 | 16 (safe code, test data) |
| tool logs not in a commit | 1 | 0 | 0 | 1 (the file is in a commit) |
| total | 40 | 4 | 11 | 25 |

`Gorilla.Web`, a fresh clone, unchanged afterwards: 1 finding in 6 s, a possible secret that is test data (wrong).

**What the report can be trusted for.** The state of Git (commits on no remote, changes not in a commit, stashes,
unfinished operations) was right in every sample of every repository; check whether a branch is still wanted. Do not act
on the findings about plans, documents or code review without looking: in a repository with many documents and tools
most of them were wrong. A short or empty report does not show that a repository is clean.

Windows on this laptop while counting every 20 ms: build, a 45-file run with the review tool, and both runs above
(1,400 and 99 processes) opened no console window.

## audit (the whole audit, one command)

`gorilla-audit audit PATH [--repo R ...] [--repos-under D] [--since 7d] [--offline] [--out DIR] [--fresh] [--dry-run]`
runs 14 stages, always in this order, with no model:

1. `initialize`: what is audited, from which day, and the versions of the tools.
2. `inventory`: every file with its size and time. Links are not followed.
3. `repositories`: the ones in the folder, the ones asked for, and the ones a document names by a path. Checkouts of one
   repository are one row.
4. `local-git`: conflicts, changes without a commit, stashes, commits that no branch has, commits that are on no remote.
5. `remote-git`: the branches and pull requests on GitHub.
6. `chronology`: commits, changed documents and dated lines in one timeline.
7. `requirements`: the lines of the plans, against the code they name.
8. `review`: added lines with a conflict marker, something that looks like a secret (only its kind is written), or
   something left to do. This stage is always `partial`, because no tool looks at how the code works.
9. `fieldkit`: `fieldkit integration check` for the repositories that carry Fieldkit tools.
10. `cross-project`: dependencies on another folder that is not there (Cargo, Go, npm).
11. `reconciliation`: lines ticked as done whose code is missing, and lines that are not done.
12. `verification`: the check results of exactly the current commit. The audit runs no tests.
13. `resolve`: one list of findings, P0 to P3. A branch whose pull request was merged is P3.
14. `report`: the files below.

The run is kept in `%LOCALAPPDATA%\gorilla-audit\runs` (Linux and Mac: `~/.local/state/gorilla-audit/runs`) or in `--out`,
which must be outside the audited folder and outside every repository. Files: `audit-human.md` (plain words),
`audit-technical.md`, `findings.ndjson`, `requirements.ndjson`, `timeline.ndjson`, `sources.ndjson`,
`repository-state.json`, `verification.json`, `recovery-plan.json`, `manifest.json`, `performance.json`, and `proof.json`
with the SHA-256 of the others (not of the times). The same input gives the same proof.

A stage is written before the next one starts. `resume [RUN]` continues a stopped run and uses again every stage whose
input is the same and whose file is whole. `audit` again looks anew at files, repositories and GitHub. `status [RUN]`
shows the runs or the stages, `report [RUN]` the report, and `evidence [RUN] [--finding F-..] [--limit N]` the findings.
`report` and `evidence` refuse a report that somebody changed. This finds accidents; it is not a signature.

Who acts and who learns: `git` and `gh` ask GitHub with the sign-in that is already on the computer, so GitHub sees which
repositories are asked for. `--offline` asks nobody. Nothing is sent anywhere else. Text from documents and commits is
shortened and redacted before it is kept, but paths stay as they are: read a report before you give it to somebody.

Exit 0 means that everything was checked and nothing was found. Because of stage 8, an audit that reads code ends with 3.
Not checked is written as not checked.

Not built: model modes other than a server on this computer, the distributed backend, a
release.

## relapse (which failures came back after a promise)

For a person: `fk relapse FILE`, then `fk relapse open` and `fk relapse debts`. For a program:

```
ga relapse scan PATH ... --out DIR [--parts N] [--prices FILE] [--rules FILE]
ga relapse check DIR
ga relapse debts DIR --ledger FILE
ga relapse pay ID --ledger FILE --repo DIR --commit SHA --test PATH
ga relapse rules
```

- It reads Markdown, text, jsonl, SQLite (with the `-wal` file) and zip, one line at a time. Measured on the L15: 1,023 MB in
  12.3 s with 33 MB of memory. No AI model, no network.
- The failure kinds are data: `src/relapse.rules`. Print them with `relapse rules`, change a copy, pass it with `--rules`.
- `Distinct` counts one red pull request once. Hits less than 30 minutes apart are one episode.
- A failure seen in two episodes is a debt. `pay` closes it only when the commit is on `origin/main` and changes the
  named test. If the failure returns, the debt opens again.
- `--parts N` cuts the text into N parts for N readers (people or models). `check` refuses a finding whose quote is
  not in its text.
- Limits: it counts words in a log. It cannot know why something was done, and a log that leaves out a tool's output
  hides failures.

## triage (admin: what to keep, what to recycle)

`gorilla-audit triage DIR --repo R [--repo R ...] [--repos-under D] [--plan FILE] [--json]` sorts every file in a
working folder (plans, patches, session exports, copies) into three verdicts, from git evidence only:

- RECYCLE - an exact duplicate of another file in DIR, identical to a file at HEAD of a given repository, build
  output, or a patch already applied (`git apply --check --reverse` passes).
- REVIEW - a patch that applies neither way, content committed once but no longer at HEAD, an empty file, or a
  document whose code references are at least 80% present at HEAD (likely done).
- KEEP - everything else, including every file inside a git checkout found in DIR (judge a checkout as a whole with
  `gorilla-audit status`, so a plan can never hollow out a working tree).

The binary never deletes. `--plan FILE` writes the RECYCLE paths, one per line; the owner recycles them with
`fieldkit size recycle` (undoable). Exit 3 when anything is RECYCLE or REVIEW. All document references are looked
up with one `git grep` per repository, so a folder of about 800 files takes seconds.

## remote (local branches against GitHub, PRs, CI, quality)

`gorilla-audit remote --repo R ... [--repos-under D] [--offline] [--json]` compares every local branch with the
remote as it is now (`git ls-remote`, not stale tracking refs) and with the repository's pull requests (`gh pr list`):

- state: SAME, LOCAL-ONLY, LOCAL-AHEAD, REMOTE-AHEAD, DIVERGED, REMOTE-UNFETCHED, plus remote-only branches,
  stashes and worktrees.
- quality, from evidence only: MERGED (already in the default branch), GOOD (CI green, tests touched, no markers),
  RISKY (no tests touched, or no CI), UNFINISHED (wip/draft/not proven markers in commit subjects, or TODO lines
  added), UNKNOWN. The facts behind each grade are printed on the row.

The full pull request list is read without checks; the CI rollup is read for the newest 60 (or 20) only, because
GitHub answers HTTP 504 to the rollup of hundreds at once. A note says when that happened.

## matrix (requirements reconciliation)

`gorilla-audit matrix SOURCE ... --repo R ... [--out FILE.md] [--json]` pulls requirement lines from plans and
briefs (checkboxes, must/should lines, items under requirement or acceptance headings) and checks the code
references in each against HEAD of the repositories. Status words are the brief's own: Implemented but unverified,
Partially implemented, Not started, Unable to verify (no code reference to check). A checkbox ticked as done whose
references are absent is flagged CLAIMED DONE, NO CODE FOUND. Nested git checkouts inside SOURCE are skipped.

## verdict (decide every file: recycle, keep or review)

`gorilla-audit verdict DIR --repo R ... [--installed DIR ...] [--fetch] [--offline] [--out FILE.md] [--plan FILE] [--json]`
searches each file in DIR against local main, GitHub main (with `--fetch` it fetches first), every unmerged local and
GitHub branch (newest 60 per repository), open pull request heads, and installed program folders. A patch is judged by
its added lines (verbatim, trimmed, 15 characters or more); a document by its requirement lines and the names they cite.
Verdicts: APPLIED or DONE (on main) -> RECYCLE; WAITING-MERGE, INSTALLED-ONLY, NOT-APPLIED, OUTSTANDING -> KEEP;
PARTIAL, LIKELY-DONE, NO-CONTENT, NO-REFS -> REVIEW. `--plan` writes the RECYCLE paths for `fieldkit size recycle`.
SUPERSEDED -> RECYCLE: the code a patch removes is gone from main (90% or more) and main changed its files after the
patch was written (local HEAD and the last-fetched GitHub default branch), with no copy on a branch or installed: the
code was rewritten another way. A patch that only adds new files has no old code to check and stays NOT-APPLIED.
Exit 3 when any file is KEEP or REVIEW.


Deploy check: each `--installed` directory is paired with the `--repo` whose folder name it contains. When its newest file is more than a day older than that repository's newest commit on main, the report notes that what runs may not be what main holds.

## sweep (sort a folder by facts, no model)

`gorilla-audit sweep DIR --repos-under ROOT [--installed DIR ...] --out report.md --plan recycle.txt`

Every file is hashed as a git blob (raw bytes and CRLF-to-LF). A file whose bytes are a blob reachable from any
ref of any repository found, or a file in an installed program, is IN-GIT or IN-INSTALLED; compiler output is
BUILD-OUTPUT; repeated bytes are DUPLICATE; empty files are EMPTY. All of those go to `--plan` for
`fieldkit size recycle`. Only UNIQUE files are kept for a human or a model to read. Exit 3 when anything is kept.

## Capability matrix (proposal P0, checked against `main.rs`)

| Phase | In this engine | Reused from Fieldkit, not rebuilt | Gap |
|-|-|-|-|
| P0 discovery | `profile`, `doctor`, `deps`, [LINKED.md](LINKED.md) | `fieldkit tools find` | candidates' interfaces not run |
| P1 scanner | `read`, `explain`, `sweep`, `audit` (checkpoints), shared host profile | `fieldkit size` | per-volume settings are not used |
| P2 broker | `profile calibrate`, one worker limit, `--jobs`, a memory ceiling (one worker per GiB of recorded RAM) | `fieldkit guard`, the governor | no other I/O backend; live memory pressure is left to the governor |
| P3 git evidence | `git`, `remote`; stash and remote-failure fixtures in CI | `fieldkit ship audit` | none known: bare, shallow, partial and SHA-256 repositories have e2e fixtures (a bare one is found by a folder read, state `bare`, not a finding) |
| P4 documents | `matrix`, `verdict`, `triage`, `convert`, `sessions` | `fieldkit session-review` | adapter to the review toolkit (`--review-tool`); no other review adapter |
| P5 reconciliation | `audit`, `report`, `evidence` | the documentation generator | adapter for that generator (`fieldkit audit docs`); other model modes (`review` has a local one, with budget refusal) |
| P6 integration | emerge recipe `gorilla-audit`, `install` | `fieldkit ship gh-release` | release (held), hooks and cards |
| P7 pilot | the section "Pilot (P7)" above: one real repository, 92 findings, 37 checked by hand | none | the proposal's folder and three-project pilot was not done |
| P8 distributed backend | none, dropped (2026-12-19) | `fieldkit many`, `fieldkit peers link`, `fieldkit task start --on` | a network backend would add RAM and a service on 2-core, 4 GB machines; Fieldkit already offloads the work |

`review` needs `--endpoint` and `--model`; without them it exits 2.

## The ready-made copy (no Rust on the computer)

A computer without cargo uses the copy in `fieldkit/desk/audit_bin/` (Windows x64, static Linux x64, macOS x64 and arm64),
checked by SHA-256 and by a fingerprint of these sources (`fieldkit/desk/auditbin.py`). A branch push that changes this
folder starts `.github/workflows/audit-binaries.yml`; `fieldkit emerge run gorilla-audit-packaged` then brings that run's
four programs into the folder for the same pull request. `fieldkit/desk/audit.py` tries the ready copy last.
