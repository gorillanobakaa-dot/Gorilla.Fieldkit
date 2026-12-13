# Action plan: terminal sessions, Gorilla OpenCode, cookbooks and the open review work

Owner order, 2026-12-08: put all the open plans into one, work on it, and do not lose it when a session rotates.

This file is the one plan. It covers rows P53 to P59 of `docs/HARNESS-PLAN.md`. The older plans listed at the end are
sources: read them for detail, do not work from them.

## How a session works from this plan

1. Find the first step below that is not `DONE`. Read only that stage, not the whole file.
2. Check live state first: the branch, the pull request, and whether another session has the work. Finish existing code; do
   not write it again.
3. One stage is one or more small pull requests. Every bug gets a test that fails on the old code (`fieldkit mutate`).
4. Change the step's state **in this file, in the same pull request** as the work. `DONE` means merged and installed,
   with the pull request number.
5. When the session rotates, hand over with the same job ID and this file:
   `fieldkit rotate handover ... --job-id unified-action-plan --plan-file docs/P53-ACTION-PLAN.md`
6. Tests run in GitHub CI. Builds go through `fieldkit emerge`. No release until every stage is done, unless the owner
   orders one.
7. A question only the owner can answer goes to `fieldkit inbox add`. Then continue with the next step.

States: `TODO`, `STARTED`, `DONE`, `OWNER` (only the owner can do it).

## Order

| Stage | Row | What the owner gets | Depends on |
|---|---|---|---|
| A | P53 | Sessions stop getting wrong rotation orders; the work always continues somewhere visible | nothing |
| B | P54 | Gorilla OpenCode shows everything it can do, and continues long work in the same window | B2 after B1 |
| C | P55 | Every project, present and future, has the same kind of cookbook inside Fieldkit | nothing |
| D | P56 | Gorilla.Web finished | nothing |
| E | P57 | The remaining small items, then one real test of everything | A to D |
| F | P58 | Each project in one place, fewer overlapping tools, and a written answer to "is it ready for other people?" | F1 to F3: nothing; F4 after C; F9 last |
| G | P59 | The qwen.4 trial findings fixed: no lost answers, fewer tokens, commands that work while the agent works, readable screens, `/find` in English | G0 first; G1 and G2 before the rest |

Owner, 2026-12-09: stage G goes first, then the open steps of B to F.

Work in this order. B, C and D touch different files from A, so a second session may take one of them, but only if the
owner asks for parallel work.

## Stage A: rotation (Fieldkit, row P53)

Steps A1 to A4 are merged (PRs 915, 917, 918, 919 and 920) and installed on the Windows laptop on 2026-12-08, with the
Antigravity guard 2.2.0. Checked there on real data: the newest Gorilla OpenCode session is found, 82,071 tokens, level OK.
NOT verified: a live rotation of Claude Code in a terminal and of `agy` (E9), the end of the message loop in a real `/goal`
session, a real Antigravity compaction, and the Linux computer.

The test: a real Gorilla OpenCode session ran for 21 minutes with Fieldkit: one request, 70 model calls, 82,071 tokens at
the last call. Fieldkit's own rule says OK. It ended because the provider's quota ran out. On the way it was shown
rotation orders that belonged to other sessions.

Rules this stage must keep:

1. A session is told only about itself.
2. In a terminal, no session is blocked until its successor is confirmed running. If the start fails, the old one goes on.
3. An application is never told to do something it cannot do, or to start a different application.
4. The owner always sees where the work went: the same window, or a window with a name.
5. An unknown application gets advice, never a block.

### A1. Finish the Antigravity repairs already begun

Worktree `Fieldkit-antigravity-rotation`, branch `fix/antigravity-rotation-economy`. On 2026-12-08 it had 10 changed
files and **no commit**. That work is saved in PR 915.

| Step | What | State |
|---|---|---|
| A1.1 | The budget share uses each application's own limits (`tokens/budget.py`) | DONE: PR 915 |
| A1.2 | Economy sessions may use cheap read-only search helpers again. Check the text against `lifecycle/subslots.py`: Claude Code runs 1 at a time (a second only when the owner opens it); 3 starts is the Antigravity rule | DONE: PR 915 |
| A1.3 | `rotate check --newest` finds the live session; sessions already rotated are not listed | DONE: PR 915. Only a confirmed successor retires a session |
| A1.4 | The handover stops growing: earlier work is capped, and the brief is not stored twice | DONE: PR 915 |
| A1.5 | The lifecycle rules are not repeated in an Antigravity brief that already has them | DONE: PR 915 |
| A1.6 | A successor reads only its current step of the plan, not the whole plan again | DONE: PR 915 |
| A1.7 | Folder, branch and commit are in every handover; `rotate handover` accepts `--cwd` | DONE: PR 915. Antigravity transcripts were read as Claude Code ones |
| A1.8 | Antigravity limits: warn at 350,000, rotate at 400,000 tokens, read from one place | DONE: PR 917 |
| A1.9 | Compaction in Antigravity is recognized | DONE: PR 917. NOT verified live: none of the newest 60 sessions was ever compacted |
| A1.10 | Pull request links and honesty checks look at the current session only | DONE: PR 917 |
| A1.11 | A rotated Antigravity session that was running `/goal` does not repeat its message in a loop and use the processor | DONE: PR 917. The real session wrote the message 3,038 times. NOT verified live: the next rotation of a `/goal` session shows it |

### A2. Stop the wrong messages

| Step | What | Proof | State |
|---|---|---|---|
| A2.1 | `rotate.preflight_check()` reports only the calling session; caller unknown: it says nothing about rotation | one caller OK, another session ROTATE: the other is not in the output | DONE: PR 918 |
| A2.2 | An unreadable rotate mark: the refusal names this session (`rotate check --session ID`), and that command writes the mark. Marks are written to a temporary file and renamed | a damaged mark is repaired by the one command shown | DONE: PR 918 |
| A2.3 | `start_text()` uses the real name `gorilla-opencode`. Today it falls back to "start a fresh `claude`" | no adapter except Claude Code gets `claude` | DONE: PR 918 |
| A2.4 | A locked `agy` session names the terminal window, not "the left sidebar", when the successor is a terminal. Also check that `agy` in a terminal does not open its successor in the IDE | one test for each place | DONE: PR 918. NOT verified live with a real `agy` rotation |

### A3. Read the right Gorilla OpenCode data

| Step | What | Proof | State |
|---|---|---|---|
| A3.1 | One function finds the data folder by Gorilla OpenCode's own rules (`internal/dataroot`: the `.migrated` marker, then an XDG redirect). Used by `tokens/session_cost.py`, `buildh/recorder.py`, `session_review.py` and `handoff.py`. Today three of them read the folder used before the move to `~/.gorilla-opencode` | tests for moved, not moved and redirected; live: the newest session is found | DONE: PR 919 |

### A4. One table: what each application can do

| Application | When the session is too long | The old session |
|---|---|---|
| Claude desktop, Antigravity IDE | new session in the sidebar | superseded or archived, after the new one is confirmed |
| Gorilla OpenCode | summary in the same window; the work goes on | there is none: it is the same session |
| Claude Code in a terminal | its own summary; only the dollar limit opens a new terminal window | locked after the new window is confirmed |
| `agy` | new terminal window | locked after the new window is confirmed |
| Codex, Kiro CLI, anything unknown | advice only | never blocked |

| Step | What | Proof | State |
|---|---|---|---|
| A4.1 | This table as YAML, one row per application and place. `start_text()`, `can_compact()` and the stop read it | every adapter has a row; an unknown name is never blocked | DONE: PR 920 |
| A4.2 | Gorilla OpenCode gets no handover order and no block | a 400,000-token session: no handover text | DONE: PR 920 |
| A4.3 | Claude Code in a terminal, at the dollar limit: a named window opens with the brief. Reuse `launch_visible_argv()` | launch tests per system; live on Windows and Linux | DONE: PR 920. NOT verified live: E9 |
| A4.4 | The lock comes after the successor's first record | the start fails: the old session can still run tools | DONE: PR 920. NOT verified live: E9 |

### A5. Antigravity sessions fill up too fast

The owner, 2026-12-08: Antigravity starts far too many sessions; the same code works well on Claude. Measured that day: one
job used 8 rotations, each at about 300,000 tokens. Session `5a82dc6a` was full after 38 calls and 5 minutes. Claude Code
summarizes itself, so context alone never rotates it; Antigravity is rotated on context. A1 raised the line to 400,000 and
made the brief smaller, but did not change what fills the session:

- `5a82dc6a` made 91 file reads in 38 calls. 41 tool results over 8,000 characters were 531,000 of 751,000 characters.
- Its successor `35937af5` had read 42 files when measured; 35 of them had been read by the session before it.

Measured over nine sessions of that job (603 reads, 4.41 million characters): lines repeated inside one session about 0 %;
lines an earlier session of the job had already read 45 %, and 86 % in the last one. The last handover of `5a82dc6a` says
"No files edited": it filled up reading for every open item, and what it learned did not reach the next session.

| Step | What | Proof | State |
|---|---|---|---|
| A5.1 | A `read_file` or `view_file` of more than 8,000 characters is answered with the outline of the file and its line numbers; a narrower read passes, and walking through one file in pieces is refused once (`fieldkit/antigravity/reads.py`, guard 2.3.0) | `tests/test_antigravity_reads.py` | DONE: PR 926, installed 2026-12-08 (`8902c1a103`, guard 2.3.0) |
| A5.2 | The handover takes `--learned` (file, lines, finding) and the brief carries it, what earlier sessions of the job learned, and the files the last one read. The brief tells the successor to finish the first item before it reads for the next | `tests/test_antigravity_reads.py`; the share read again is measured in A5.3 | DONE: PR 926, installed 2026-12-08 (`8902c1a103`, guard 2.3.0) |
| A5.3 | Measure a real job again: calls and minutes per session, tokens per call, files read again | numbers next to the ones above | DONE (2026-12-08, guard 2.3.0): session `81b14a8b` ran 124 calls to 230k peak with 0 rotations (vs `5a82dc6a`: 305k in 38 calls); 54 reads / 198k chars, 0% same-session re-read, 8% earlier-session re-read (vs 45% chain / 86% last session before PR 926); 4 oversized reads denied (`READ TOO LARGE`), 0 `read_file` results > 8k (max 7,416 chars); `learned` on a post-07:01 handover not yet observed (`81b14a8b` did not rotate) |

## Stage B: Gorilla OpenCode (row P54)

### B1. The user can see what the program does, and it stays that way

Every slash command is in `/help`, and tests enforce it. Keyboard shortcuts and automatic behavior have no such test. A
checklist exists (`gorilla-opencode doctor features`), but CI does not run it, and it checks a new tool only when somebody
types its name.

| Step | What | Proof | State |
|---|---|---|---|
| B1.1 | `/help` gets a "Keys" group, generated from the real key bindings (Ctrl+N new session, Ctrl+S switch session, and the rest) | a key without help text fails a test | DONE (Gorilla.Opencode PR #185, #193) |
| B1.2 | `/help` gets "Happens by itself": automatic summary, old tool output left out, and others. Each line names its setting | an automatic behavior without a line fails a test | DONE (Gorilla.Opencode PR #185) |
| B1.3 | Compare every screen with the code once: `/help`, `/arsenal`, `/context`, `/settings`, `/hooks`, `/helpers`, `docs/COMMANDS.md`. Fix each missing or old line | the list, with a result per line | DONE (Gorilla.Opencode PR 219, NOT verified until merged and released): `gorilla-opencode doctor features --list` prints 131 features, one result per line, all OK. Found and fixed: the AI's 25 tools were on no screen (new /help group "Tools the AI can use", each with when it asks first); docs/COMMANDS.md lacked the Keys, Happens by itself and tools groups. Not fixed here: 11 old model names in historical docs (the model checklist's job, not a screen) |
| B1.4 | The checklist finds commands, keys, AI tools, built-in programs and settings by itself, and covers every screen in B1.3. Something left out on purpose needs a written reason | one failing test per kind | DONE (Gorilla.Opencode PR 219, NOT verified until merged): rules.yaml `inventory` finds commands, keys, AI tools, built-in programs, settings, hook events (/hooks) and helper roles (/helpers); left_out needs a written reason; `TestEachKindFailsWhenItsScreenLeavesAFeatureOut` (one subtest per kind), `TestTheRealTreeShowsEveryFeature`. /settings, /context and /arsenal draw from the registry itself |
| B1.5 | CI runs the checklist on every pull request; the release recipe runs it before the build | a hidden feature cannot be merged | DONE (Gorilla.Opencode PR 219, NOT verified until merged): ci.yml step "feature checklist" on every PR whatever the diff touches; the release recipe's test stage runs the whole suite, which includes it; `TestCIRunsTheChecklistOnEveryPullRequest` fails if the step goes |

### B2. Long work continues in the same window

Gorilla OpenCode already summarizes a long conversation by itself and keeps the same session. It does so only after a
finished answer, at 85% of the usable window. One long request can fill the window first and end with an error.

| Step | What | Proof | State |
|---|---|---|---|
| B2.1 | Check the size after each tool step. Over the limit: summarize between two steps and continue the same request. No tool call is left without its result | small window, long request: it finishes | DONE (Gorilla.Opencode PR #186, #189, #193) |
| B2.2 | The summary carries, word for word: the request, plan path, folder, branch, changed files, done, next. Reuse the brief that `/resume` already writes | unchanged after two summaries | DONE (Gorilla.Opencode PR #186, #189, #193) |
| B2.3 | The limit is the lower of 85% of the usable window and a fixed number, a setting, first value 150,000. Measure it: a summary is also a model call | tests for a 15,000 and a 1,000,000 window; the cost before and after | DONE (Gorilla.Opencode PR #186, #193) |
| B2.4 | A failed summary loses nothing and is not repeated in a loop | a test with a failing provider | DONE (Gorilla.Opencode PR #186) |
| B2.5 | One visible line: summarized from X to Y, same session, work continues. It has its line in `/help` (B1.2) | screenshot; the same in `--plain` | DONE (Gorilla.Opencode PR #186, #193) |

This is Gorilla OpenCode's own code and works without Fieldkit. It does not start W10, which the owner holds.

### B3. A conversation that is easy to read

Owner, 2026-12-08: give Gorilla OpenCode the same clean structure, spacing and alignment as Antigravity CLI (two-column layout, single-line grouped steps, hidden successful tool output with `/expand` and `/fullview`, prose capped ~100 cols, tables/checkmarks/quotes/user color).

| Step | What | Proof | State |
|---|---|---|---|
| B3.1 | Two-column layout, grouped steps, `/expand`, `/fullview`, `/help` entries, golden tests at 40/80/160 cols (color + no-color) | PR 183 (`cf175e20`, CI green), built via `fieldkit emerge`, installed with backup, before/after in `state/coordination/opencode-layout/` | DONE (PR 183) |
| B3.2 | Visual check and fixes in a real terminal window (not `--plain`) against `wanted/10.png`–`14.png`: tables, check marks, colored bullets, quotes, user text color | screenshot in `state/coordination/opencode-layout/` | PARKED (2026-12-11): the only way to photograph a real (not `--plain`) window is the release-screenshots-of-a-tui recipe, which takes the foreground from the person at the keyboard, needs an unlocked screen and a live model reply; not done unattended. Inbox item filed |

## Stage C: one kind of cookbook for every project (Fieldkit, row P55)

Owner, 2026-12-08: all cookbooks become YAML files in Fieldkit, and every future project uses the same form. This stage
finishes P41d for the projects named here.

Today Firefox has it (`fieldkit/firefox/cookbook.yaml`, `fieldkit firefox next`). Gorilla OpenCode and the kernel point to
a `CLAUDE.md` that is not in Fieldkit, so a new user does not get it.

| Step | What | Proof | State |
|---|---|---|---|
| C1 | One schema: procedures made of steps. A step has an id, one sentence, one command, one check, the systems it runs on, and the next step. Start from the Firefox file and `fieldkit/method/workflows/`; do not invent a third form | the schema refuses a step with no command or no check | DONE, NOT verified (fieldkit/cookbook/schema.py; tests/test_cookbook_steps.py) |
| C2 | Commands for every project: `fieldkit cookbook next ID PROCEDURE` prints one step; `fieldkit cookbook done` runs its check and records it. The check fails: no next step. `--json` for agents | a failing check stops the procedure | DONE, NOT verified (`cookbook next`, `done`, `reset`; fk step, fk step-done) |
| C3 | `fieldkit cookbook check`, in CI, refuses an entry that is missing, not in git, or in a repository with no public address. Text for people is generated from the YAML | a test for each case | DONE, NOT verified (registry.entry_problems; `cookbook text ID`) |
| C4 | Gorilla OpenCode: new feature (with B1's screens), new tool, new model, new upstream version, moving patches, release | every named command exists | DONE, NOT verified (projects/gorilla-opencode/cookbook.yaml, 6 procedures) |
| C5 | The kernel: new version, moving patches, build, install, roll back | same | DONE, NOT verified (projects/debian-kernel/cookbook.yaml, 5 procedures) |
| C6 | Firefox moves to the shared schema; `fieldkit firefox status` and `next` keep working. Compare the steps with what is really done | its tests stay green | DONE: PR 1104, merge 98d2c6d1, CI green on Linux and Windows incl. e2e-cookbook-install (projects/firefox/cookbook.yaml; handover.cookbook() reads it; each gate is now a real check command) |
| C7 | The other projects: Fieldkit itself, Gorilla.Web, the fan control, and every project with an emerge recipe | `cookbook list` and `emerge list` name the same projects, or a reason is written | DONE: PR 1104, merge 98d2c6d1, CI green on Linux and Windows incl. e2e-cookbook-install (Fieldkit, Gorilla.Web, fan control cookbooks; 21 recipes in 6 projects, 16 with a reason in projects/recipes.yaml) |
| C8 | Future projects: `fieldkit cookbook new ID` writes the skeleton. A new emerge recipe or project record without a cookbook fails CI | a recipe without a cookbook is refused | DONE: PR 1104, merge 98d2c6d1, CI green on Linux and Windows incl. e2e-cookbook-install (`cookbook new ID`; `cookbook check` refuses a project or recipe without a cookbook) |
| C9 | A clean computer: install as a new user does (`install.sh` or the GitHub zip), with none of the owner's folders. Every public cookbook loads and prints its first step | a CI job on Windows and Linux | DONE: PR 1104, merge 98d2c6d1, CI green on Linux and Windows incl. e2e-cookbook-install (e2e-cookbook-install-linux/-windows, .github/e2e/cookbook_install.py) |

## Stage D: Gorilla.Web (row P56)

Parts 1 and 2 of the review job are done: the cleaners are one tool (Fieldkit PR 911), and the Antigravity session starter
(PR 912). Part 3 is this stage.

Owner decisions: Rust, no WebView, Firefox user agent, direct searches, no SearXNG, no telemetry. Nothing gets around a
CAPTCHA or a refusal. Cookies stay on this computer, are off by default and can be erased.

| Step | What | State |
|---|---|---|
| D1 | Agent protocol (`--stdio`) and Fieldkit wiring | DONE: Gorilla.Web PR 7, Fieldkit PR 913 |
| D2 | Relevance and duplicate removal | DONE: Gorilla.Web PR 8 |
| D3 | Persistent SQLite index, `STALE`, `hn.algolia.com` | DONE: Gorilla.Web PR 9 (merged & installed) |
| D4 | PDF text | DONE: Gorilla.Web PR 10 (merged & installed) |
| D5 | Cookies and forms | DONE: Gorilla.Web PR 11 (merged & installed) |
| D6 | Pictures | DONE: Gorilla.Web PR 12 (merged & installed) |
| D7 | HTTP/3 | DONE: Gorilla.Web PR 13 (merged & installed, `quinn`+`h3`+`ring`, `main` `8c76496`) |
| D8 | What the stage table still calls partial: dependency and license checks in CI, benchmarks, freshness and conflict labels, real tokenizers, signed checksums. Build each one or write why not | DONE: Gorilla.Web PR 14, merge 73f92b3b (2026-12-11, sent on owner order), CI green. Built: license and advisory checks in CI, speed numbers, freshness and conflict labels, `SHA256SUMS`, advisories patched (rusqlite 0.44, serde_json 1.0.157). Why not, in its README: tokenizers, signature |

## Stage E: remainders and the real test (row P57)

Two Antigravity sessions (`53784ded`, `f70432c0`) were working on D3 and on the review remainders (E1 to E3) when their
quota ran out on 2026-12-08. The owner continues them after 05:30 that day. Other sessions leave these steps alone until
then. The work on E1 and E2 is commit `e0d05205` on the local branch `feat/review-part4-remainders` (worktree
`wt-part4-remainders`). On 2026-12-08 no pull request was seen for it. Finish that branch; do not write it again.

| Step | What | State |
|---|---|---|
| E1 | `new.presets`: compare with `fieldkit/lifecycle/lmbench/presets`; add what is new and useful | DONE: PR 921 (`7e87970d`) added 32K Qwen4 presets; PR 927 (`80131251`) removed them as unhelpful |
| E2 | Fieldkit Find: more ordinary sentences, "Do it now" for more tools, why 8 searches at once are slower on a large list, wrapping of recipe and skill pages | DONE: PR 921 (`7e87970d`, `tests/test_desk_finder.py`) |
| E3 | Rebuild and install the audit program (PRs 909 and 910) | DONE: rebuilt and installed; post-E3 run `A-ea28e4187b` dropped 264 -> 199 findings |
| E4 | Sub-agent limits: steps 4 and 8 of that plan (a smaller Explore, proof that it saves money), and products whose helpers cannot be read | DONE, NOT verified until a release (job T-20261211-015313): Explore template bounded (`maxTurns: 12`, at most 10 findings); `fieldkit agent-models savings` prices each retained run (Windows laptop, 60 days: 12 runs, 5 SAVES, 3 COSTS MORE, 4 UNKNOWN; paid $5.44, parent estimate $1.05 to $26.44, so saving overall is NOT proven; equal quality not measured) and says which products' helpers cannot be read. Three-turn limit of the old plan not used: median run is 9 turns. Bash stays in Explore: the tool router refuses Grep and Glob |
| E5 | Small-model plan: F4 (an empty search) was never verified; F28 measurements were one run each | F4 DONE (commit `08095837`, `tests/test_agent.py`, on main). F28 repeat runs PARKED: need a model run the owner chooses (inbox, 2026-12-11) |
| E6 | The 75 rows of the consolidated requests: check each row marked partial, open or not verified against live state. Known candidates: 1, 6, 20, 22, 40, 42, 44, 47, 49, 50, 52, 53, 54, 61, 62, 63, 67, 70 to 74. Close it with evidence, or add it here as a step | DONE (2026-12-11): rows read from the file. Open or partial: 22 (live LM Studio check, parked with E8), 40 (waits for a freeze to recur), 52 (owner, inbox 394), 53 (increment 5 is in public v0.10.30; increment 6, the measurement, parked as I-39), 68 (audit quality: step F1). The other candidates are DONE or CLOSED; several say "live app not verified" |
| E7 | `Fieldkit-session-review`: its commits are in main and the tree is clean, so nothing is left to merge. Remove the worktree with `fieldkit tidy` | DONE (2026-12-11): `Fieldkit-session-review` no longer exists and `fieldkit tidy prove` lists no worktree of that name |
| E8 | Repeat the real test: one long request in Gorilla OpenCode with Fieldkit, on Windows and Linux, with a low limit so that a summary is certain. It passes when the work continues in the same window, no other session is mentioned, nothing says `claude`, sidebar or new session, and the re-sent tokens are written next to 5,846,561 of 6,124,874 | PARTLY (2026-12-11, L15). One `gorilla-opencode -p` run in a visible window, GPT-6-Luna low on a free ChatGPT account, `autoCompactMaxTokens` 40000 set in the user config for the run and then removed (a project `.gorilla-opencode.json` may not set it). One session, no child session, a summary was made, the work went on to "E8 DONE", exit 0. Re-sent 141,407 of 188,882 prompt tokens (earlier: 5,846,561 of 6,124,874; the requests differ, so this is no like-for-like saving). No "sidebar" or "new session" seen; "claude" appears only inside the test folder path `.claude/worktrees`. NOT verified: the interactive window, Linux (VAIO off) |
| E9 | One live rotation each: Claude Code in a terminal, and `agy` | PARTLY (2026-12-11). Claude Code in a terminal, Haiku: `rotate handover` then `rotate successor` run on request; a window E9-successor opened and the successor wrote its record. NOT verified: the automatic start at the dollar limit (no per-session limit exists), the lock of the old session, Linux. `agy` NOT run: Google refuses the free account ("Your current account is not eligible for Antigravity") |
| E10 | Trials by people with dyslexia or ADHD, native readers for translations, the Take Ownership check, hardware checks of the fan control | OWNER (inbox 439, 2026-12-11): the item lists what to give each tester (clean install and `fk` menu for dyslexia/ADHD readers, the six locale files and the plain glossary for native readers, the P46 Take Ownership checks, the fan control skill). Waiting on the owner | Test 2 (owner as the ADHD/layman tester, 2026-12-11): `fk status` found the wrong tools (leak check, build-harness, TV) and the menu took a printed label as a search; fixed in the status-find PR: status words lead to the sitrep, `fk status` prints one page with % done, pages never print a label to type back.
## Stage F: is Fieldkit healthy, and is it in one piece? (row P58)

Owner, 2026-12-08: find the problems and bottlenecks, say where we are, and end the spread and duplication of tools and
procedures. The first pass used Fieldkit's own checks and no AI model. It found the problems below; it fixed none.

### What the first pass measured (2026-12-08, Windows)

| Check | Result |
|---|---|
| Size | 755 Python files, 216,734 lines, 629 test files, 531 tools in `desk/tools.yaml`, 39 skills. Largest file: `cli.py`, 3,706 lines |
| `fieldkit readiness` | 1,648 tools, including gathered scripts: 7 verified, 44 tested, 522 with a card, 1,075 only gathered. 111 files contain a home path |
| `fieldkit integration check --repo .` | gaps, as a rough count: 87 skill, 51 platform, 41 help, 8 test |
| 14-stage audit, run `A-c4bb0d1a46` | 264 findings: 116 urgent, 101 not finished, 47 for later. 72 are missing dependencies; the 4 looked at are in a Firefox source copy. The run also covers other projects, backups and test folders, so this is not a count of Fieldkit bugs |
| Hooks | before a tool: 0.62 s, pass. At a prompt: 0 child processes. The first measurement showed 4: that was the background update, which starts at most once per session. At a session start: 4 to 6 s, of which 3 s was the process inventory (F3) |
| Install as a new user (`fieldkit stranger`) | Windows, commit `97cba462`: PASS in 167 s for clone, install, start and tool cards. The test suite was not part of that run. Linux: NOT KNOWN |
| Same code in more than one file | small: 20 groups of functions, 227 lines. Overlapping tools and procedures were not measured |

Where each project is. "Files" is files named for the project, plus other files that mention it 5 times or more. It is a
text count: it shows spread, not misplaced code.

| Project | Files | Packages | Tools | One home today? |
|---|---|---|---|---|
| Firefox | 6 + 48 | 13 | 19 | partly: own cookbook and commands, but 30 of the files are in `buildh` |
| Antigravity | 6 + 24 | 17 | 17 | partly: own package, the rest is spread |
| Gorilla OpenCode | 1 + 34 | 22 | 20 | none seen |
| Kernel | 1 + 19 | 14 | 8 | none seen |
| Gorilla.Web | 0 + 4 | 1 | 4 | yes, by this count |

The first pass did not run any project's harness from start to end. F5 does that.

### Steps

| Step | What | Proof | State |
|---|---|---|---|
| F1 | Sort the 264 findings: real, false, or not Fieldkit. Look at the 4 possible secrets first, without printing them. Teach the audit to leave out vendor sources, backups and test folders, with the reason shown | each urgent finding has a result; a second run is shorter, and a test proves a real finding is still reported | DONE (PR 1236, merge 5b508dab): same folder, same hour: 296 findings with the old build, 223 with the merged one (urgent 145 -> 76), vault and Build.Work noise  |
| F2 | Run the new-user install to the end on Windows and Linux (with C9). `fieldkit stranger` also works from a detached checkout (today: "Remote branch HEAD not found") and shows progress | the result of both runs | DONE (checked 2026-12-13): `e2e-stranger-linux` and `e2e-stranger-windows` success in CI run 49052920184 (and 49049207869, 49048416605); detached checkout and p |
| F3 | Bottlenecks: the process inventory at a session start (about 3 s, 0.37 s after the fix, Windows); `tidy prove` printed over 17,000 lines because whole git outputs were printed; the refusals log | a test for each fix | DONE: PR 922 + this PR (`gorilla-tidy prove` batched `ls-tree`/`log --no-renames`, skips `git cherry` on merge branches, caches `common_dir` and `release_tree` once: 47.5 s -> 17.12 s on Windows, all 7 Rust tests pass) |
| F11 | Terminal windows that flash on the screen (owner, 2026-12-08: several per second, the computer could not be used). Cause: our own install test ran an old local `main` (2026-12-03). That code started programs detached, and the `python.exe` of the new virtual environment opened a window for each. Seen live: 3 windows in half a second with the old code, 0 in the whole run with the current code. It is the same family as the 410 windows of 2026-12-07 | `fieldkit hog consoles --flash` names the program, the cause and the repair, from `fieldkit/hog/window_causes.yaml`; `fieldkit stranger` tests origin's commit and stops at the third window; lesson L-20261208-1 | DONE (on `main`; ships in next release after v0.10.30): PR 922 (`fcb729f6`) merged and verified live (`fieldkit hog consoles --flash 5` -> 0 windows); PR 930 (`9b6c1668`) keeps terminals in use open while still cleaning a window storm |
| F4 | One home for each project: one entry (its cookbook, stage C) that names its tools, recipes, skills, documents and tests. Code moves only where that removes a real overlap | from one command a new session finds everything about the project | DONE (PR 1223: `tools`, `skills`, `docs` in each `project.yaml`; `fieldkit cookbook check` refuses a name with two homes or a missing one; `fk home NAME` finds  |
| F5 | Run each project's harness for real, from its first step to its last check: Firefox, Gorilla OpenCode, kernel, Antigravity, Gorilla.Web. Builds through `fieldkit emerge` | a table: step, works or not, evidence | DONE: PR 1381 (merge 991680d1), NOT verified until released |
| F6 | List the tools and procedures that do the same job: which one stays, which become an old name for it. The merges are done in P41e, P51 and P52, not here | the list, each line with a row or a reason to keep both | DONE (PR 1238, merge b2a4bc4c; `docs/TOOL-OVERLAPS.md`, every line has a row or a reason; checked 2026-12-13) |
| F7 | Close the integration gaps. Fix a wrong check; never loosen a right one | `fieldkit integration check --repo .` has no gaps | DONE (PR 1230, merge f8243ec5): `integration check --repo .` reports 679 capabilities, all built in; not yet in a public release |
| F8 | Separate the product from the collection: the public count has only tools a user gets, each with a safety class, a way to start and a passed test. Remove home paths from public files | `readiness` shows the two counts apart | DONE (PR 929 + verified 2026-12-08): `fieldkit readiness` shows `product (public tools): 614 total (51 ready); collection (gathered drafts): 1034`; `fieldkit privacy scan . --git` = `0 finding(s) in 0 file(s), out of 2515 file(s) git would publish` (the 111 hard-coded home-path files are in gathered/local collection scripts, not git-published) |
| F9 | Write what "ready for other people" means, as checks: clean install, update and removal, no owner paths, every public tool tested on its systems, security review, licenses of everything included, support and documents. Then run them | one page: pass, fail or not known for each | DONE (`docs/READY-FOR-OTHERS.md`, checked against `origin/main` `9b6c1668`) |
| F10 | Sell it, offer it to a company, or make it an agent | the F9 page is ready first | OWNER |

### F1, sorted (2026-12-08)

The 116 urgent findings, by the folder they are in. This is a sort by path, except where a line says it was checked.

| Where | Findings | Result |
|---|---|---|
| Source copies of other projects (Firefox and others) | 72 | 64 are missing dependencies inside those sources, not Fieldkit's. The 2 possible secrets there were checked: rules in public block lists |
| Test folders and a backup | 19 | not work |
| Possible secrets in own projects | 2 | checked: invented values in tests. No real secret was found in any of the 4 |
| Fieldkit and own projects | 23 | to decide, below |

The audit program already has code that leaves out test workspaces and build copies (PRs 909 and 910). E3 says the
program must still be rebuilt and installed, so run it again after E3 before changing its rules.

To decide, one by one, with `fieldkit tidy`. Nothing is deleted before its content is compared with main:

- 14 local Fieldkit branches with commits that were on no remote at the time of the audit. `fix/antigravity-rotation-economy`
  has since been merged, and `feat/review-part4-remainders` is the Antigravity work of stage E. The other 12 are from
  2026-11-01 to 2026-11-30; tidy reports conflicts with main for 11 of them.
- 3 local branches in Gorilla OpenCode and the Firefox patch set.
- 2 Fieldkit worktrees with uncommitted files: `Fieldkit-wave1` (also an unfinished merge) and `Fieldkit-p46-drive`. Each has
  a snapshot branch from 2026-11-30.
- 3 uncommitted files in the Firefox project.
- Failed checks: Gorilla.Web (D3) and the branch in `Fieldkit-debian-kernel-release-evidence`.

W10 (Fieldkit inside Gorilla OpenCode) stays held by the owner. This stage does not start it.

## Stage G: the qwen.4 trial audit (row P59)

Owner, 2026-12-09: one plan for the findings in `Desktop\qwen.4 trial` (the 54-line list `1. SESSION MANAGEMENT, EXECUTION, A.txt`,
`Use economy mode session with haiku.txt`, the bug report, the LM Studio log, the screenshots) plus everything the earlier stages left
open. The detail for every row (root cause with `file:line`, fix, test) is in Gorilla.Opencode `docs/AUDIT-ROADMAP-2026-12-09.md`
(PRs 201 to 208, merged). Rows below use that file's numbers. **On 2026-12-09 none of them was fixed in code**: the audit session wrote
the roadmap only (its own reply, 2026-12-09 11:44).

Rules for this stage, learned from the audit session:

1. Before "done", map every sentence of the owner's text to a row (the roadmap's coverage table). Never write a row from memory of a heading.
2. Copy nothing from the roadmap that it marks withdrawn or corrected: 5.2 bold advice (bold stays, spacing is the fix, section S), the red
   status bar (owner decision 2026-10-28), 7.1 Windows-language cause (wrong, see R1), 7.2 missing `back:`/`leave:` (wrong, see O).
3. Gorilla changes go through a worktree and a PR; the main checkout belongs to Zero. Builds only through `fieldkit emerge`; never copy an
   exe over the installed program by hand (X2).

States as in the rest of this file. Repo: G = Gorilla.Opencode, F = Fieldkit.

### G0. Clean start

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G0.1 | Font: `defaultWinSize` 18 -> **22** (owner decision 2026-12-09, supersedes idea I-53 and the 20-point test exe). Replace the uncommitted 20-point edits in the main checkout with a worktree PR; the override test uses 24 | F1 | G | DONE: Gorilla.Opencode PR 209 |
| G0.1b | Proposed in session "Qwen4 35B tokens per second slowdown": leave any TrueType font alone. Dropped: conhost's own default (Consolas 16) would then always win and the owner's 22 would never apply. A user keeps their own font with `GORILLA_FONT`, `GORILLA_FONT_SIZE` or `GORILLA_NO_FONT_OVERRIDE` | - | G | DROPPED (reason in this row) |
| G0.2 | `state/` untracked in Gorilla (`git rm --cached`, `.gitignore`), keep plan-named docs | O4 | G | DONE: Gorilla.Opencode PR 220 (auto-merge on green): two tool logs untracked, `state/` ignored; no plan-named doc lived there |
| G0.3 | Recycle the 2 stale `.claude/worktrees/` copies; add the folder to search ignores; `fieldkit tidy` flags it | O6 | G | DONE (Gorilla.Opencode PR 229 merged: search skips .claude/worktrees, 2 copies recycled, zz_tmp_eap test removed; Fieldkit PR 1224: tidy flags them, pending CI) |
| G0.4 | One version source stamped by `fieldkit emerge`; no release build from a dirty tree (`VERSION` 0.1.172 vs binary 0.1.173+dirty) | O5 | G | DONE (Gorilla.Opencode PR 229: VERSION semver test; Fieldkit PR 1224: build stamps VERSION, refuses a dirty tree, pending CI) |

### G1. Stability (P0): the answer is never lost

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G1.1 | On-machine models: the 60 s `FirstByte` header timeout is scaled by prompt size and measured reading speed, or replaced by a stall timer | 1.1, X5 | G | DONE: Gorilla.Opencode PR 210 (local server or LAN: 30 min header wait, `GORILLA_OPENCODE_LOCAL_FIRST_BYTE_TIMEOUT`) |
| G1.2 | `/compact` works on a local model: streaming or stall timer, chunked summary, `reasoning_content` fallback, real error shown | 1.1 | G | DONE: PR 212 (`/compact` streams, thinking fallback), PR 214 (mid-turn summary streams, blocking fallback). Chunked summary for a history larger than the window: G1.2b |
| G1.3 | A timeout we caused is shown: "timed out after N s waiting for the model to read X tokens at Y tok/s" | 1.4 | G | DONE: Gorilla.Opencode PR 211 (local timeout says prompt reading, not shared-endpoint start-up) |
| G1.4 | The model can never kill its own host (`Stop-Process` of the running gorilla-opencode PID or image); tool and hook refuse with the reason | 1.6, X1 | G+F | DONE, NOT verified live: Gorilla tool refuses it (Gorilla.Opencode PR 213); the Fieldkit hook refuses a kill by PID of a running agent host, judged by its image (`host_kill_refusal`, tests/test_toolrouter_host_kill.py), a name kill by the kill-by-name row |
| G1.5 | Steer now: a key and Enter-while-busy reach the model at the next stream chunk, not the next tool boundary; queue shows its age | 4.2, 1.7, class E | G | DONE: PR 215 (Enter while the model writes stops the answer, keeps it, sends the steer; a running tool finishes first) |
| G1.2b | Chunked summary when the history is larger than the window (summarize old half, then the rest) | 1.1c | G | DONE: PR 232 (merge 73ba61fc), NOT verified until released |
| G1.6 | Prefix stability: hash the request prefix per turn, log the first differing offset, move volatile text after the stable prefix (LM Studio `f_sim_best = 0.237`) | 1.2, X6 | G | DONE (PR 234, 1bc9bd65) |
| G1.7 | High re-sent share with no prefix cache: trim old tool results before the next request (no model call) | second pass | G | DONE (PR 235, 91fa1b8f) |

### G2. Cost (P0): fewer tokens per request

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G2.1 | Tool budget: CI bound on total tool tokens (target under 2,000 for the default set), the five biggest descriptions cut to one line + one example | 2.2, R3 | G | DONE, NOT verified live (Gorilla.Opencode PRs 223 merge ba8d639 and 224 merge 6ad9f3f: only 4 tools send a schema; CI gate over 1,419 tools; first request at mo |
| G2.2 | Compact schema (variant B or C) default for on-machine models after the benchmark. Order 17 Part 5 is PARTIAL (cloud 92/96, local 1/96) and Part 6.1 (`patch`/`files` deferred) NOT DONE: finish both, then decide | 2.3, Order 17 | G | DONE (PR 223 ba8d639, PR 224 6ad9f3f): compact wire schemas for every model, patch/files are stubs; Order 17 Part 5 local benchmark NOT re-run |
| G2.3 | `tool_search`: at most 3 one-line hits, capped results, "tools sent / deferred" in `/context`, regression bound in `toolsearch_saving_test.go` | 2.3 | G | DONE (PR 239, 72cd7fc0) |
| G2.4 | `/work economy` says honestly "limits helpers only"; add real levers: per-turn token ceiling, cheapest reader for read-only helpers, high-effort warning, session budget stop | 3.1 | G | DONE (PR 251, 9660a512) |
| G2.5 | No persona openers in shipped prompts (`coder-modern.txt:1`, fallback `prompt.go:45`); CI grep test | 2.1, X7 | G | DONE (PR 253, c4fe46c5) |
| G2.6 | `files list`/`find` on a home or drive root: refused or capped; small-model prompt line "start from the file the user named, search with find/pfind"; append to a plan file with one small edit per step | 2.5, R2, second pass | G | DONE (PR 257, 8cce24e4) |
| G2.7 | "Change one constant" benchmark task in CI with a turn and token budget | 2.5, R2 | G | DONE (PR 256, 0d4d338f) |

### G3. Fieldkit side: `/find`, routers, economy

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G3.1 | Gorilla passes its own language to `/find` (`FIELDKIT_LANG`, default `en`); first screen says where the language came from; tests never write the real `find-language` (guard test) | 7.1, R1 | G+F | DONE: Fieldkit PR 942 (first line "Language: X, from Y", FIELDKIT_LANG_DEFAULT after the saved choice), Gorilla PR 216 (passes FIELDKIT_LANG_DEFAULT=en). The owner machine's saved choice reads `en` since 09:27 |
| G3.2 | English mode shows English language names (the owner's list: English, Aragonese ... Sardinian, Back, Exit); endonyms only as a second column | 7.2, R1 | F | DONE: PR 942, the menu shows "Aragonese (Aragonés)" ... "Sardinian (Sardu)"; test: every language file has english_name |
| G3.3 | Natural-language matching: per-language stopwords and intent aliases, similarity floor on typo correction, "closest: ..." with score; golden queries start with the owner's two | 7.3 | F | DONE (PR 1007, ce6972bf: similarity floor on typo correction and closest word with score in rust/fieldkit-find; golden queries and topic list from PRs 947 and 9 |
| G3.4 | Card explanations at parity (37 `does:` in `ro.yaml`, 0 elsewhere) or say plainly which languages have them; "machine-translated, not reviewed" notice | O1, O2 | F | DONE: PR 943, all 37 explanations (`does:`) and every goal in all 16 languages; test fails for a gap |
| G3.5 | Economy router rewrites an Explore spawn (inject `model=haiku`, low effort) instead of refusing; 2-3 concurrent read-only readers behind a setting | 3.2 | F | DONE (NOT verified until a release): an Explore spawn on any other model is rewritten to `model=haiku`, low effort (`toolrouter.explore_on_haiku`); the mode's count and money limit judge the rewritten call; agents that cannot take a rewritten spawn still get the refusal. A second concurrent reader is the existing owner setting (`second_search`, owner 2026-12-03); the cap of 2 is not raised |
| G3.6 | Raw `go build`/`go install` refused with the `fieldkit emerge` command; `go test` refusal names `fieldkit ship ci-wait` | 1.3, 1.5a | F | DONE (NOT verified until a release): `go build`/`go install` refused on every system, under the guard too, with `fieldkit emerge list`; the `go test` refusal also names `fieldkit ship ci-wait` |
| G3.7 | Shell guard stops rewriting PowerShell `(...).Hash` into `fieldkit size hash` (test with the exact failing string) | 1.5b | F | DONE (NOT verified until a release): the `hash-by-hand` route left with the unhobbling of 2026-12-11; its dead wording and `size hash` rewrite removed; `tests/test_stage_g_router.py` holds the `(Get-FileHash ...).Hash` strings |
| G3.8 | The static "FK ..." primer leaves per-prompt context; only top-3 relevant hits with a char budget; size logged per request | 2.4 | F | DONE (NOT verified until a release): a prompt gets at most 3 commands that share two words with it, 300 characters (`front.relevant`); the two static lines stay only on SessionStart; injected bytes are already logged per hook call (`fieldkit rules hooks`) |
| G3.9 | Router refusals name the direct `find`/`pfind` tool call, not a long python line | O11 | F | DONE (NOT verified until a release): search refusals say `pfind --content [--ext E] -- TEXT FOLDER` and `fieldkit size find ...` |
| G3.11 | `/find` works in **every language it advertises** (owner, 2026-12-09): for each of the 16 language files, the menu, prompts, navigation words, card explanations and help text are in that language; golden queries per language (at least "how does it work", "my computer is hot", "find a file") return the right card; a CI test fails for a missing key or a query that finds nothing. A language that cannot reach this is removed from the menu or marked "partial" there | 7.1-7.3, O1, O2 | F | DONE: PRs 942, 943, 947, 948. 16 languages + English: screen words, explanations, goals and "how does it work" phrases at parity (CI test fails on a missing key); golden queries per language, 0 misses, KNOWN_MISSES empty |
| G3.10 | A card for every command (draft from argparse), CI gate "commands without a card = 0", Gorilla's embedded catalogue exported from the same list | F3, O10 | F+G | DONE (Fieldkit PR 1226, 68ed3abf: 657 commands, 0 without a card, the test is the gate; Gorilla PR 258, 65569b73: embedded catalogue lists them) |

### G4. Commands and screen (P1)

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G4.1 | One command table in the registry (name, aliases, class A-E, busy behaviour, help); help, dispatch, docs and the busy warning generated from it; every alias in `docs/COMMANDS.md` registered | 4.1, 4.3, 4.5, O7, O9 | G | DONE (PR 231, a2652a91) |
| G4.2 | Classes A and B run while busy; C queued with a banner; D obeys the helper leash with the real reason. Four tests per command | command audit | G | DONE (PR 261, f9989953) |
| G4.3 | `/clear`: one prompt, one status bar, no old text, popup dismissed (PTY golden test, 5x `/clear`) | 4.4, 5.1 | G | DONE (PR 233, 920e7a9a) |
| G4.4 | Spacing model in the scrollback printer: one blank line between block kinds, diffs keep blank context lines, footer on its own line | S, 5.3 | G | DONE (PR 236, 314d2bc5) |
| G4.5 | Toasts: one line, no emoji frame, identical ones merged with a count, errors in a dismissible block; bold only for the verb and the title, body in normal weight, one blank line around each system message | second pass | G | DONE (PR 237, 12050bd6) |
| G4.6 | Details pages: height from terminal rows, one column layout, wrap instead of cut (`shortPreview` 48/56 and `fit()`), test at 80x24 and 169x43 | 5.4, 5.5 | G | DONE (PR 260, 7867cc00) |
| G4.7 | `files` tool labelled Listed/Read/Searched with the path, never "Edited" with raw JSON | second pass | G | DONE (PR 238, 0fc88ade) |
| G4.8 | `/settings`: one total (28 vs 40), name column as wide as the longest name, own ON/OFF text per setting | second pass | G | DONE (PR 247, 0558d6fd) |
| G4.9 | `/find` runs in an alternate screen or dialog, not under the status bar | second pass | G | DONE (PR 249, 69b7dce9) |
| G4.10 | Model-answer pages render markdown | X9 | G | DONE (PR 252, 9bae21d4) |

### G5. `/context` and the token meter (P1)

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G5.1 | Live meter on a second bottom line while a request runs: reading time, prompt tokens, est. speed, ETA; then writing tok/s; last values kept; no tok/s for calls under 1 s or 20 tokens | 6.1, M | G | DONE (PR 244, 2f30e87a) |
| G5.2 | Unreported cache never printed as 0 (check against Order 16 Part 2.5, which added three texts: the trial still showed `cache read 0`) | 6.2 | G | DONE (PR 230, eeee6de6) |
| G5.3 | Session line in plain words (R4 text) | 6.3, R4 | G | DONE (PR 240, b28b7235) |
| G5.4 | One sentence per Details category (R4 text), "1 token is about 4 characters" | 6.4, R4 | G | DONE (PR 241, b28b7235) |
| G5.5 | Colour grid 2-3 rows, full width, legend, "each cell = 2%"; quota bar green = plenty, plain sentence | 6.5, quota block | G | DONE (PR 242, cbaac649; bar colours left as locked by quota_locked_test.go) |
| G5.6 | Show the effective auto-summary threshold (not `autoCompactMaxTokens=150,000` on a 32K window); clamp the answer reserve on small windows | second pass | G | DONE (PR 243, c39c1064) |

### G6. What the program can do, told to the user and the model

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G6.1 | `arsenal` tool for the model (list, need, offer) from the same manifest as the dialog; one stable line in the system prompt | A 1-2 | G | DONE (PR 245, 27042a85) |
| G6.2 | Missing helper: one "install now? y/n/never" prompt, runs the shown package command only on yes; first-run offer; `/settings` and `/arsenal` tips in first run and `/help` | A 3-4, 2.6 | G | DONE (PR 246, cc8a6119) |
| G6.3 | `/fieldkit` command (dialog, search, card, read-only run) and one system-prompt line for the model | F2 | G | DONE (PR 248, e74a5a6a) |

### G7. Smaller items and checks not finished

| Step | What | Roadmap | Repo | State |
|---|---|---|---|---|
| G7.1 | `BUG-*.md` export carries the last provider errors, timeouts and compaction status | X4 | G | DONE (PR 250, 337c73aa) |
| G7.2 | Answer language follows a rule, not the owner's history; stop words for more languages or the stop key only | X10, O3 | G | DONE (PR 257, 8cce24e4) |
| G7.3 | Review the 126 discarded errors in tui/agent/provider; lint: new `_ =` needs a comment | O8 | G | DONE (PR 265, merge e1b74c60; baseline of 145 reviewed, 3 now logged, new unexplained discards refused by internal/lint test) |
| G7.4 | The 7 audit checks the router blocked (tests writing real user folders, goroutines without recover, hard-coded Windows paths, provider cache parity, settings defaults, Fieldkit scripts without README, every dialog at 80x24) | O, "checks I did not finish" | G+F | DONE (2026-12-13, w2: checks run under G8.8, findings fixed in G8.8a-d; gates for goroutine recover and hard-coded Windows paths, Gorilla.Opencode PR 267, merge |
| G7.5 | The 5 unread screenshots (080455, 082241, 082418, 083011, 081542) | screenshot table | - | TODO |
| G7.6 | Release: fixes merged in both repos ship in the next public release of each (CORE DONE rule) | - | G+F | TODO |

### G8. Own audit: what the owner's list did not name (owner, 2026-12-09: "run an audit yourselves and find what is missing")

Measured 2026-12-09 on the Windows laptop with Fieldkit's own commands, no model:
`fieldkit readiness` = 1,648 tools: **7 verified (0.4 %)**, 44 tested (2.7 %), 522 carded, 1,075 gathered only; public product 614,
51 ready (8 %); 1,034 cards are unreviewed drafts, 804 have no safety class, 606 have no way to start them, 111 files hard-code a home path.

| Step | What | Evidence | Repo | State |
|---|---|---|---|---|
| G8.1 | Every one of the **1,648 commands and tools** (owner, 2026-12-09: "over 1,700 commands need cards") gets a card: the 614 public ones first, then the 1,034 gathered drafts (each carded, or moved out of the count with a written reason). Every public tool (614) gets a reviewed card: one-line English description, inputs, safety class, a way to start it, an example, and a passing test on its systems. CI gate: the number of public tools without these only goes down, new ones cannot be added without them. Report the count per step in this row | readiness above | F | STARTED: PR 944 took 561 vendored Rust files, 21 Rust modules and C headers out of the count; PR 945 `fieldkit cards adopt` wrote 483 cards for the startable toolbox scripts into local/tools.yaml on 2026-12-09 (unknown safety written as irreversible, reviewed_by: model; models still start only public cards); (PR 948 also expands a card path before drafts are left out; the double count it names was only in a measurement run from a worktree, not in real use). `fieldkit readiness` on the L15: 1,117 tools: 7 verified, 44 tested, 1,005 carded, 61 gathered only; 22 drafts left (19 with no way to start them, 3 id clashes). Left: the public tools still at draft or unknown safety, the 3 clashes, G8.12 |
| G8.2 | The card counts disagree between commands: `cards list` showed 14 rows to the audit session, `readiness` says 522 carded and 1,648 tools. One definition, one number, used by `cards`, `readiness`, `/find` and Gorilla's embedded catalogue | audit session O10 vs readiness | F | DONE: PR 944 (the count is the owner's tools: 1,692 entries were mostly third-party code) |
| G8.3 | `fieldkit readiness` prints `SyntaxWarning: invalid escape sequence '\,'` and `'\S'` (compiled from a string, file shown as `<unknown>`): find the source, fix, and add a test that runs the command with warnings as errors | seen 2026-12-09 | F | DONE: PR 944 (`fieldkit/repair/ps_compat_check.py` had lost $src, $dst and $PSVersionTable: the SyntaxWarnings of every readiness run) |
| G8.4 | `fieldkit find` corrects good words into wrong ones: "archive gate sitrep shown in chat" became "did you mean ... shown in what". Add to the golden queries of G3.3 | seen 2026-12-09 | F | DONE (NOT verified until merged): a word the list knows or words.yaml `known` lists is never corrected, and nothing is corrected into a little word ("chat" became "what"); "archive gate sitrep shown in chat" is a never-corrected golden query (find_golden_words.yaml), with a Rust test that fails on the old behaviour |
| G8.5 | Screen sweep of Gorilla OpenCode: every dialog and every Details page (`/help`, `/context` and its 9 Details pages, `/settings`, `/arsenal`, `/hooks`, `/helpers`, `/models`, `/sessions`, `/find`, quota block, diff view, toasts) captured with the PTY harness (`tui_shots.py`) at 80x24, 120x40 and 200x50, colour and `--plain`; every cut, overlap, duplicate, missing blank line or unexplained number becomes a row here with its picture | owner: layout and interface bugs beyond the list | G | DONE: PR 1370 (merge 000e4762), NOT verified until released |
| G8.6 | The same sweep for Fieldkit's own screens: `fieldkit find` / desk menus in English and Romanian, `fk` menu, `sitrep`, `review`, `inbox`, at 80 and 200 columns | owner: "especially in the Fieldkit" | F | DONE: PR 1365 (merge baf500c4), NOT verified until released |
| G8.7 | The archive gate checks the *target* session's own transcript for a sitrep (`fieldkit/lifecycle/sitrepgate.py:136-144`), so a coordinating session can never archive sessions the owner asked it to archive. Decide the rule: an owner-ordered archive of an idle, finished session with no unpushed work passes when the coordinating session showed a checked report. Owner decision first (it is a guard): inbox | seen 2026-12-09 | F | OWNER |
| G8.8 | Run the 7 checks of roadmap section O that the router blocked (G7.4) with `pfind`, and the 5 unread screenshots (G7.5); add a row for each finding | roadmap O | G+F | DONE (2026-12-13, session 4): the 7 checks run by two read-only agents, key findings re-read on Gorilla `origin/main`; rows G8.8a to G8.8d added. PARKED: the 5  |
| G8.9 | Gorilla `fieldkit_run`/`fieldkit_describe` see the same 614 tools with the same cards (export test) | F3 | F+G | DONE (NOT verified until a release): `tests/test_stage_g_catalogue.py` holds that find offers exactly the tools `catalogue.json` describes and that each runs from the same card (safety, inputs, entry); Gorilla's own find/describe export test is Gorilla.Opencode PR 217. Gorilla's committed copy is refreshed by `emerge run fieldkit-find-opencode`, NOT checked here |
| G8.10 | All checkouts share one find snapshot (`%LOCALAPPDATA%\Fieldkit\fieldkit-find-2.tsv`): the checkout that runs `fieldkit find` last rewrites it with its own data, so a worktree measured 30 false misses against Zero's older main checkout. Key the snapshot by checkout (hash of ROOT) or by data fingerprint | seen 2026-12-09 | F | DONE: PR 949 names the list by checkout (`fieldkit-find-2-<hash of the checkout>.tsv`) |
| G8.11 | The router told an agent to run `fieldkit ship ci-wait RUN_ID` for a workflow run; ci-wait takes only pull request numbers and failed. Suggest the PR number, or teach ci-wait a run id | seen 2026-12-09 | F | DONE (NOT verified until a release): `ship ci-wait` takes a workflow run id (10 digits or more) and finds its PR; a hand-typed `gh run watch ID` is answered with that command |
| G8.12 | `fieldkit readiness` says "product (public tools): 1,097", but that counts the 483 private adopted cards too. Count public and private apart | seen 2026-12-09 | F | DONE: PR 950 counts them apart; on the L15 531 public, 566 private (483 adopted + 83 of the owner's own) |

### G9 Harnesses: every tool tested, verified and grouped by its job (owner, 2026-12-09)

Owner: "verify all of them, test all of them, make sure all have a card; the 19 without a way to start get one; the 3 whose
names clash get names that do not; tools that do similar work are put together in one harness (GitHub, Firefox, kernel,
Gorilla OpenCode, Fieldkit, Windows services) and, where possible, merged into one deterministic tool with deterministic
cards and workflows". Start (L15, 2026-12-09, after PR 952): 1,106 tools, 0 scripts without a card, 7 verified,
44 tested, 1,009 carded, 46 gathered only.

| Step | What | Source | Repo | State |
|---|---|---|---|---|
| G9.1 | The last 22 scripts carded: the 3 name clashes (a .py beside a .ps1/.cmd of the same name) get the file kind in the id (`tb-pfind-pfind-py`); the 19 that cannot start alone (12 kernel driver .c files, 4 Rust main.rs, 2 C# helpers, 1 Node script) are reached through a project card of their folder (kernel build, Gorilla Size, gorilla-trash, TPFanControl for Linux, the network-hub screenshot tour, gui-probe) or started by node | owner | F | DONE (PR 952; checked on the L15 2026-12-13 in local/tools.yaml: tb-pfind-pfind-py, project cards tb-debian-kernel-build, tb-gorilla-size-rust, tb-gorilla-trash |
| G9.2 | One harness per job: every card's `harness` names its domain (github, firefox, kernel, gorilla-opencode, fieldkit, windows, network, thermal, office, academic, models, ...), from one data file mapping each folder and module to its harness; the 493 cards now marked `toolbox` get theirs (windows-tweaks 195 -> windows: services and maintenance, the knowledge base, right-click tools; owner 2026-12-09, firefox-working-scripts 99 -> firefox, debian-kernel -> kernel, hdmi-harness and gpnh-bench -> network, tpfanctrl2 -> thermal). `fieldkit find` and `fk` list by harness. CI: no card without a domain harness | owner | F | DONE (Fieldkit commit 921c8730 in origin/main, row moved by PR 1154, merge 3f3f65d3; domains.yaml, fk harness, CI gate) |
| G9.3 | Merge inside a harness: scripts that do the same job with other values (most of the 195 Windows tweaks set one registry value or service) become one deterministic tool with operations (`--preview`, `--apply`, `--undo`, `--verify`) and the scripts' values as its data; the old ids stay as aliases so nothing is lost (zero-loss capture). One harness at a time, Windows first, then Firefox, GitHub (ship already holds most), kernel | owner | F | DONE 2026-12-10: Windows in PR 979: `fieldkit wintweak`, 206 old ids as aliases (163 on 11 tweaks, 43 run as they are). Firefox: `fieldkit firefox oneshot` (card firefox-oneshot): the 42 one-shot patch scripts are read without running them (ast); 22 only replace text and became data (local/firefox/oneshot.yaml, private: the values are the owner's Firefox source), 20 do more and run as they are; all 42 old ids are aliases; on the real tree 14 of the 22 verify as still applied, 8 drifted. The other ~60 Firefox helpers and searchfox each do a different job: nothing to merge. Kernel: `fieldkit kerneltweak` (card kerneltweak): kernel_config_injector (249 .config flags) and universal_freedom_installer (12 patched files) are data with preview/apply/undo/verify; 16 old ids (8 scripts, tb- and debian-kernel/ forms) are aliases, 4 on the 2 tweaks, 12 run as they are. GitHub: ship, tidy, release and ship-batch already hold their cards as one tool each: nothing merged; left: github-automator (local kit: creates a repository and pushes with a token in the URL, outside ship) |
| G9.4 | Test every card: for each one a smoke check that cannot change anything (the program exists and answers `--help` or a dry run when its probe is safe; otherwise it parses), public ones in CI, private ones here through `fieldkit many`; the results go to state/test-results.json so `trust` moves them from carded to tested. Report the count per harness in this row | owner | F | DONE 2026-12-10: `fieldkit cards smoke` (fieldkit/desk/smoke.py); CI runs the public cards on Windows and Linux. A smoke pass counts as tested, never verified. L15 run, public 495 pass / 0 fail / 52 skipped: academic 43, devices 34, fieldkit 264, files 32, firefox 4, github 24, gorilla-opencode 7, kernel 1, lawyer 3, media 11, models 7, network 15, thermal 21, windows 29. L15 private 686 pass / 1 fail / 142 skipped: academic 49, fieldkit 93, files 8, firefox 106, github 3, gorilla-opencode 21, kernel 5, lawyer 2, media 8, models 11, network 56, thermal 7, windows 317. A skip records nothing (mostly .cmd files: no parser) |
| G9.5 | Verify: a tool reaches "verified" only with a real run whose result is checked (read-only tools on this computer, changing tools in a sandbox or with preview+undo); the 485 cards written by a model are read by a person or a second model before they leave "reviewed_by: model" | owner | F | DONE (PR 1234, merge 5bfc47bf): a model-written card stays "gathered" and "verified" needs a real checked run; the 742 local model-written cards are still unrea |
| G9.6 | Every card has a way to start that follows the rules: gui-probe (now `cargo run`) gets an emerge recipe; a built program's card names the recipe that builds it | G9.1 | F | DONE: recipe `gui-probe` (built on the L15); card field `recipe:`; `fieldkit cards check` and CI (`tests/test_cards_build.py`) refuse `cargo run`, `go run`, `dotnet run` and a built program with no recipe; 6 local cards on the L15 name their recipe. NOT verified: the gui-probe recipe on Linux. Open: the network hub's screenshot tour still compiles its C# helpers with `Add-Type` |
| G9.7 | Microsoft knowledge base: one deterministic tool (`fieldkit win-kb`: a local index of the articles, search, and a fix workflow only for articles with a scriptable fix, each with preview/undo), not thousands of tools: one card, many answers, the harness stays small (owner agreed 2026-12-09). The index is for models first: an LLM or SLM searches it through `fieldkit find`/MCP, reads the article, and applies its fix, setting or tweak through the tool's own preview/apply/undo/verify, never by free typing. Needs: where the owner's copy of the database is | owner, 2026-12-09 | F | STARTED 2026-12-09: `fieldkit win-kb` (get, find, status, sources, build), `fieldkit/winkb/sources.yaml` (9 public MicrosoftDocs repos pinned by commit, CC-BY-4.0 checked from LICENSE.md at build, fail closed; excluded and why: windows-itpro-docs and windows-powershell-docs answer 404, windows-uwp was renamed windows-dev-docs), cards win-kb-find and win-kb-get in the `windows` harness (so `fieldkit_find`/MCP `discover`/`run` reach them), recipe `win-kb`, workflow `win-kb-pack.yml` (dispatch; publish=true makes the release `win-kb-DATE`), e2e on Windows and Linux. Size measured 2026-12-09 on the owner's folder (a superset of the pack: 83,642 files): index 625 MB, xz 88 MB, built in about 10 minutes. NOT verified: the first published pack. |
| G9.8 | One `windows` harness holds everything about Windows (owner, 2026-12-09): services and maintenance (the ~150 services closed, settings, removed programs), the Microsoft knowledge base index (G9.7), take ownership and "empty with the gorilla" on right-click, the Recycle Bin viewer (G9.9), PowerToys and Sysinternals (G9.10) | owner | F | STARTED: PR 955 `fieldkit/desk/domains.yaml` puts every card in the harness of its job (0 public cards without one, CI test); on the L15: fieldkit 380, windows 221, firefox 118, network 106, academic 100, files 38, thermal 37, gorilla-opencode 29, github 25, media 23, models 20, kernel 10 |
| G9.9 | Recycle Bin viewer (Windows): see what is in the bin, preview a picture or a text file, open it with an image viewer or editor, copy one item out (to the Desktop) without restoring all, restore only some. Installed with Fieldkit on the right-click menu of the Recycle Bin and its items, removed by the uninstaller. Owner's case: a clean slate of agent sessions (Claude, Codex, Antigravity scratch and sessions: conversations, voice notes, screenshots) moves them to the bin, where today nobody can see them | owner, 2026-12-09 | F | DONE (merged, PR 957; release NOT verified): `fieldkit recyclebin` list, preview, open, copy out, restore chosen, window; right-click "View with Fieldkit" added by install.ps1 and removed by `uninstall-explorer`; entry on bin items not proven live |
| G9.10 | Installed programs as tools: PowerToys, Sysinternals and the other command-line programs on this computer are found (`fieldkit installed`), each gets a card in its harness, so the harness and the models can use them | owner, 2026-12-09 | F | DONE: `fieldkit programs find|cards` finds the command-line programs (PATH, scoop, winget, the Sysinternals folder) and writes their cards to local/tools.yaml only; unknown safety is irreversible (PR 959). NOT verified on a computer with PowerToys: it is not installed on the L15 |
| G9.11 | Gorilla OpenCode: the model knows the tools exist. `/arsenal` lists them to a person, but nothing tells an LLM or SLM: give the model the harness list (one line per harness, cards on demand through `fieldkit_find`/`fieldkit_describe`) and a rule to look there before writing a script; an export test proves the model sees the same tools as `/arsenal` (with G8.9) | owner, 2026-12-09 | G+F | DONE: the model gets one line per harness in the system prompt, the rule to look in Fieldkit first, and an export test that find and describe offer the same tools (Gorilla.Opencode PR 217) |
| G9.12 | Windows built-ins and Sysinternals for models: robocopy, dism, sfc, wevtutil, pnputil, powercfg, netsh, sc, reg, icacls, takeown, schtasks, bcdedit, chkdsk and every Sysinternals tool get a card (what it does, how to call it, safety); PowerToys gets one card for its modules; a card for a missing program says how to install it (`winget install Microsoft.Sysinternals` / `Microsoft.PowerToys`, a confirmed step) | owner, 2026-12-09 | F | DONE with G9.10: every Sysinternals tool, PowerToys and the 14 Windows built-ins are carded with the install step as a confirmed action (PR 959). Cards on the L15: 249, none of them run yet (G9.4/G9.5) |
| G9.13 | Lawyer harness, one tool like `win-kb`: UK legislation and case law from i.AI Lex (open source; data under the Open Government Licence) as a downloadable pack with word search and the source link to cite; the field manuals the owner collected (public-release ones only) and the owner's method of thinking like a lawyer and an operator as a private skill (`local/`), never published. Data not found on L15 (searched by name 2026-12-09; the VAIO did not answer): owner to say where the earlier downloads are | owner, 2026-12-09 | F | DONE (2026-12-09, NOT verified in a public release): `fieldkit lex` (find, get, status, sources, build) in fieldkit/lex, built on the win-kb machinery: the pack comes from the 36 listed Acts on legislation.gov.uk (OGL v3.0, checked at build, titles checked) by emerge recipe `lex`, every passage cites its publisher address; domain `lawyer`, cards lex-find/lex-get, public generic skill fieldkit-lawyer; the private method is a skill and a card in `local/` (git-ignored). Survey of the owner's folder: state/lex-lawyer-survey.md. The field manuals and the owner's agentic lawyer arrived from the VAIO (cable) and are used privately: offline manual search `lawyer_kb.py` (cards lawyer-kb-find/build), the playbook for reading a message like a field operator, distribution statements checked per manual (only three state public release; two are restricted to US government and stay private) - all in `local/`. Open: the engine gaps of the owner's ACTION_PLAN (opponent modeling: TAAW steps 2, 3, 4, 7, 10) are a follow-up; case law is Open Justice Licence, left out, owner to decide; the pack is published by the `lex-pack` workflow (publish=true) and its sha256 pinned afterwards. |
| G9.14 | One session reader for every agent: `session-review` (Antigravity, agy, Codex, Gorilla OpenCode, ChatGPT export), `handoff`, `roundup` and the Kiro + IBM Bob exporter from the VAIO (`ai-tooling/export.session.from.kiro.IBM.BOB`) merged into one tool that lists, searches, reads and exports sessions of Claude Code, Codex, Antigravity/agy, Gorilla OpenCode, Kiro, IBM Bob and ChatGPT, and reads their stores (JSONL, JSON, SQLite) properly; every agent is equal (no Claude default; a fixture per agent, each must pass), Windows and Linux; the orchestrator reads other sessions with it | owner, 2026-12-09 | F | DONE (branch g/suspicious-chaplygin-c657f6, PR number and release NOT verified yet): `fieldkit agent-sessions` (`fieldkit/agentsessions/`, `tests/test_agent_sessions.py`): an adapter per agent (Claude Code, Codex, Antigravity, agy, Gorilla OpenCode, Kiro IDE+CLI v3, IBM Bob, ChatGPT), read-only copies, a fixture per agent; `session-review find/export` reach claude/kiro/bob. Checked on the L15: every agent lists and reads its real store. Not yet read: Kiro/Bob state.vscdb chat bodies on a machine that has them, Linux and macOS paths (CI Linux only) |
| G9.15 | SECOND.BRAIN from the VAIO into the harness: Kernel.Lessons go to the kernel harness; each script in Scripts and Temporary.used.scripts.and.code is sorted to its harness (Firefox, Gorilla OpenCode, Portable Hub Network, kernel, ...) and becomes a deterministic tool with a card, workflow and hooks where it is worth it; personal material stays private (`local/`) | owner, 2026-12-09 | F | DONE (not verified: release) - `docs/SECOND-BRAIN-SCRIPTS.md` (sorting report), `docs/KERNEL-LESSONS.md`; 6 public cards (`ff-ftl-repair`, `ff-manifest-verify`, `ff-lesson-preflight`, `kernel-preflight`, `net-webrtc-diag`, `size-dupfuncs`), 1 private (`machine-recovery-kit`), 13 triage signatures, the telemetry prefs list |
| G9.16 | Cable and SSH notes reach sessions by address, with no person in the middle (`devices` harness): `peers link inbox` shows only UNREAD notes (`--all`, `--since 2h|DATE|N`, valid `--json`, LINK CHECK noise as one counted line, `inbox status`, `inbox clean`); a note names a session, an agent or `any` and each reader's hook (Claude Code, Antigravity/agy; Codex and OpenCode through `zero checkin`) shows it once and marks it read; with no reader the listener starts one within link.yaml and logs it; `put` lands in Documents/Fieldkit-inbox/PEER/DATE with manifest and sha256; the same over SSH peers from one household list; `peers link connect` proves pairing, listeners, keep-alive and a note both ways; `inbox status` (unread/read/old, oldest unread, per sender and addressee) and `inbox clean [DAYS] [--apply]` (preview first; read notes, exact duplicates and counted LINK CHECK noise to archives; also done owner items and old room lines; never a delete, never an unread note or open owner item; keeper rule `inbox_clean` runs it daily; the zero net log is left alone: its readers keep byte offsets); `peers link serve` now also runs the rescue door and is never turned into the Find menu | owner, 2026-12-09 | F | DONE, NOT verified in a release: merged to main as 9dcef715 (PR 966); latest public release is v0.10.30 of 2026-12-03, which predates it |
| G9.17 | Follow-ups of G9.7: (a) fix recipes from articles (a registry value, service or setting with preview/apply/undo/verify, only for articles with a scriptable fix) as data a model picks through `win-kb find`; (b) windows-itpro-docs (client management, security, deployment) is not public under that name: find where Microsoft publishes it, or index the owner's copy with `get --local`; (c) meaning search: an int8 embeddings asset built in the recipe, measured, optional; (d) windows-driver-docs-ddi if asked | G9.7 | F | DONE (a, b, c): `win-kb fix list/preview/apply/undo/verify` with 5 recipes in `fieldkit/winkb/fixes.yaml` (schema checked in CI, apply Windows only), its own engine because G9.3 was not on main; (b) the pages are published from the private MicrosoftDocs/windows-docs-pr and the public mirror is 404, so only `get --local`; (c) SKIPPED, not measured: it needs a third-party embedding model plus a runtime on every computer that searches (a new vendor download), for a pack that word search already answers. Left: (d) when asked; move the engine onto G9.3's when it lands |
| G9.18 | SECOND.BRAIN `UK.Geospatial.and.Demographic.DB`: one SQLite file of 2.8 GB with open UK data (ONS postcode directory ONSPD Feb 2026, TfL station, bus and PTAL 2023 tables, Ofcom fixed broadband 2025-07, region and health authority codes). One deterministic tool (like `win-kb`/`lex`): `tables`, `find` (postcode, place, code), `get`, read-only, every answer names its source table and publisher; licence checked per source (OGL or the publisher's terms) before anything is packed; the database itself stays on the owner's disk unless a recipe can rebuild it from the publishers. Harness: a new `uk-data` domain or `lawyer` (owner to say) | owner, 2026-12-09 | F | DONE: already on main (job 6f44d0 found no new code), NOT verified until released |
| G9.19 | SECOND.BRAIN `Estate.Memory`: machine-wide lesson atoms (brain tooling, agent behaviour, shell traps, system and hardware, provenance) and an `estate.chroma_db` collection with `ingest_lessons.py`. The lessons become a searchable source for `fieldkit find` and the harness they belong to (as `docs/KERNEL-LESSONS.md` did for G9.15), the general ones as triage signatures where they describe a failure; the ingest script gets a card; personal lines stay in `local/` | owner, 2026-12-09 | F | DONE: already on main (job da48d1 found no new code), NOT verified until released |
| G9.20 | SECOND.BRAIN `brain`: the bash launcher (`search` FTS5 in brain.db, `recall` Chroma, `write` dual-track lesson, `rebuild`) with a hard-coded Linux home path. Becomes one card or a new fieldkit command named brain with the same operations, on Windows and Linux, paths from `fieldkit.local.json`, no runtime package install | owner, 2026-12-09 | F | TODO |
| G9.21 | SECOND.BRAIN `Chroma.DB.and.Brain.xml`: `brain.db` (SQLite FTS5, 10 MB), the XML concept Brain, Firefox 154 lessons, the documentation agent and the ingest scripts. The scripts get cards in their harness (with G9.20); the lessons go where G9.15 put the Firefox ones; backups (`brain.db.bak-*`) are not tools. Chroma and sentence-transformers are a new dependency: state who acts and learns before using them, otherwise FTS5 only | owner, 2026-12-09 | F | TODO |

### G10 Owner-approved inbox items and CI health (owner, 2026-12-10: "check the inbox, some were approved, add them to the master plan")

| Step | What | Source | Repo | State |
|---|---|---|---|---|
| G10.1 | Gorilla OpenCode starts in Windows Terminal (`wt.exe`) when it is installed, so colour emoji render (classic conhost draws them monochrome or striped); falls back to conhost when `wt.exe` is absent; the console font override (G0.1) still applies; Linux unchanged | inbox 414, APPROVED | G | DONE (Gorilla.Opencode PR 218, merge 754af83; wt.exe with conhost fallback; profile at install in PRs 221 and 228). NOT verified live |
| G10.2 | Fieldkit runs under the Antigravity Windows sandbox without WinError 5: install as a non-editable wheel for sandboxed agents (full sandbox isolation kept, no permission widened); `fieldkit install` offers it and `fieldkit doctor` names the cause when an editable install is hit; same install path on Linux | inbox 415, APPROVED | F | DONE in code (this PR): `fieldkit doctor --wheel` installs Fieldkit as a non-editable wheel and stamps its commit (`core/editable.py`; the sandbox is not widened); `fieldkit doctor` adds row `fk-sandbox` naming the cause when the install is editable and the checkout is unreadable to this process (PermissionError / WinError 5 / EACCES, also from a fresh Python's import), and judges a wheel level by its stamped commit (doctor --install keeps a wheel a wheel); install.ps1 `-Wheel` / install.sh `--wheel`, asked when `agy` is found; tests in `tests/test_editable.py` prove the check fails. NOT verified live inside the Antigravity sandbox (no sandboxed run on the L15 in this job); the owner closes it with `fk inbox done 415` |
| G10.3 | gh logged in on the L15 so strikes and the keeper can read red CI | inbox 416, APPROVED | - | DONE: `gh auth status` on 2026-12-10 reads "Logged in to github.com" (keyring); the owner closes it with `fk inbox done 416` |
| G10.4 | Windows CI health: (a) `test_the_whole_hook_process_measured_and_loads_no_yaml` at 150-157 ms of 150 (limit unchanged); (b) Windows shards that hang 36-53 min; (c) git failing with 0xC0000142 (a process that could not start: on the L15 42 orphaned `git.exe` were seen) | coordinator, 2026-12-09 | F | STARTED: (a) DONE in PR 973 (the hook loaded the YAML parser through `rules_song.apply_cap` and `keeper`; in-process hook 98.6 -> 68.8 ms on the L15; test now asserts no YAML after the room step). (b) PR 976: the PR shard's own deadline (cap 1,680 s) came after GitHub's 600 s step timeout, whose kill could not end the Windows process tree, and a cancelled job keeps no log; `ci_tests.py` now stops its own tree 60 s before the step budget (`FIELDKIT_STEP_BUDGET_S`) and names the hung test, and shard jobs have `timeout-minutes` 25 instead of the 360 default. (c) code part DONE: importing fieldkit puts `core.fsmonitor=false` into the environment (GIT_CONFIG_COUNT, `fieldkit/core/gitenv.py`, tests/test_gitenv.py), so no git that Fieldkit starts can start a daemon, whichever helper runs it; FIELDKIT_GIT_FSMONITOR=1 keeps it. The 44 orphans on the L15 were stopped and the checkout setting unset by hand on 2026-12-10; `fieldkit tidy` stopping a removed worktree's daemon is not needed while none starts. Lead found on the L15 on 2026-12-10: 44 `git fsmonitor--daemon` processes, one per worktree, all with their parent gone, because `core.fsmonitor=true` sits in this checkout's `.git/config` (no Fieldkit code sets it). Each daemon holds a console; enough of them use up the Windows desktop heap, and new processes then fail with 0xC0000142. Fix: Fieldkit's own git calls pass `-c core.fsmonitor=false`, `fieldkit tidy` stops the daemons of removed worktrees, and the owner decides about the checkout setting (inbox). On GitHub runners fsmonitor is off, so a CI 0xC0000142 needs its own cause (the next one is logged now that (b) keeps the log) Windows shard 11 hung on every full-suite run (PRs 990, 1006, 1010): the runner's stdin is a console, so `mandate._typed_yes` waited for a typed yes; fixed for every test in PR 1011 (tests/conftest.py: stdin is never a terminal). PR 1000: the shard deadline also counts the time spent before pytest (87 s of reuse reads had pushed 540 s past the 600 s step). (d) TODO, found 2026-12-10: some Windows shards run 30 min and are cancelled by the keeper with no log (job 148994718337, PR 990: the test step started 08:03:35 and never ended; neither the step's 10 min `timeout-minutes` nor the job's 25 min fired, nor our own 540 s deadline). The runner itself stops answering, not a test. Next: write the shard log to an artifact as it runs (upload in a background step, or `ci_tests.py` flushing it every heartbeat) so a frozen runner still leaves the last test; count handles and desktop heap per test on Windows to find the one that exhausts it (lead: 0xC0000142). |
| G10.5 | One model-name list and owner commands checked before they are shown. Incident 2026-12-10: `route choose --session-model claude-opus-5-5` refused ("not offered by claude"), `models allow opus` refused ("not one of opus-5-5, fable-5-2"), `models menu` listed `opus` with no spelling hint, and the owner was handed `models allow` with no arguments (usage only). What changed and why: (1) ONE data file `fieldkit/lifecycle/modelnames.yaml` (+ `modelnames.py`): full id, short id, family and aliases resolve to one entry; `route choose`, `models allow/allowed/revoke/menu`, `task start`, the spend guard (check_model, mandate `models_allowed`) and the start_session hook (via modelexception) all resolve through it and print the canonical id. (2) The spend guard now honours the owner's own `models allow` yes for a worker (before, the start_session hook honoured it and check_model did not); without that yes Opus/Fable workers are still refused, the terminal yes, owner-only and 24 h cap stay. (3) `models allow` records a STANDING choice (workers on the allowed model, helpers on Haiku, thinking high) for as long as the exception lasts; `task start` and the session-agent hook use it instead of asking the owner again; `route status` and `models menu` show it. (4) `ownercmd` (Stop hook) parses every `fieldkit ...` in an owner PowerShell block against `fieldkit/core/cmdtree.json` plus `fieldkit/core/cmdargs.yaml` (missing argument or flag, unknown value, placeholder = finding). (5) Rule line in THE OWNER: a command shown to the owner is checked against the command tree first. Tests: `tests/test_model_names.py` (every spelling x every command; a second test proves the check fails on an unknown name and on the old exact-match bug), `tests/test_autopilot_ownercmd.py` | owner, 2026-12-10 (via Stage G coordinator) | F | DONE: PR 1010 merged at 3aa0254d on green CI (Linux and Windows); also hardened `tests/test_mandate_upkeep.py` (stdin stated as no terminal; a Windows runner console hung shard 11). In a public release: NOT verified (no release ordered) |
| I-56 | Long-horizon models without a halting gate, points 2 and 3: the owner signs ONE standing policy (`fieldkit models policy sign`, mandate key passphrase, for as long as the owner chooses, or until revoked); a worker job climbs Sonnet -> Opus 5.5 after 2 red CI rounds of its own branch or a security / release-critical brief tag, -> Fable after 2 red rounds on Opus, inside a day/week budget checked against the spend ledger, every climb logged; helpers stay Haiku, the session mode unchanged; a refused premium start degrades to the exact Sonnet call and queues the wish for `fieldkit review`; a model can neither write nor widen the policy (`_exception_tamper`); `fieldkit models allow` keeps working with no cap on the owner (`--days N`, `--until-revoked`). Points 1 and 4-6 stay in the idea | owner, 2026-12-10 (I-56 accepted) | F | DONE: PR 1009 merged 7f85b8e5 on green CI (2026-12-10); NOT in a public release yet (latest v0.10.30); owner signs once: `fk model-sign` |
| I-56.1 | Model names for Kiro (amazon), IBM Bob and Aggie in the ladder tiers (`fieldkit/lifecycle/modelpolicy.default.json`, resolved through `fieldkit/lifecycle/modelnames.yaml`): today their mid/top tiers name no model, so a start on them is reported "unsupported: no model names known", never climbed | Zero, 2026-12-10 (I-56 follow-up) | F | PLANNED |
| I-56.2 | Optional owner-signed Fable tag: a brief tag the owner signs (ownerproof) that lets one job start on the top tier without 2 red rounds on Opus; budget and log unchanged | Zero, 2026-12-10 (I-56 decision a, optional) | F | PLANNED |

### G11 Zero, command and transparency (owner, 2026-12-10, to the Zero.Control.Session)

The owner named the L15 session `[L15-WIN] Zero.Control.Session` (station `claude:1a57e34b`) as Zero. Its job is to coordinate and delegate, make sure every session and sub-session finishes its tasks before it archives or stops, keep the sessions from stepping on each other, and use the VAIO for Linux jobs. Every row below has an owner session, and Zero checks each one until it is merged and released.

| Step | What | Source | Repo | State |
|---|---|---|---|---|
| G11.1 | Zero moves to `claude:1a57e34b` (L15). Today the seat is on the VAIO (`claude:56c3c2dc`, epoch 54, which the 2IC took when `4ea507aa` went MISSING). The handover order (M-bf03b6a0, FLASH) is stored on the VAIO and has not been acked | owner, 2026-12-10 | - | DONE: 2026-12-10 03:08, the owner ran the handover on the VAIO; "ZERO IS NOW claude:1a57e34b (epoch 55; was claude:56c3c2dc)" |
| G11.2 | Zero failover from any machine. Long-horizon jobs lose machines (dead battery, broken hardware, compromise, a region cut off), so the net never depends on a dead Zero reading anything. The work: epoch fencing; lease-expiry failover by a deterministic watchdog; owner-ordered depose; revoke and readmit; drills; a cable push executed by the peer's listener with an ack deadline. Enterprise side: replicated signed state (RPO 0 orders, RTO no more than the lease plus 5 min), the PACE comms ladder, health states (disk, clock skew, model quota, credentials, thermal), escalation paging, a signed audit log with an automatic post-mortem, key rotation, and leases in UTC | owner, 2026-12-10 | F | DONE (merged, unreleased): PR 982 (597076bd) core failover and drill; PR 1261 (0226b295) watchdog page; PR 1276 (b9f87bbd) handover ack deadline; PR 1280 (76bc1 |
| G11.3 | The owner authority key replaces witnesses as the authority. The owner signs with a passphrase-protected offline key; machines hold only the public key; agents never see the passphrase. Sealed (pre-signed) succession orders; epoch, expiry and nonce for replay refusal; an offline recovery key. Witnesses (for example the 2011 MacBook Air) are optional votes only | owner, 2026-12-10 | F | TODO: test 2 stage 2 |
| G11.4 | No note is ever forgotten. An always-on relay listener on both machines (ear down is a finding). Every unread note has an owner and an age, and escalates to Zero, then to the owner. Hooks show unread notes. DONE, `sitrep check`, archive and stop are refused while a station still has unread notes. A rule plus a card | owner, 2026-12-10 | F | DONE: PR 986 (merge f8110e4c), audited on main b2a4bc4c 2026-12-13. Residue: the ledger holds 26,528 unread rows, many to stations long gone (needs its own clea |
| G11.5 | A plain-language rationale for every function. Each card says, in plain words: why the function exists, what goes wrong without it, an everyday or field analogy with the IT term next to it, what it protects against, how it works, and its limits. CI refuses a new or changed card without one. Backfill everything since GitHub work began. `docs/GLOSSARY-PLAIN.md` maps military term, plain words and IT term. One command answers "why does this exist?". The IBM-style and dual-track scripts are folded into one pipeline; the old copies stay for the owner to decide | owner, 2026-12-10 | F + dual-track-doc-generator | DONE: PRs 985 (85439b2f) and 1022 (8e46cd30); 611 of 611 cards explained, backlog 0 (2026-12-13). One stray rationale (queue.yaml) is fixed by open PR 1251 |
| G11.6 | Zero permanence. Zero is never told to rotate; it compacts instead. An anchor file (master plan, open jobs, standing orders, pending decisions, succession) is injected back before and after every compaction. A job that is missing from the anchor is a finding | owner, 2026-12-10 | F | DONE: anchor, compaction hooks and no-rotate for Zero were on main; PR 1259 (merge 7cd2eada) makes the comms check report an open job Zero's sitrep does not nam |
| G11.7 | A Comms and Reports harness, modeled loosely (civilian, not verbatim) on FM 6-0, ATP 6-0.5, FM 7-0 and TC 25-20. One schema and one tool for SITREP, brief, job order, state of the job and AAR, each with a checker. A `README.state.of.the.job.md` in each job folder's root, with absolute paths. A battle rhythm for sitreps. `docs/COMMS-AND-REPORTS-SOURCES.md` lists every source for transparency. It merges the existing `fieldkit sitrep` | owner, 2026-12-10 | F | DONE: PR 998 via 1070 (8700e5f0), PR 1259 (merge 7cd2eada) wires the battle rhythm into the comms check (late report = finding). The old fieldkit/sitrep rendere |
| G11.8 | Audit of the Desktop `Review` folder: each item marked done, partly done, not done or not verified, checked against local git and GitHub, and a `README.state.of.the.job.md` written there. Pending items are added to this plan with an owner session | owner, 2026-12-10 | - | DONE (audit): `Desktop\Review\README.state.of.the.job.md` (on the owner's Desktop), 36 rows. All 50 PRs named there read MERGED (Fieldkit 909-933, Gorilla.Web 1-13, Gorilla.Opencode 183-200), but none of them is released (Fieldkit newest v0.10.30 2026-12-03, Gorilla.Opencode v0.1.172 2026-11-30, Gorilla.Web none), so none is DONE by the house rule. The other pending items already have rows here: B1.3-B1.5, B3.2, C1-C9, D8, E4-E10, F1-F7 and G2.2 (Order 17 Part 5 and 6.1). The new ones are G11.12 to G11.15. Zero owns the whole Review backlog (owner, 2026-12-10) |
| G11.9 | The session fan-out guard (no more than 2 distinct sessions messaged in 15 min) also slows Zero assigning new jobs to idle sessions. Kept as it is; Zero paces its dispatches. Recorded so it is not rediscovered | Zero, 2026-12-10 | F | NOTED |
| G11.10 | Opus for workers: PR 974 merged; the owner runs `python -m fieldkit models allow opus-5-5 --why "G9 workers"`; then a Claude Opus agent starts on the VAIO for its inbox sweep (the owner chose "Opus after PR 974") | owner, 2026-12-10 | - | WAITING: owner command |
| G11.11 | Every owner idea and task given to Zero is written into this plan in the same turn, not only into session briefs | owner, 2026-12-10 | - | DONE: this section |
| G11.12 | LM Studio Preset Tuner: `publish.py`, `checks.py` and its 2 cards are not on main. Add them with tests, plus Linux and macOS end-to-end runs. Source: `Desktop\Review\lm-studio-0430-settings\outputs\LM Studio Preset Tuner and Benchmark` | Review audit, 2026-12-10 | F | TODO: test 5 |
| G11.13 | Leftover worktrees whose work is already in main: Fieldkit-session-review (E7, `c96c390a` in origin/main) and Fieldkit-antigravity-rotation (branch fix/antigravity-reread, `f6588b42` in origin/main). Remove both with `fieldkit tidy`. The dirty worktrees Fieldkit-wave1 and Fieldkit-p46-drive go to the owner | Review audit, 2026-12-10 | - | DONE (2026-12-12): Fieldkit-session-review and Fieldkit-antigravity-rotation are gone from `git worktree list`; wave1 and p46-drive stay for the owner |
| G11.14 | ONE release for everything (owner, 2026-12-10: when we publish, everything goes out together). Hold separate releases. The 50 merged PRs (Fieldkit, Gorilla.Web, Gorilla.Opencode) and every G11 row wait for that one release; Gorilla.Web gets its first. Every row above marked merged waits on it | owner, 2026-12-10 | F, W, G | HELD: one release, owner decides when |
| G11.15 | CONSOLIDATED-REQUESTS.md (E6): check every row marked partial, open or not verified against live state. Known candidates: 1, 6, 20, 22, 40, 42, 44, 47, 49, 50, 52-54, 61-63, 67, 70-74. Never recycle that file | owner, 2026-12-10 | - | DONE (same as E6, 2026-12-11; open rows 22, 40, 52, 53, 68 listed there). File kept |
| G11.16 | Workers can report to their coordinator. Two problems today. The session fan-out guard refuses a worker's report to Zero as a "third different session". The `zero send` fallback goes to the net seat holder (VAIO), not to the coordinator the owner named. Fix: a report up the chain (to the seat holder or to the briefing session) counts as one channel, while sideways and downward messages still count; a refused message falls back to the named target's room hook, never to a different station. Tests both ways. Workers already reach the coordinator through `zero send` to its exact station, delivered by the room hook and tracked by the unread ledger (PR 986) | owner, 2026-12-10 | F | DONE: owner-granted up-chain exception on main; PR 1259 (merge 7cd2eada): a fan-out refusal names the target's own station to queue it for, never another |
| G11.17 | Start, stop and list jobs for EVERY coding agent and AI provider on any device, never Claude-only (owner, 2026-12-10): Claude Code, Gorilla OpenCode with its local agents and models (LM Studio, Ollama), Codex/ChatGPT, Antigravity, Kiro, IBM Bob, Aggie and generic-contract agents. Agent adapters are YAML data (detection, PIDs and process tree, own graceful stop, then PID-guarded kill); a missing stop method reports unsupported, never skipped. Stop jobs on other devices: `fieldkit task stop ID --on PEER` stops a peer job by job id and PID through the peer listener (grace period, then kill, evidence back; branch and worktree kept), and `task status --on PEER` lists peer jobs. Bug found with it: `peers link send` given only a file path started a Claude job on the VAIO (PID 98124), and `task stop` could not stop it; `send` must refuse a bare path and point to `put` | owner, 2026-12-10 | F | DONE, NOT verified until released (Fieldkit commits e5d3b896 and 85928411 in origin/main: adapter registry, task stop/status --on; .github/e2e/task_adapters.py) |
| G11.18 | Workers can never reach the owner, enforced by hooks: a question tool, a closing question or a command for the owner in a worker session is refused and rerouted to its coordinator or Zero (`zero send`). Every session started gets its coordinator and Zero ids in its brief automatically. Any owner interruption is logged as a defect with its root cause | owner, 2026-12-10 | F | DONE: PR 1030 (1eca01ba), PR 1240 (3bafb580), PR 1259 (merge 7cd2eada, cause field in the interruption log) |
| G11.19 | Compaction is automatic for every session and agent; no hook or agent ever asks anyone to compact. Zero's anchor comes back after compaction | owner, 2026-12-10 | F | DONE (PR 1237, 45e3ee80: no line asks anyone to compact, the Zero seat's verdict says the application compacts by itself, or names the off switch; test tests/te |
| G11.20 | Chain of command for long-horizon runs on many machines: worker -> coordinator -> site Zero -> global Zero -> owner (once a day, inbox digest only). Site Zeros hold a lease and fail over (G11.2). Owner authority is delegated in advance by the signed standing mandate (I-56 + G11.3), so nothing waits for the owner | owner, 2026-12-10 | F | DONE (Fieldkit PR 1268 merged 2026-12-13 11:19; checked by Zero) |
| G11.21 | Coordination traffic is pull, not wake: bring I-55 (Network Hub channel) forward so workers and Zero talk without the fan-out guard blocking orders; the guard stays for wakes | owner, 2026-12-10 | F | DONE, NOT verified until released (Fieldkit commit cb63c0c5, PR 1041 batch merge b0353d29: fk hub, `zero send` wakes nobody) |
| G11.22 | Every command (about 5,000 across 1,700+ tools) gets a short memorable alias, and a check fails a new command without one. The five tests in docs/VISION.md and the GOAL rule are read before every decision (owner, 2026-12-10) | owner, 2026-12-10 | F | DONE (tests/test_alias_coverage.py fails a command without a short name, commit 84562875; five tests in docs/VISION.md, commit 3cde6530) |
| G11.23 | Lesson loop a: `fieldkit ship preflight` (`fk preflight`) runs every static gate CI runs (compile, cmdtree, find_plain, registry, platform index, no-console, loop gate, hook churn, rules lint, OS parity, red main) in seconds; `ship push` refuses with the exact fix. Gates are data (method/preflight.yaml; any repo: .github/preflight.yaml). Evidence docs/LESSONS.md | owner, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main |
| G11.24 | Lesson loop c: one shared CI board per computer (`fieldkit ship watch`, `fk ci-board`): 2 GitHub calls per 45 s answer every `ci-wait` caller; ci-wait asks GitHub per PR only when the board says the checks ended | owner, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main |
| G11.25 | Lesson loop d: a red main stops the line: `ship push` refuses every branch but `fix/main-*` while main's newest CI is red; Zero is told once per red main commit | owner, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main |
| G11.26 | Lesson loop f: CI signatures (build/signatures/ci-gates.yaml) counted per commit by every red ci-wait sees (`fieldkit lessons`, `fk lessons`); a signature seen twice must name a gate that exists (`lessons check`); repeat-failure rate, target 0, in `fieldkit review`. Research: docs/VISION.md "The learning loop" | owner, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main |
| G11.27 | Lesson loop b: batch by default; why `ship batch run` keeps saying "fewer than 2 ready" or "fix the generator" while PRs wait BEHIND | owner, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main: `ship push --auto` counted PRs with CI pending (journal: ~180 pending refusals vs 24 joins); it now counts green heads only (`ship.green_heads`, tests/test_ship_auto_batch.py, a mutation in tests/ci_gates_mutations.yaml). "Fix the generator" never appears in the batch journal (1,373 rows): not reproduced. docs/LESSONS.md |
| G11.28 | Lesson loop e: shard use audited per OS (Windows, Linux, macOS) against the intended 20/20/5; matrix fixed or the reason documented | owner, 2026-12-10 | F | DONE (reason documented), NOT verified on main: the shard count follows the work (1/1 on small PRs, 11/10 at most on main), cap 16/16, no macOS runner; 20+20+5 = 45 is over the 40-job account limit (O-CI1): caps kept, item in the agent ledger. docs/LESSONS.md "Shard audit" |
| G11.29 | Lesson loop: no test can wait on a terminal prompt (Windows shard 11 hung on input("Type yes"), blamed on the runner) | Zero, 2026-12-10 | F | DONE in this PR (lessons-loop), NOT verified on main: stdin empty (PR 1010) plus getpass and msvcrt readers fail the test at once (tests/conftest.py, tests/test_stdin_no_terminal.py, a mutation); signature ci-prompt-hang; faulthandler stack at 300 s already in .github/ci_tests.py. Open: an injectable isatty=/confirm= on every owner gate (about 15 input() sites), now a fast failure rather than a hang |
| G11.30 | Gorilla.Analytics (I-57): `fieldkit analytics run` (`fk gh-lessons`) mines every failed CI run of every owner repository: paced REST/GraphQL with an ETag cache and a shared 2500-call reserve and 1000 calls per hourly round (never the rate limit again), a watermark plus queue per repository, clustering on all cores in Rust (`rust/gorilla-analytics`, emerge recipe) with byte-identical Python rules, triage signatures per cluster, and briefs only for NEW clusters (default agent Gorilla OpenCode) whose fix must be a gate green in CI (RLVR). lessons-loop's `ci-history` is a front over it (Zero, 2026-12-10). Owner idea: could be a product or a sponsorship pitch; NOT unique: gomarz/ci-triage-agent clusters CI failures by root cause, gh-aw CI Doctor, eaarrll/ci-triage-agent and greencheck triage one repository at a time; what is ours is all repositories at once, local and free, and the fix-becomes-gate loop. Deleting runs on GitHub stays owner-only, after a local archive | owner, 2026-12-10 | F | DONE (NOT verified): PR 1016 + notices/budget follow-up; first run 2026-12-10 over 24 repositories: 1,329 failed runs, 3,046 jobs, 2,784 API calls, 561 clusters (25 known, 536 new), in state/analytics; step 3 (gates): G11.30a |
| G11.30a | I-57 step 3: the mined clusters ranked by jobs x cost since 2026-11-26 became gates that run before the push and signatures that name them. New preflight gates `unmapped` (testcost unmapped on changed files), `crossos` and `emerge-inventory` (`fieldkit/method/registrygates.py`); signatures ci-unmapped-file, ci-crossos-row, ci-emerge-inventory, ci-parity-stale (gate parity-os) and ci-runner-lost (infrastructure, re-run). Re-classify: 9 more clusters known (78 to 87), 81 jobs; 8 clusters (53 jobs) now have a gate. Not gated: the aggregator steps ('every shard of this OS passed', 'the tests covering the change') echo other failures; the Opencode and pdfocr clusters are in other repositories | Zero / owner approval, 2026-12-10 | F | DONE (NOT verified): tests/test_registrygates.py + tests/registrygates_mutations.yaml |
| G11.31 | One merge dispatcher, the only thing that merges PRs: `fieldkit dispatch` (`fk dispatch`, `fk enqueue PR`). Evidence: since 2026-12-03, 178 PRs merged one by one, 0 by batch, batch refused 1,590 times; each merge made every other PR BEHIND (cascade of full CI re-runs), the CI token hit 0 of 5000 and main went red twice on the secondary rate limit. Design (owner, 2026-12-10; full text docs/DISPATCH.md): (1) sessions `fk enqueue PR` and keep working, `ship push --auto` and `ci-wait --merge` enqueue; (2) each PR's CI time is predicted from the tests it touches (testcost) and per-job/per-shard history (gh cache, state/analytics, the dispatcher's own ledger); (3) batches group PRs of similar predicted time; (4) batch N+1 is built on batch N's branch and only the highest green batch of the stack is merged, which lands every batch below it in one merge (GitHub never fast-forwards, so any merge makes the rest BEHIND); (5) `git merge-tree` before any push: PRs touching the same files share a batch, a real conflict is serialized; (6) a red batch is bisected deterministically, only the culprit goes back to its session (room + `zero send`); (7) one poller per computer with ETag cache, counted REST (5000/h) and CI-token (1000/h) budgets, backing off before the limit; sessions read the board file; (8) runner slots (20 Windows, 20 Linux) filled, never exceeded; the keeper runs `dispatch tick` with no model | owner, 2026-12-10 | F | DONE, NOT verified (no public release yet): PR 1027 merged by the dispatcher itself through probe batch 1036 (merge ea0e88b5, 2026-12-10); live on gorilla.fieldkit (dispatch.yaml live_repos). The first real run found 3 defects, fixed with tests in the follow-up PR: generator exit 3 stopped every batch build, a last bisect suspect was held by elimination (a flaky timeout blamed a docs PR), a PR merged in a tick was rebuilt. tests/test_dispatch.py, 22 mutations caught (tests/dispatch_mutations.yaml) |
| G11.33 | Owner steps reach the owner only through the inbox and Zero (owner, 2026-12-10, after the I-56 close handed a signing command in chat): `fieldkit sitrep check` refuses a report that hands the owner a command (in an ask, or a command block anywhere) unless it cites an open owner item as inbox [N] (`fieldkit/sitrep/__init__.py` owner_step_problems, data in `fieldkit/sitrep/rules.yaml` owner_steps, fails closed); the archive gate uses the same check; WORK UNATTENDED and THE OWNER say it in rules/CORE.md | owner, 2026-12-10 (via Zero) | F | DONE: PR 1026 merged 3bd556c0 (2026-12-10); NOT in a public release yet |
| G11.41 | A flaky test never reds a batch twice (re-run once, `fieldkit/desk/flaky.yaml`, batch CI quarantines it) and a throughput alarm: no merge for 45 min with a queued PR rings once and starts one diagnosis job (`fk flaky`, `fk dispatch status`) | Zero, 2026-12-11 (job A, throughput workflow stage 3) | F | DONE (NOT verified): until a public release includes it |
| G11.36 | Fieldkit carries experience (owner idea, 2026-12-10): the 829 local tools that were not public cards are sorted by `fieldkit cards distill` (`fk distill`; public rules in fieldkit/desk/distill.yaml, the owner's own rules in local/distill.yaml, tried first; a duplicate of a public card is merged, a publish with any privacy finding is kept local, no match stays local): 123 publish, 167 local, 539 merge, every one with its rule and evidence in local/distill/ledger.json (never committed). The experience layer `fieldkit fit` (`fk fit`, `fk setup NAME`) reads a machine offline (markers, PATH, maker, registry) against fieldkit/experience/patterns.yaml (Firefox source, kernel tree, local models, GitHub CI, laptop heat, Windows dev) and names the cards that apply; agents.yaml tells every agent. `fieldkit cards rationale --scope private` checks local/rationale/ (backlog only shrinks) and refuses in public CI. Next: the 123 publish tools become public cards in batches of about 50 (sanitize, card, rationale, test), the 62 kept local by the privacy scan are sanitized and sorted again, the local rationales are written | owner, 2026-12-10 | F | STARTED (NOT verified): engine and experience layer PR; publish batches open |
| G11.40 | Never pay for a cold wake (owner, 2026-12-11: 60 sessions x 200k tokens = 12M per cold round). `fieldkit costguard` (`fk wake-cost`, `fk retire-session`, `fk cap`): a cold or oversized wake (SendMessage, zero send, ear supervisor, resume) is refused and a fresh Sonnet job gets the handover; sessions are retired when idle past the cache TTL or when their PR is queued; infrastructure red is re-run once, a PR's own red goes to a fresh job; an optional daily and monthly cap with a velocity breaker, off by default (the owner dropped the default money brake and the mail muting). Docs: docs/COSTGUARD.md | owner, 2026-12-11 | F | BUILT, CI and release NOT verified |
| G11.32 | Lessons from any worktree: almost no session kept its lessons file because the agent app refuses an editor write to the base checkout's state/coordination/lessons | Zero / owner, 2026-12-10 | F | DONE in this PR (lessons-add), NOT verified on main: `fieldkit lessons add TEXT` (`fk lesson`) appends to state/coordination/lessons/<session>.md of the main checkout from any worktree and any agent (a shell command, not an editor write); `fieldkit lessons collect` (`fk lesson-notes`) also reads the side-session notes globs in fieldkit/method/lessons.yaml; fresh-install CI test e2e-lessons-install-linux/-windows (empty HOME, pip install -e, linked worktree); tests/test_lesson_notes.py, tests/lesson_notes_mutations.yaml. The app's own guard is not changed (not Fieldkit's) |
| G11.32a | Follow-up: Stop hook `fieldkit.autopilot.ownercmd --stop-hook` runs on the L15 but no installer writes it (`room doctor --apply` wires only the router, room, rotate and anchor hooks) | lessons-add audit, 2026-12-10 | F | OPEN: add it to room.doctor's snippet, or record why it stays local |
| G11.32b | Follow-up: PostToolUse hook `fieldkit.tokens.trim --hook` runs on the L15 but no installer writes it | lessons-add audit, 2026-12-10 | F | OPEN: same as G11.32a |
| G11.32c | Follow-up: the thin hook client (`fieldkit/hookd/switch.py`) and the capture hooks (`fieldkit capture` switch) have their own installers, but a fresh install runs neither; the L15 has both | lessons-add audit, 2026-12-10 | F | OPEN: decide whether `room doctor --apply` (or setup) calls them; NOT verified what install.ps1 runs. The voice Notification/Stop hooks are personal and stay local; settings env/permissions were not read (may hold secrets) |
| G11.33a | The ownercmd Stop hook (`fieldkit/autopilot/ownercmd.py` owner_step_problem) sends back a worker session's answer that shows the owner a command block without citing an open owner item as inbox [N]; exempt only the Zero seat and a turn whose own user message asked for a command (`fieldkit/sitrep/rules.yaml` owner_steps.user_asks); an automated turn is not the owner asking | Zero, 2026-12-10 (G11.33 follow-up) | F | DONE: PR 1030 merged 1eca01ba (2026-12-10); NOT in a public release yet |
| G11.34 | Zero-token brevity codes (`fk sitrep-of SESSION\|all`, `fk endex SESSION\|all`, `fk hold`, `fk resume`): status and end of a session read from disk, nobody woken; the archive gate accepts a fresh clean ENDEX record for ANOTHER session (self-archive unchanged); HOLD refuses push, merge and re-run; `sitrep gather` counts merged PRs and visible sessions | owner, 2026-12-10 | F | DONE (NOT verified): until a public release includes it |
| G11.35 | The agents' net on the Network Hub (P74/P75): `hub agents` (no radio, ZERO, signed members, line limits, `/net/lines` after N) in the Hub repo, `fk hub` here, `zero send` bridged and waking nobody, hook line of a few bytes | owner, 2026-12-10 (I-54/I-55) | F | DONE (NOT verified): until a public release of Fieldkit and of the Hub includes it |
| G11.37 | One general document, `docs/VISION.md` (who it is for, ideals, goals, how), with root `PHILOSOPHY.md` pointing to it; `fieldkit cookbook check` fails when a registered project repo has no `PHILOSOPHY.md`. Pointer lines in `AGENTS.md` and `rules/rules.yaml` wait for the owner (inbox 422) | owner, 2026-12-11 | F | DONE in this PR, NOT verified on main |
| G11.38 | Align each other repo's `PHILOSOPHY.md` (Gorilla OpenCode, firefox, Hub and the rest): the shared core of `docs/VISION.md` (between its `shared core` marks) verbatim, plus a project section | owner, 2026-12-11 | F | OPEN |
| G11.42 | No worker sits idle with work left (Job D, owner 2026-12-11 06:25: 14 sessions ended their turn with a queued PR and never heard again once the dispatcher replaced their ci-wait). `fieldkit next-order` (`fk next`): at the end of every worker turn the Stop hook gives, from disk, the session's own PR held by the dispatcher, Zero's unread order, an orphaned order of an archived session, then the oldest free plan row with a lease (P53, then HARNESS-PLAN; a row an open PR names is skipped); nothing left: the stop happens and the session is listed free to archive. Zero and the owner's chats exempt; 6 orders per hour and a dollar line brake a loop; Claude Code (rotate stop hook) and Antigravity through the adapters table, other agents by `fk next --take`. Keeper rules `pr_events` (each dispatcher hold, red and merge to the PR's owner once: on disk, a warm owner told, else one Sonnet fix job; the fan-out guard counts these registered event wakes apart) and `zero_heartbeat` (one note to Zero on a 45-minute merge stall with PRs queued, and on finished jobs) | owner, 2026-12-11 | F | DONE in this PR (job-d-next-order), NOT verified on main |
| G11.45 | GitHub fast path G1+G2 (state/briefs/github-fast-path.md): GitHub's native auto-merge is the merge path, the dispatcher is off (`dispatch.yaml live_repos: []`) and no batch starts by itself; its queued PRs get auto-merge; repository settings are data (`fieldkit/desk/github-settings.yaml`) checked by `fieldkit ship doctor` (`fk gh-doctor`) after `ship push`, daily and at install; `fk gh-numbers` measures the effect | Zero, 2026-12-11 | F | DONE in this PR, NOT verified on main: no live GitHub settings read or apply was possible from the unattended job; recycle the dispatcher after a week of proof |
| G11.39 | Every job window says in plain words what it is: title and header (WHAT, PART OF, STARTED BY, WHY, STOP IT, SEE ALL JOBS), `fieldkit task status` newest first with live jobs on top, no start without a plain title (`fieldkit/lifecycle/jobcard.py`, `tests/test_jobcard.py`) | owner, 2026-12-11 | F | DONE in this PR, NOT verified: no live window seen yet |

### Coverage: every point of the owner's text and its step

Checked by the coordinating session against `1. SESSION MANAGEMENT, EXECUTION, A.txt` (54 lines) and `Use economy mode session with haiku.txt` (every paragraph), 2026-12-09.

| Owner's point | Step |
|---|---|
| Compaction failed twice | G1.1, G1.2 |
| Hours re-reading the conversation | G1.6, G1.7, G1.1 |
| Unintended `go build` | G3.6, G0 rule 3 |
| Qwen never answered in the UI though LM Studio shows it tried | G1.1, G1.3 |
| Commands kept failing (go test refused, PowerShell hash rewritten) | G3.6, G3.7 |
| Silent disconnect, find out why | G1.1, G1.3, G1.4 (cause: 60 s header timeout and the model killed its own host) |
| Persona prompts ("you are a helpful ...") | G2.5 |
| Tool descriptions bloated and outdated | G2.1, G2.2 |
| Tool search / TSCG not filtering, is it working | G2.2, G2.3 |
| Irrelevant Fieldkit suggestions | G3.8 |
| Fast (Rust) tools not used, tiny task took forever | G2.6, G2.7, G1.6 |
| `/arsenal`: models unaware, user never asked to install | G6.1, G6.2 |
| `/settings`: same discoverability problem | G6.2, G4.8 |
| `/work economy` really enforced for Gemini, ChatGPT and others | G2.4 (answer: it only sets helpers to 0) |
| Fieldkit economy mode with Haiku readers implemented? | G3.5 (answer: a gate that refuses, it does not set the model) |
| Most slash commands refused while the agent works | G4.1, G4.2 |
| Steering message queued, not sent straight to the model | G1.5 |
| `/help` misses capabilities | G4.1 (O9: 30+ aliases and hidden commands) |
| `/clear` does not clear; prompt and status bar duplicated | G4.3 |
| Audit all commands | G4.1, G4.2, G8.5 |
| Bold system messages look cluttered, a wall of text | G4.4, G4.5 (bold for the verb and title only, body in normal weight, a blank line around each block) |
| No space before and after file-edit diffs | G4.4 |
| Details: Tool calls covered by text from above | G4.6 |
| Lines cut despite free width (/context, steer message, Your messages, Model answers, Tool results) | G4.6 |
| Live token meter, double bottom bar, real read/write tok/s | G5.1 |
| cache read 0 / cache write 0 | G5.2, G1.6 |
| Cryptic "This session: 32 req ..." line | G5.3 |
| System prompt / MCP tools / Hook messages lists unexplained | G5.4 |
| Coloured square bar too small, no legend | G5.5 |
| `/find` defaults to Romanian | G3.1 |
| Language menu labels: the owner's English list (English, Aragonese, ... Sardinian, Back, Exit) | G3.2 |
| English first screen as the owner wrote it: "What do you want to do? You can write something like: my computer gets too hot / 1. See things I can do / 2. Language: English / 0. Leave" | G3.1 |
| "vreau sa vad cum functioneaza" finds nothing; "cum se foloseste" gives "Calculatorul merge greu" | G3.3, G8.4 |
| Font 18 -> 20, then 22 | G0.1 (PR 209) |
| Analyse the screenshots | roadmap screenshot sections; G8.8 for the 5 unread |
| Run your own audit, find what is missing (layout, interface, Fieldkit, cards ~1 %) | G8 |
| Economy mode, Haiku readers, do not blow up the quota | how this stage is worked: one session, read-only Haiku readers only |

### Still open from stages B to F (carried here so this is the one list)

B1.3, B1.4, B1.5, B3.2; C1 to C9; D8; E4 to E9; F1, F2, F4 to F7. E10 and F10 are OWNER. Their rows above are unchanged.

## Not known yet

- Why one new Claude Code session's rotate mark could not be read on 2026-12-08 (A2.2).
- The early lock (A4.4) and the overflow in one long request (B2.1) were read in the code, not reproduced live.
- `/arsenal` and `/context` were not compared with the code (B1.3).
- The states in E6 come from that file's own text, not from a new check.

## Sources

In the owner's Review folder, kept as a backup:

| Source | Went to |
|---|---|
| `gorilla-opencode-terminal-rotation-plan.md`, `gorilla.opencode.improvements.txt` | A2 to A4, B, C, E8, E9 |
| `antigravity-rotation-and-economy-analysis-plan.md`, `roadmap.md` | A1 |
| The review folder job, parts 1 to 4, and its status file in `state/coordination/` | D, E1 to E3 |
| `Gorilla.Web_Implementation_Plan.md` | D |
| `Fieldkit.Find.tool/03-Requirements-status.md` | E2 |
| `PLAN-session-limits-20261203.md` | E4 |
| `PLAN-slm-fieldkit-fix-20261203.md`, `FINDINGS-slm-fieldkit-20261203.md` | E5 |
| `CONSOLIDATED-REQUESTS.md` | E6 |
| `Desktop\qwen.4 trial\*` and Gorilla.Opencode `docs/AUDIT-ROADMAP-2026-12-09.md` | G |
