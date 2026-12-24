# The first AI harness built for neurodivergent people

For people with ADHD, autism or dyslexia, people with no IT background, and people with no money. Free, offline, made for old laptops.

## What this is

Fieldkit is a free toolbox that runs on your own computer. It does the boring, repeatable parts of computer and software work for you, and it keeps AI coding assistants on a short, safe leash. You can use it alone at a terminal, with no AI and no internet, or together with an AI assistant. The commands are the same either way.

It is built for people with ADHD, autism, dyslexia or bipolar disorder, for people who never studied IT, and for old laptops.

## Should you download it?

Yes. If you installed version `v0.12.0` on a computer without the program *git*, most commands did not work. This version repairs that. If you are new, you can now install Fieldkit with a double click.

## Why this matters

The people Fieldkit is made for do not have developer programs on their computers. An installation that quietly needs one is a closed door. This version opens it, and every new version is now installed on clean computers before it is published.

---
# In plain language: everything in this release

This is the complete explanation, not a summary of one. Nothing below is behind a link.

<!-- plain-language track: in full, on this page -->

### Why this release exists

Version 0.12.0 came out a few hours before this one, and it had a fault we did not see. Fieldkit makes its own list of commands the first time it starts. To do that, it asked a developer program called *git* a question. Without git on the computer, it stopped, and most commands did not work.

We did not see it because every computer we tested on had git. We found it when we built the new installers and tried them on clean computers. It is like a flat-pack cupboard that needs a tool nobody put in the box: the people who made it all have that tool in their pocket.

### What you will notice

**It works without git**
- Before: On a computer without git, Fieldkit said that its own files were missing or damaged. Nothing was wrong with your computer, and you did nothing wrong.
- After:  Fieldkit makes its list of commands by itself. Git is needed only for work with git projects.
- Affects: Everyone who installed 0.12.0 without git

**Install it with a double click**
- Before: You had to open a terminal and copy commands.
- After:  There is one file for Windows, one for Debian, Ubuntu and Mint, and one for a Mac with an Intel processor. Open it and follow the pages. It brings what it needs, puts an icon on your computer, and leaves your AI programs alone unless you say yes.

![The Fieldkit icon you double-click after the installation](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.1/docs/img/v0.12.1/icon.png)
- Affects: Everyone new

**An update no longer takes the command away**
- Before: While Fieldkit updated itself, the word `fk` could be missing for up to 25 seconds, and one update could be installed several times.
- After:  The old command stays until the new one is ready, and one update is installed once. The update *to* this version still runs the old way, one last time.
- Affects: Everyone who updates

**An update leaves the other Python packages alone**
- Before: Some installations are a *copy*: the installer makes one when you type `--wheel`, or when it finds the Antigravity program. That copy shares a folder with other Python packages, some of which Fieldkit needs. The next automatic update would have moved them all aside. We found this before it could happen: this version is the first one it could have happened with.
- After:  0.12.1 stops that. The old version tries, notices that something is wrong, and puts every file back.
- Affects: Only people with such a copy. Please install 0.12.1 once more by hand, before you start an AI program.

### Deliberately not done

- **No paid signature** — Windows and Mac may warn that they do not know who made the file. A signature costs money every year. The next section says how to check the file yourself.
- **No file for a Mac with an Apple processor** — We have none to test on. The terminal way in `INSTALL.md` is there for it.

### Privacy and security

Nothing new is sent anywhere. There is no account and no tracking. Each file has a fingerprint, a long number, in `SHA256SUMS-v0.12.1.txt` on this page. If the number of your file is the same, it is the file we published.

### How to install

**Before you start:**
- Windows 10 or 11, or
- Debian, Ubuntu or Mint with Python 3.11 or newer (the system adds it), or
- a Mac with an Intel processor and macOS 10.13 or newer

**Step 1:** Download one file from the list *Assets* on this page. Windows: the file that ends in `setup.exe` (about 71 MB). Debian, Ubuntu and Mint: `.deb` (about 34 MB). Mac: `.pkg` (about 69 MB).
✓ The file is in your Downloads folder.

**Step 2:** Double-click it. If Windows warns you, choose **More info**, then **Run anyway**: the file has no paid signature. If a Mac warns you, close the warning, right-click the file and choose **Open**.
✓ The last page says that Fieldkit is installed.

**Step 3:** Double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.
✓ You see the menu.

**Step 4:** You already have Fieldkit? Update it instead. If `fk` does not work, use the file from step 1.
```
fk update
```
✓ The last line names version 0.12.1.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

### If something goes wrong

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above. If you want to be sure, compare the fingerprint first.
Status: known

**`fk` is not recognized in a terminal window that was already open**
A window that is open does not learn new words.
What to do: Open a new terminal window.
Status: known

**You used `--wheel` or have Antigravity, and you still have 0.12.0**
The old version tries to update every 10 minutes, fails safely, and tries again.
What to do: Install 0.12.1 the same way as the first time. Then it stops.
Status: known

### Common questions

**Q: Did 0.12.0 damage my computer?**
A: No. It could not start its commands. Nothing of yours was changed.

**Q: Do I need Python?**
A: Not on Windows or Mac: the file brings it. On Debian, Ubuntu and Mint the system adds it for you.

**Q: Will it run on my old laptop?**
A: It is designed for a laptop from about 2010 with 2 cores and 2 to 4 GB of memory. The new installers were tried on GitHub's computers, which are newer. Tell us if yours struggles.

### Bottom line

If you have 0.12.0, update. If you are new, download one file and double-click it. We shipped a fault because our own computers were too well equipped; from now on every version is installed on clean ones first.

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 0.12.0 has no commands on a computer without git | 📄 stated in input | reproduced twice from the 0.12.0 sources on 2026-12-24, and in the first run of .github/workflows/installers.yml |
| Each installer was installed, started and removed on a clean computer | 📄 stated in input | .github/workflows/installers.yml |
| An update of a --wheel install would have moved the other Python packages of its folder; 0.12.1 makes the old version put them back | 📄 stated in input | the real 0.12.0 updater run against a pretend package folder of 2,115 files, before and after, compared by hash (PR 3264) |
| `fk` missing for up to 25 seconds, one update installed three times | 📄 stated in input | measured on 2026-12-24 at 21:16 on the development laptop |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*

---

<!-- tools:begin (generated from fieldkit/desk/tools.yaml) -->
# Every tool in this release (394)

Each line is one tool that is new or changed since v0.12.0 (1): the command you type, what it does, and the systems it runs on. This list is made from the tool cards, so nothing the release carries is left off it. The tools that did not change follow the table by name; `fieldkit explain TOOL` explains any of them.

| command | what it does | runs on |
|---|---|---|
| `fieldkit teach` | A teaching log from a session transcript: every command a session ran, in order, with what came back | linux, darwin, windows |

## Unchanged since v0.12.0 (393)

`fieldkit academic` · `fieldkit accept` · `fieldkit admit` · `fieldkit kit agent-sandbox` · `fieldkit agents` · `fieldkit analytics` · `fieldkit antigravity` · `fieldkit antigravity check` · `fieldkit antigravity doors` · `fieldkit antigravity` · `fieldkit antigravity migrate-workflows` · `fieldkit antigravity start-session` · `fieldkit app` · `fieldkit appcapture` · `fieldkit autoaccept` · `fieldkit autopilot` · `fieldkit build-harness build-run` · `fieldkit build-harness capture` · `fieldkit build-harness clip-check` · `fieldkit build-harness decode-test` · `fieldkit build-harness leakgate` · `fieldkit build-harness leakgate-ci` · `fieldkit build-harness leakgate-selftest` · `fieldkit build-harness pref-bisect` · `fieldkit build-harness profile-check` · `fieldkit build-harness release-roundtrip` · `fieldkit build-harness release-shots` · `fieldkit build-harness request` · `fieldkit kit black-gorilla-theme` · `fieldkit kit blast-radius` · `fieldkit repair brace-parity-check` · `fieldkit brain` · `fieldkit brain-lessons` · `fieldkit brevity` · `fieldkit bugreport` · `fieldkit build-harness` · `fieldkit canary` · `fieldkit capture` · `fieldkit capture clean --json` · `fieldkit capture slate` · `fieldkit cards distill` · `catchup` · `fieldkit ci` · `fieldkit kit citation-fixer` · `fieldkit capture audit` · `fieldkit cmd` · `code-review` · `code-review-doctor` · `fieldkit compileonce` · `fieldkit cost` · `fieldkit cost firstcall` · `fieldkit repair cp1252-stdout-fix` · `debian-kernel-project` · `fieldkit default-terminal` · `fieldkit docs` · `fieldkit doctor` · `fieldkit drift` · `dual-track` · `fieldkit kit duplicate-report --action report` · `fieldkit kit elevate` · `fieldkit emerge` · `fieldkit kit env-bootstrap` · `fieldkit escalate` · `fieldkit eta` · `fieldkit evidence check` · `fieldkit evidence fetch` · `fieldkit evidence import` · `fieldkit repair evidence-macho-extract` · `fieldkit evidence render` · `fieldkit evidence search` · `fieldkit evidence show` · `fieldkit evidence sources check` · `fieldkit evidence sources find` · `fieldkit evidence sources probe` · `fieldkit exam` · `fieldkit explain` · `fieldkit kit fan-installer` · `fieldkit ff-ftl-repair` · `fieldkit ff-lesson-preflight` · `fieldkit ff-manifest-verify` · `fieldkit audio` · `fieldkit backup` · `fieldkit backup remind` · `fieldkit backup usb` · `fieldkit cookbook` · `fieldkit cv` · `fieldkit find` · `fieldkit firefox` · `fieldkit firmware check` · `fieldkit gtk-theme check` · `fieldkit icons` · `fieldkit icons cache` · `fieldkit icons crisp` · `fieldkit jobs` · `fieldkit leftovers` · `fieldkit mac` · `fieldkit macair` · `fieldkit firefox oneshot` · `fieldkit kit firefox-scripts` · `fieldkit fit` · `fieldkit.aliases` · `fieldkit flow` · `fieldkit free` · `fieldkit friction` · `fieldkit gh` · `fieldkit github` · `fieldkit goal` · `fieldkit kit gohang` · `fieldkit audit --format json` · `fieldkit pipeline run gorilla-opencode` · `fieldkit size --json` · `fieldkit size newest --json` · `fieldkit size apply --json` · `fieldkit size bench --json` · `fieldkit size compare --json` · `fieldkit size copy --json` · `fieldkit size dupes --json` · `fieldkit size empty --json` · `fieldkit size find --json` · `fieldkit size free --json` · `fieldkit size hash --json` · `fieldkit size move --json` · `fieldkit size profile --json` · `fieldkit size recycle --json` · `fieldkit size reparse --json` · `fieldkit size trash --json` · `fieldkit size types --json` · `fieldkit size undo --json` · `fieldkit size watch --json` · `fieldkit kit gpnh-bench` · `gpudecode` · `fieldkit handoff` · `fieldkit handover` · `fieldkit capture project firefox` · `fieldkit capture project kernel` · `fieldkit capture project opencode` · `fieldkit harvest discover` · `fieldkit harvest --find` · `fieldkit hdmi` · `fieldkit kit hdmi-harness` · `hdmi-tv-wake` · `fieldkit heal-round` · `fieldkit hog` · `fieldkit hog budget` · `fieldkit hog churn` · `fieldkit hog consoles` · `fieldkit.hookd.switch` · `fieldkit hub` · `fieldkit i18n` · `fieldkit ideas` · `fieldkit idle report` · `fieldkit image` · `fieldkit inbox` · `fieldkit install preflight` · `install-ps1` · `install-sh` · `fieldkit install` · `fieldkit installed` · `fieldkit build-harness installer-test` · `fieldkit integration` · `inventory` · `fieldkit models jobmodel` · `fieldkit repair keep-both` · `fieldkit keeper tick` · `fieldkit kernel-preflight` · `fieldkit kerneltweak` · `fieldkit kpi` · `fieldkit laptop` · `fieldkit laptop rules` · `fieldkit build-harness leakgate-runs` · `fieldkit lessons add` · `fieldkit lessons check` · `fieldkit lessons collect` · `fieldkit lex find` · `fieldkit lex get` · `fieldkit lex silence` · `fieldkit lifecycle` · `linkcheck` · `fieldkit.core.longpath` · `fieldkit machine` · `fieldkit mandate` · `fieldkit mandate gate` · `fieldkit mandate inbox` · `fieldkit mandate install-hooks` · `fieldkit many` · `fieldkit kit markdir-ignore` · `fieldkit mcp` · `fieldkit merge-driver` · `fieldkit ship train` · `fieldkit metrics` · `fieldkit repair missing-import-fix` · `model-eval` · `model-eval-grade` · `fieldkit models` · `fieldkit models bench` · `fieldkit models gguf` · `fieldkit models menu` · `fieldkit models preset` · `fieldkit models profile` · `fieldkit models remember` · `fieldkit models scorecard` · `fieldkit models tune` · `fieldkit kit msdocs` · `fieldkit mutate` · `fieldkit net antenna` · `fieldkit net route` · `fieldkit kit nettriage` · `fieldkit network` · `fieldkit next` · `fieldkit build-harness night-pack` · `fieldkit observe` · `fieldkit office` · `fieldkit once` · `fieldkit onestart` · `fieldkit orchestrate` · `fieldkit orchestrate job` · `fieldkit orchestrate load` · `fieldkit orchestrate offload` · `fieldkit orchestrate place` · `fieldkit orchestrate job session` · `fieldkit orchestrate split` · `fieldkit overhead` · `fieldkit override` · `fieldkit pages` · `fieldkit parity` · `fieldkit parity os` · `fieldkit office form-bbox-check` · `fieldkit office fillable-check` · `fieldkit peers ear` · `fieldkit peers link` · `fieldkit peers link agents` · `fieldkit peers link connect` · `fieldkit peers link find` · `fieldkit peers link heal` · `fieldkit peers link inbox` · `fieldkit peers link keepalive` · `fieldkit peers link probe` · `fieldkit peers link relay` · `fieldkit peers link rescue` · `fieldkit peers link restart` · `fieldkit peers link setup` · `fieldkit peers link startcheck` · `fieldkit peers link toolset` · `fieldkit peers link verify-start` · `fieldkit peers link watchdog` · `fieldkit peers list` · `fieldkit peers send` · `fieldkit peers shot` · `fieldkit peers try` · `fieldkit peers type` · `fieldkit peers unread` · `fieldkit peers wait` · `fieldkit permanence check` · `pfind` · `fieldkit repair pid-guarded-stop` · `fieldkit pins` · `fieldkit pipeline` · `fieldkit plan` · `fieldkit repair plan-row-insert` · `fieldkit.desk.platformcheck` · `fieldkit pool plan` · `fieldkit portable` · `fieldkit power` · `fieldkit powertoys profile` · `fieldkit office pptx-chart-check` · `fieldkit office pptx-master-check` · `fieldkit office pptx-schema-verdict` · `fieldkit build-harness pref-conflicts` · `fieldkit prefix-diff` · `fieldkit.core.preflight` · `fieldkit kit preflight-backup` · `fieldkit prepare` · `fieldkit privacy scan` · `profilefix` · `fieldkit project` · `fieldkit kit prompt-audit` · `fieldkit kit prompt-tokens` · `fieldkit repair ps-compat-check` · `fieldkit repair pwsh-parent-chains` · `fieldkit repair pwsh-syntax-check` · `fieldkit pycache audit` · `fieldkit pycache compare` · `fieldkit pycache profile` · `fieldkit pycache warm` · `fieldkit pyliterals` · `fieldkit cards rationale` · `fieldkit recyclebin` · `fieldkit refcheck` · `fieldkit refusals` · `fieldkit regress` · `fieldkit release` · `fieldkit release check` · `fieldkit build-harness release-publish` · `fieldkit release table` · `fieldkit release verify` · `rental-inventory-photos` · `fieldkit repro compare` · `fieldkit review` · `fieldkit roadmap` · `fieldkit.autopilot.room` · `fieldkit rotate` · `fieldkit roundup` · `fieldkit route` · `fieldkit rules` · `fieldkit rules` · `fieldkit runbook` · `fieldkit scratch` · `fieldkit.lifecycle.screenguard` · `searchfox` · `fieldkit send` · `sensors-gorilla` · `fieldkit session` · `fieldkit sessions` · `fieldkit agent-sessions control` · `fieldkit sessions hidden` · `fieldkit sessions tag` · `fieldkit ship` · `fieldkit ship preflight` · `fieldkit shot` · `fieldkit shot` · `fieldkit shot speedtest` · `fieldkit shot verdict` · `fieldkit signin` · `fieldkit sitrep` · `fieldkit size-dupfuncs` · `fieldkit skills validate --strict` · `fieldkit skills package` · `fieldkit skills sets` · `fieldkit skills` · `fieldkit snapshot diff` · `fieldkit software` · `fieldkit stranger` · `fieldkit survey` · `fieldkit kit sweep-encoding` · `fieldkit sync` · `fieldkit ownership take-drive` · `fieldkit ownership take` · `fieldkit ownership install-helper` · `fieldkit task` · `fieldkit task adapters` · `fieldkit telemetry` · `fieldkit terminal` · `fieldkit testcost` · `fieldkit tester-path` · `fieldkit theme` · `fieldkit thermal budget` · `fieldkit thermal ensure` · `fieldkit thermal monitor` · `fieldkit thermal profile` · `thermal-profile-daemon` · `fieldkit thermal sensors` · `fieldkit tidy` · `fieldkit timers` · `fieldkit tinymodel dataset` · `fieldkit kit tool-discipline-benchmark` · `fieldkit.autopilot.toolrouter` · `fieldkit tools external` · `fieldkit repair tpfan-config-verify` · `fieldkit.desk.trashmenu` · `fieldkit tree` · `fieldkit trim` · `fieldkit uk-data` · `fieldkit undo` · `fieldkit update` · `fieldkit kit validate-json` · `fieldkit kit validate-pwsh` · `videokit` · `fieldkit ideas vision-check` · `fieldkit voice` · `fieldkit wait` · `fieldkit web browsers` · `fieldkit web doctor` · `fieldkit web download` · `fieldkit web fetch` · `fieldkit web more` · `fieldkit web search` · `fieldkit webtest` · `fieldkit wifi card` · `fieldkit wifi channels` · `fieldkit wifi doctor` · `fieldkit wifi scan` · `fieldkit wifi upgrade` · `fieldkit kit wifiradios` · `fieldkit win-kb find` · `fieldkit win-kb fix` · `fieldkit win-kb get` · `fieldkit winadmin` · `fieldkit kit windows-diagnostics` · `wintrace` · `fieldkit wintweak` · `fieldkit repair worktree-classify-recycle` · `fieldkit xzcheck` · `fieldkit zero`

## Why these tools exist (1 of 1 explained so far)

The problem each tool solves and the danger it covers, in plain words. The full explanation of any tool: `fieldkit explain TOOL`.

- **`fieldkit teach`**: After an agent finishes a job, the person has no idea which steps were actually taken. It protects against: Lost know-how and unverifiable claims about what was run.
<!-- tools:end -->

---

<!-- defaults:begin (generated from docs/release/defaults) -->
# Defaults chosen in this release (1)

Each default below is explained in plain words first: what it is, why, and how to change it. You can always choose differently.

## Jobs start on the cheaper model (Sonnet, medium effort)

**What:** Fieldkit starts each job on Sonnet with medium effort, and climbs to a stronger model only when a job fails.

**Why:** It costs less per FINISHED job, even after paying for every failed try. From 460 real jobs over six months,
priced from their token counts: starting on Sonnet Medium cost $1.87 per finished job; starting on Opus Medium
cost $10.45. Of 337 jobs started on Sonnet Medium, only 2 ever needed Opus.

**Like:** A cheaper mechanic who fixes the car alone 99 times out of 100 costs you less overall than always going to the expensive one, even counting the rare car he has to send on.

**How to change it:** Pick your own model and effort for any job with `fk models menu`. The default never locks you in.

**Limits:** Few recorded jobs climbed to Opus, because Opus was only allowed at times. The weekly `fk scorecard` run keeps checking, and the default changes when the money says so.

# Defaults: for developers

## Jobs start on the cheaper model (Sonnet, medium effort)

- `fk scorecard`: real $ per finished job per kind of task and per way of starting; a chain is every try of the
  same work on any model; each message id is counted once; prices from `tokens/prices.json`; NO_DATA / NO_PRICE
  instead of guesses; output `cost.routing.md` / `cost.routing.yaml`; runs weekly.
- `routing.yaml` `triage.by_kind`: start sonnet medium for every kind, climb on failure (sonnet high, then opus
  high), degrade to sonnet when Opus is refused; Fable only with the owner's yes.
- Break-even: Sonnet-first stays cheaper while fewer than about 60% of jobs need Opus (worst case, two Sonnet
  failures then Opus from scratch, about $13.70 against $10.45). Measured: under 1%.
- Why an earlier version was reversed: it routed PR and Python work to Opus on first-try success rates; real money
  showed Opus first costs 4-6x more per finished job. Money questions are decided on money.

<!-- defaults:end -->

## Every short command, in plain words

Type `fk NAME` (or `fk NAME value`): it shows the full command, then runs it. Grouped by what it starts.

**academic**

- `fk ac` - school and university work: one tool, the step is the next word (fk ac countries, fk ac check, fk ac refs)

**agent-sessions**

- `fk id` - the id of this session, for any coding agent (Claude Code, Codex, Antigravity, Kiro, ...)
- `fk session.control` - control your AI sessions: pick, stop, pause, resume, restart, clear context; here and on linked computers
- `fk sessions` - your open AI sessions as one table: id, last active, agent, title; sessions another started sit under it
- `fk sessions-find` - find a past session of any coding agent (Claude Code, Codex, Antigravity, agy, Gorilla OpenCode, Kiro, IBM Bob, ChatGPT) by id, title or project
- `fk sessions-read` - print one session of any coding agent as readable text, read-only
- `fk sessions-where` - where each coding agent keeps its sessions on this computer, and which of those exist

**agents**

- `fk agents` - ask another agent in Economy mode or check SSH readiness

**analytics**

- `fk gh-lessons` - learn from every failed check on GitHub: read, group, show what is new

**antigravity**

- `fk ag-export` - save the newest Antigravity session as a Markdown file on your Desktop (the app has no export button); add an ID or --out to choose

**audio**

- `fk speaker-loudness-fix` - Loudness compressor for quiet laptop speakers with undo (old name kept)
- `fk speaker-loudness-status` - Is the speaker loudness compressor installed and active (old name kept)

**audit**

- `fk audit` - every audit: requests, ci, claims, git and more
- `fk relapse` - which failures came back after a promise to repair them, read from a session log

**brevity**

- `fk endex` - end a session safely: archive, wait or one wake line (SESSION or all)
- `fk hold` - stop every push, merge and re-run until resume
- `fk resume` - lift the hold: pushes and merges run again
- `fk sitrep-of` - what a session is doing, read from disk, nobody woken (SESSION or all)

**bugreport**

- `fk bug.report` - report a bug or ask for a feature upstream, one step at a time

**build-harness**

- `fk bh` - the Firefox build harness: one tool, the step is the next word (fk bh status, fk bh next, fk bh start)
- `fk symptom` - describe what you see; get the tool that diagnoses it

**capture**

- `fk agy-clean` - preview and confirm sending eligible Antigravity data to Trash
- `fk antigravity-clean` - preview and confirm sending eligible Antigravity data to Trash
- `fk bob` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk bob-clean` - preview and confirm sending eligible IBM Bob data to Trash
- `fk bob-ide` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk bobide` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk claude` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk claude-clean` - preview and confirm sending eligible Claude data to Trash
- `fk claude-code` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk claude-desktop` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk clean-agy` - preview and confirm sending eligible Antigravity data to Trash
- `fk clean-antigravity` - preview and confirm sending eligible Antigravity data to Trash
- `fk clean-bob` - preview and confirm sending eligible IBM Bob data to Trash
- `fk clean-claude` - preview and confirm sending eligible Claude data to Trash
- `fk clean-codex` - preview and confirm sending eligible Codex data to Trash
- `fk clean-copilot` - preview and confirm sending eligible GitHub Copilot data to Trash
- `fk clean-gemini` - preview and confirm sending eligible Gemini CLI data to Trash
- `fk clean-gorilla-opencode` - preview and confirm sending eligible Gorilla OpenCode data to Trash
- `fk clean-kiro` - preview and confirm sending eligible Kiro data to Trash
- `fk clean-opencode` - preview and confirm sending eligible OpenCode data to Trash
- `fk clean-qwen` - preview and confirm sending eligible Qwen Code data to Trash
- `fk codex` - preview, list targets, or clean slate Codex CLI and App
- `fk codex-clean` - preview and confirm sending eligible Codex data to Trash
- `fk codex-cli` - preview, list targets, or clean slate Codex CLI and App
- `fk copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk copilot-clean` - preview and confirm sending eligible GitHub Copilot data to Trash
- `fk gemini` - preview, list targets, or clean slate Gemini CLI
- `fk gemini-clean` - preview and confirm sending eligible Gemini CLI data to Trash
- `fk gemini-cli` - preview, list targets, or clean slate Gemini CLI
- `fk gh-copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk github-copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk gorilla` - preview, list targets, or clean slate Gorilla OpenCode
- `fk gorilla-opencode` - preview, list targets, or clean slate Gorilla OpenCode
- `fk gorilla-opencode-clean` - preview and confirm sending eligible Gorilla OpenCode data to Trash
- `fk gorilla.opencode` - preview, list targets, or clean slate Gorilla OpenCode
- `fk ibm-bob` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk kiro` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kiro-clean` - preview and confirm sending eligible Kiro data to Trash
- `fk kiro-cli` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kiro-crew` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kirocrew` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk lesson-start` - start recording a lesson after the slate is clean
- `fk lesson-state` - is a lesson recording, for which lesson, until when
- `fk lesson-stop` - stop the lesson and distill what was recorded
- `fk open-code` - preview, list targets, or clean slate upstream OpenCode
- `fk opencode` - preview, list targets, or clean slate upstream OpenCode
- `fk opencode-clean` - preview and confirm sending eligible OpenCode data to Trash
- `fk qwen` - preview, list targets, or clean slate Qwen Code CLI and Desktop
- `fk qwen-clean` - preview and confirm sending eligible Qwen Code data to Trash
- `fk qwen-code` - preview, list targets, or clean slate Qwen Code CLI and Desktop
- `fk slate` - every folder where agents left scripts: counts and full paths on one screen
- `fk slate-wipe` - preview, then (with --apply, you type WIPE) move agents' scratch to the Recycle Bin

**cards**

- `fk cards` - do tool cards still match commands?
- `fk distill` - sort your own tools: publish, keep private, or merge into an existing one

**ci**

- `fk ci-steps` - Run the CI workflow's job for this OS (old name kept)
- `fk ciaudit` - Audit what CI really ran across runs (old name kept)
- `fk flaky` - tests that failed once and passed again; batch checks skip them
- `fk gen` - rebuild the generated files (never committed)
- `fk mainred` - is main green, and which merge broke it
- `fk strikes` - Track branch CI strikes and parked branches (old name kept)
- `fk triage` - Recognize the failure in a build or CI log file (old name kept)
- `fk triage-learn` - Record a review fix as a triage signature (old name kept)

**cookbook**

- `fk home` - the one project a tool, recipe, skill or document belongs to, and all it owns
- `fk step` - the one step of a project's procedure (its cookbook) to do now
- `fk step-add` - add a step to a project's procedure; refused unless it is sound and proven
- `fk step-audit` - does every procedure step have a real hook, loop, gate or test behind it? exit 3 if not
- `fk step-done` - run that step's check; a pass moves to the next step, a fail stops
- `fk step-retire` - say that a procedure is not to be used any more, and which one to use
- `fk step-stale` - the procedures nobody has proved in the last 90 days
- `fk step-update` - change a step, or record that the procedure was seen working today

**cost**

- `fk costguard` - No cold wakes, retire idle sessions, money brake (old name kept)
- `fk economy` - check, apply, strip or restore agent economy settings
- `fk goal-cost` - What /goal costs and its warning before you turn it on (old name kept)
- `fk session-cost` - What an AI coding session costs in dollars (old name kept)
- `fk token-audit` - Where the tokens of AI coding sessions went (old name kept)

**costguard**

- `fk cap` - money spent today and this month, and your limit if you set one
- `fk retire-session` - write a session's handover and never wake it again
- `fk wake-cost` - what would waking that session cost? is it allowed?

**deadend**

- `fk deadend` - walk the first-run screens; fails when one ends with no key or command to go on

**default-terminal**

- `fk old-terminal` - put back the command window you had before use-terminal
- `fk use-terminal` - open every command window in Windows Terminal (undo: fk old-terminal)

**doctor**

- `fk core-doctor` - What this computer still needs before Fieldkit works (old name kept)
- `fk machine` - what this computer is, easy install
- `fk needs` - what every tool still needs here
- `fk ready` - is the small, core install complete?

**dual-track**

- `fk dual-track-cleanup` - Move the working files out of a docs folder once its Markdown is committed (old name kept)
- `fk dual-track-code-render` - Turn the filled document specs into Markdown and check them (old name kept)
- `fk dual-track-generator` - Prepare plain-language and developer documents for a source file or folder (old name kept)
- `fk dual-track-precheck` - Rule check of source files or a patch for left-behind defects (old name kept)
- `fk dual-track-release-prep` - Prepare release notes from a changelog or diff file (old name kept)
- `fk dual-track-release-render` - Turn the filled release-note specs into Markdown and check them (old name kept)
- `fk dual-track-session-prep` - Prepare documents about the work done in a git folder (old name kept)
- `fk dual-track-session-render` - Turn the filled session specs into Markdown and check them (old name kept)

**emerge**

- `fk build` - every build in one place: fk build list, fk build plan NAME, fk build run NAME, fk build status NAME
- `fk ff` - the Firefox build, step by step (fk ff status firefox-debian for the Linux one)

**find**

- `fk ask` - say what you want to do, see what Fieldkit has for it
- `fk harness` - the tools by the job they do (windows, firefox, github, ...); a name lists its tools
- `fk windows` - everything about Windows in one list: services and settings, the Microsoft docs index, take ownership, the trash menu, the Recycle Bin viewer

**fit**

- `fk fit` - what kind of developer machine this is, and which tools apply to it
- `fk setup` - the steps that set this machine up for one kind of work (fk fit names it)

**flow**

- `fk flow` - the one runner: run a workflow with checkpoints and resume, fit the plan to this machine, prove the speed
- `fk flow.bench` - speed test with synthetic logs: time, MB/s and RAM peak at three sizes
- `fk flow.plan` - how this machine reads big logs: readers, block size, RAM ceiling
- `fk flow.run` - run a workflow (data) step by step; a stopped run resumes at the first unfinished step
- `fk session.flow` - audit the whole week end to end, by itself, with resume

**gh**

- `fk ci-now` - GitHub sitrep: what runs and what waits right now (same as fk gh)
- `fk gh` - GitHub sitrep: runners used and free, the queue, pull requests, the last hour
- `fk gh-branches` - GitHub branches left over: merged or closed but not deleted, stale
- `fk gh-cache` - the GitHub Actions cache against its 10 GB limit; prune what no workflow makes
- `fk gh-close` - close a pull request another one carries (needs --why and --carried-by)
- `fk gh-docs` - what GitHub's own pages say about limits, checks, queues and rate limits, read from a local copy (--effects: the cause -> effect rules)
- `fk gh-findings` - GitHub roadblocks we measured, cost per day, fix; --check . scans a repo's workflows
- `fk gh-limits` - how many jobs GitHub lets run at once: documented, measured, and the 85 % we use; --measure re-runs the probe
- `fk gh-log` - why a pull request or run failed: first error, failing tests, known cause
- `fk gh-pr` - every open pull request with one verdict and the next step
- `fk gh-reds` - every red GitHub CI job sorted by failure kind, with the local check that catches each kind
- `fk gh-rerun` - re-run a failed GitHub run once per commit (only when GitHub says failed)
- `fk gh-runners` - check the self-hosted runner switch, its threat model and that no job can run a fork code on our machines
- `fk gh-runs` - GitHub runs now: running, waiting, failed, cancelled, with age and system
- `fk gh-since` - what happened on GitHub: merged per day, queue wait, main red to green
- `fk gh-speed` - GitHub throughput: merges per day against the goal, queue time, CI wall, slots, red by cause
- `fk gh-supersede` - cancel a queued main run that a newer main run already contains (proof, logged)
- `fk gh-update` - bring main into a pull request that is behind (GitHub update-branch)

**goal-cost**

- `fk goal.cost` - what /goal (repeat until done) costs in dollars, and the warning before you turn it on; fk goal.cost SESSION prices a real session

**guard**

- `fk heavy` - run any heavy command with the fan in Compile mode and the temperature watched

**harvest**

- `fk harvest` - read what every coding agent did: fk harvest discover finds their stores; fk harvest --find WORDS searches your scripts

**hog**

- `fk hung` - list Fieldkit programs stuck waiting for a key nobody can press; --stop ends them
- `fk liveness` - Process liveness: stalled, orphan or ok (old name kept)
- `fk procs` - Every process tree Fieldkit started (old name kept)
- `fk who` - who started this program, when and why (a name or a pid)

**hub**

- `fk hub` - the agents' live net: start, join, say, read, who, check, answer
- `fk hub-read` - new #main lines after your cursor, waiting up to 25 s

**ideas**

- `fk vision` - does any idea work AGAINST the goal? (adds a human step, a wait, a small cap): fk vision I-12 | --all

**inbox**

- `fk inbox` - things only you (the owner) can do
- `fk inbox-explain` - Zero: write an open inbox item's plain-words block (project, effects, advice)

**integration**

- `fk doors` - which tools lack a command door, a text-screen door, or work for one agent only
- `fk integrate` - write the pieces a new tool still lacks: skill, help, alias, platforms

**inventory**

- `fk code-count` - count code, tests, config and skills per project folder (was fk inventory)

**kit**

- `fk admin-run` - run an admin script with one Yes from the person (Windows)
- `fk backup-fresh` - is there a fresh backup of this file or folder?
- `fk black-theme` - a pure black, high-contrast desktop theme (Linux)
- `fk fan-install` - build and install helpers for the ThinkPad fan controller
- `fk ff-scripts` - working scripts for Firefox patch sets, call logs and privacy audits
- `fk fix-citations` - turn local Microsoft Learn paths into real web addresses
- `fk go-hang` - find the Go test package that hangs
- `fk hub-bench` - network hub and hotspot bench tests
- `fk json-check` - check that every JSON file in a folder parses
- `fk mojibake` - find text files with broken characters
- `fk ms-docs` - keep an offline copy of Microsoft Learn pages up to date
- `fk net-triage` - why is the internet not working? (Windows)
- `fk no-index` - tell search tools to skip one folder, and prove it
- `fk prompt-cost` - what written instructions cost and where they contradict
- `fk pwsh-check` - syntax-check every PowerShell script in a folder
- `fk safe-replace` - replace a file only if the change is small
- `fk same-files` - find files with identical content
- `fk sandbox` - run an untrusted agent inside a locked-down folder
- `fk token-count` - count the tokens in a text or file
- `fk tool-manners` - does a model use tools only when asked?
- `fk tools-missing` - list and install missing command-line tools
- `fk tv` - diagnose and connect an HDMI TV (Windows)
- `fk wifi-radios` - which wifi radios are here and what each really is
- `fk win-checks` - read-only Windows 11 checks and citation verification

**kpi**

- `fk gh-numbers` - the old name of fk kpi: merges per day and how long a green change waits
- `fk kpi` - are we on the way to 2000 merges a day: the 9 KPIs, the top blocker and who acts
- `fk where` - the ONE narrowest place now: merging, starting jobs or job length; also kpi compare, batch, seconds, rows, refusals

**lessons**

- `fk causes` - the three mistakes that came back most this week, and whether a check stops each
- `fk dont` - what NOT to build (hooks, loops, guards, CI, ports) and what works instead, with what it cost
- `fk lesson` - write down what failed and what fixed it, from any folder
- `fk lesson-notes` - every lesson any session wrote down, in one list
- `fk lessons` - how often a CI mistake came back after it was fixed
- `fk mistake` - a mistake happened again: record it from the template, then fill every barrier
- `fk slip` - write down that an agent made a known mistake again, with the proof

**lex**

- `fk law` - search UK legislation offline: passages and the legislation.gov.uk address to cite (not legal advice)
- `fk law-get` - install the UK legislation index (download, or --from-source from legislation.gov.uk)
- `fk law-pack` - make the release pack of the UK legislation index (what the emerge recipe lex runs)
- `fk law-silence` - what a reply left unanswered and which evasion tactics it uses (word overlap, no model)
- `fk law-sources` - which Acts are in the pack, the licence, and what is left out and why
- `fk law-status` - is the UK legislation index installed, which Acts, how many provisions

**mac**

- `fk mac` - can this computer reach the Mac?
- `fk mac-awake` - keep the Mac awake for a long job (2 hours)
- `fk mac-browser` - make the Gorilla browser the Mac's default, so sign-ins stop opening Safari (add --plan to only look)
- `fk mac-info` - what the Mac is: model, memory, macOS, disk
- `fk mac-retire` - move an old app (Safari.app) into the Mac's Trash folder, never deleting it
- `fk mac-screen` - a picture of the Mac's screen, here
- `fk mac-text` - the text in a Terminal window on the Mac

**mandate**

- `fk inbox-auto` - which inbox items your signed mandate approves by itself
- `fk inbox-auto-off` - owner: stop the mandate approving inbox items by itself
- `fk inbox-sweep` - approve now the open inbox items your mandate covers
- `fk inbox-why` - why the mandate would or would not approve inbox item N

**mcp**

- `fk mcp-eval` - Evaluate an MCP server with explicit opt-in model API calls (old name kept)
- `fk mcp-probe` - Speak MCP to a stdio server as a client: handshake, tool list and one call (old name kept)
- `fk mcp-remote` - Inspect tools or run one-shot calls against a remote HTTP/SSE MCP server (old name kept)

**mcp-remote**

- `fk mcp-call` - call a tool on a remote HTTP MCP server (use --dry-run to preview)
- `fk mcp-inspect` - inspect a remote HTTP MCP server: handshake and list tools

**models**

- `fk agent-models` - Keep Claude Code subagents on their pinned models (old name kept)
- `fk extreme-fable` - the top model as the brain, never swapped out (Opus executes, Haiku helps). It can drain your bank account: you type the most it may spend first. At a terminal
- `fk lmstudio-log` - Analyze LM Studio server logs per request and report Vulkan device lost (old name kept)
- `fk model-policy` - is the signed model ladder in force, and how much budget is left
- `fk model-preset` - LM Studio presets: list, blank, check, make
- `fk model-revoke` - stop the signed model ladder now
- `fk model-sign` - sign the model ladder once (owner, your passphrase)
- `fk model-test` - measure a local model's settings on this computer
- `fk model-wishes` - stronger models workers asked for and did not get
- `fk modelcatalog` - Verify a client's model ids, headers and catalogue against the backend reply (old name kept)
- `fk profile` - the model modes with price and tier (economy, crunch, budget, extreme-fable): fk profile use crunch | show | cost | ask MODEL --why W | check | ceiling DOLLARS
- `fk scorecard` - what a finished job really costs per model you start it on, from your own logs: fk scorecard
- `fk sign-in` - sign in to an installed coding agent with a free account

**mutate**

- `fk proofs` - which proof rows can no longer run because the code moved on? (fk proofs origin/main: only the ones your branch killed)

**network**

- `fk diag` - Short name for network diagnose (old name kept)
- `fk diagnose` - Offline diagnostic of Wi-Fi and network stack (old name kept)
- `fk join` - Join a saved Wi-Fi network (old name kept)
- `fk net-webrtc-diag` - WebRTC CPU, UDP socket and packet diagnostic for Firefox (old name kept)
- `fk network-connect` - Connect to a saved Wi-Fi network and verify internet (old name kept)
- `fk network-show` - Show Wi-Fi and network overview (old name kept)
- `fk reconnect` - Reconnect to a saved Wi-Fi network (old name kept)
- `fk watchdog` - Keep this laptop online and alert when offline (old name kept)
- `fk wifi` - Wi-Fi and network toolkit (old name kept)
- `fk wlan` - Wi-Fi and network toolkit (old name kept)

**office**

- `fk office-check` - office --check: what is on now, read-only (old name kept)

**override**

- `fk override` - get past a broken gate once, with a reason (logged, the gate gets fixed)
- `fk overrides` - which gates were overridden and whether they are fixed

**pages**

- `fk site-build` - write the public site (site/) and llms.txt from README.md
- `fk site-check` - fail if the site drifted from README.md or has a tracker, cookie, font or script

**parity**

- `fk parity-helpers` - the helper tools pinned for Windows, Linux and Mac match (old name kept)
- `fk parity-installed` - Gorilla OpenCode here, on the other computer and the newest release match (old name kept)

**peers**

- `fk peer-power` - sleep, hibernate or power off the other computer over the cable (shows the command; --apply --owner-order does it)
- `fk peer-shot` - a screenshot of this or --on HOST screen (the old mac shot keeps working)
- `fk peer-try` - try a Gorilla OpenCode binary on --on HOST in a new window, shots each step
- `fk peer-type` - type into a session window like a person, here or --on HOST (read back; Enter only if it landed)
- `fk peers-link-check` - peers-link --check: what is on now, read-only (old name kept)

**pipeline**

- `fk pipeline-plan` - what a pipeline would do, fully resolved, read-only (old name kept)

**plan**

- `fk board` - Every finished session has its Board row in PLAN.md (old name kept)
- `fk gaps` - what this computer has that a fresh install would not: scan, rows (a plan row per gap), install
- `fk idle` - Idle report: gaps where work was open and nothing acted (old name kept)
- `fk master` - the ONE master plan: one left number (fk master render writes the copy, fk master check finds a second list)
- `fk next` - the one next thing to do
- `fk next-order` - Next job order so no worker sits idle with work left (old name kept)
- `fk pool` - Plan Zero's session pool: keep, recycle or archive (old name kept)
- `fk progress` - is the plan shrinking or growing?
- `fk queue` - what the keeper starts next; fk queue add BRIEF.md puts a job in line (a free slot is filled with no model)
- `fk row` - read one plan row and what already happened to it, or set it (add --state S)
- `fk rows` - the plan rows kept as one file each

**portable**

- `fk portable` - does a new computer get every hook, skill, rules file and guard: check, apply, prove

**powertoys**

- `fk powertoys` - the PowerToys profiles (minimal, agent-dev, accessibility, presenter), then fk powertoys-apply NAME
- `fk powertoys-apply` - switch the PowerToys modules to a profile (old settings saved, undo: fk powertoys-undo)
- `fk powertoys-undo` - put back the PowerToys settings saved before the last profile

**privacy**

- `fk privacy` - anything private git would publish?

**project**

- `fk new` - start a project with its goal, vision and plan files already in place (fk new NAME --goal "one sentence")
- `fk project` - does this project have its goal, vision and plan files; an empty vision is a finding (draft, fix, interview are its verbs)

**queue**

- `fk retry` - give plan rows their tries back: fk retry ROW --why WORDS

**relapse**

- `fk cost.keep` - copy every agent session log into one folder so the evidence survives the own cleanup of the agent (never deletes)
- `fk cost.mixes` - the real tokens of the same week re-priced under other model mixes, with the cost per merged pull request
- `fk cost.models` - one table per model and week: tool calls, failures split into blocked by our own harness and the own failures of the model, output per message
- `fk cost.week` - what every AI agent session on this machine cost this week, one true number from one reader, per agent, model, day and session

**release**

- `fk publish` - Push and release only after privacy checks and owner approval (old name kept)
- `fk release-cycle` - One release, the whole cycle, each stage proven by its artefact (old name kept)
- `fk release-page` - Compose or check a GitHub release page from notes and SHA256SUMS (old name kept)
- `fk version-sync` - Verify every place a project states its version agrees (old name kept)

**rental-inventory-photos**

- `fk inventory` - do my rental inventory: the job in plain words, one step at a time (fk inventory 2 for the next step)
- `fk rental-inventory` - the same as fk inventory, under its full name

**review**

- `fk review` - answer all that waits for you, once

**roadmap**

- `fk roadmap` - one page of where this project or job stands (stages, PRs, commits), written by a program; init makes roadmap.yaml, --write saves ROADMAP.md

**roundup**

- `fk reports-off` - owner: end the permission for sessions to report up
- `fk reports-on` - owner: let sessions report to Zero until midnight

**searchfox**

- `fk searchfox-blast-radius` - Every Firefox file that mentions a name, with how many times, from Searchfox (old name kept)
- `fk searchfox-deps` - The include lines of one Firefox file, from Searchfox (old name kept)
- `fk searchfox-file` - The Searchfox web address of a Firefox source file (old name kept)
- `fk searchfox-includers` - Firefox files that include a header, from Searchfox (old name kept)
- `fk searchfox-map` - Where a Firefox class is defined, plus usages with nearby lines, from Searchfox (old name kept)
- `fk searchfox-svg-keeplist` - Is an SVG referenced anywhere in Firefox, from Searchfox (old name kept)
- `fk searchfox-symbol` - Where a Firefox symbol is defined and used, from Searchfox (old name kept)

**send**

- `fk send` - message another AI session or linked computer: fk send TARGET text, fk send --list (also: contact, tell, get in touch with, trimite lui, scrie-i lui, dile a)
- `fk sessions-list` - every open session of every agent, here and on linked computers: id, agent, model, device, last activity (the list view of fk send)

**session**

- `fk session` - every AI session tool in one place: list, read, cost, audit, send, rotate and the rest; no word shows them as a tree
- `fk session.audit` - which failures came back after a promise to repair them
- `fk session.capture` - capture session records for one lesson: on, off, scan, find, ledger, verify
- `fk session.cost` - what AI sessions cost in dollars: --week, --day, or one session id
- `fk session.export` - write one session to a Markdown file you name with --out; with --json or --csv: the audit tables
- `fk session.find` - find a past session of any coding agent by id, title or project
- `fk session.handoff` - find a saved session and prepare a cross-provider handoff
- `fk session.harvest` - index every script and search the index
- `fk session.hidden` - desktop sessions the owner cannot see or stop (--stop, --sitrep ID)
- `fk session.id` - the id of this session, for any coding agent
- `fk session.keep` - copy every agent's session logs into one folder (never deletes)
- `fk session.kpi` - the KPIs of the 2000-merges goal
- `fk session.list` - every open session of every agent, newest first
- `fk session.metrics` - numbers about how sessions went
- `fk session.models` - which model did the work, and what it cost (scorecard)
- `fk session.read` - print one session as readable text, read-only
- `fk session.refusals` - every refusal reason and how often it happened
- `fk session.review` - find and export saved agent conversations to Markdown
- `fk session.rotate` - is a session too long: OK / WARN / ROTATE, hand-over, successor
- `fk session.roundup` - read every open session from disk: sitreps, hand-overs
- `fk session.selection` - choose which sessions to keep, with the evidence
- `fk session.send` - send a note to a session of any agent or a linked computer
- `fk session.sessions` - finished or idle sessions with RAM and CPU: sweep, protocol, rule, doctor
- `fk session.teach` - turn a session into teaching material
- `fk session.verify` - the second, independent check of the session audit
- `fk session.where` - where each coding agent keeps its sessions on this computer

**sessions**

- `fk agent-sessions` - List, find, read and export coding agent sessions (old name kept)
- `fk session-review` - Find and export saved agent conversations to Markdown (old name kept)
- `fk sessions-nested` - Check and protect nested side sessions from archive (old name kept)

**ship**

- `fk batch` - join the green PRs that wait into one branch, one CI, one merge
- `fk ci` - wait for this branch's GitHub checks
- `fk ci-board` - main and every open PR's checks, in one look
- `fk gh-doctor` - are the GitHub settings as written down? fixes what only adds safety
- `fk identity` - does every commit of this branch carry the owner's noreply email, not a stranger's?
- `fk preflight` - run the quick CI checks here, before you push
- `fk preflight-audit` - does every CI check have a quick check here that wakes on every file it reads?
- `fk prune` - remove merged branches on GitHub
- `fk push` - send this branch to GitHub safely
- `fk release` - publish a GitHub release, checked
- `fk train` - the merge train: send all the finished changes into main together, tested once
- `fk unreleased` - which of my projects have fixes not yet in a release: every repo, its last release and the commits since
- `fk weaken` - did this branch quietly weaken its tests (asserts or tests removed, skips added)?

**signin**

- `fk signin` - the coding agents installed here, by number; open one's free-account sign-in (--lang N for your language)

**sitrep**

- `fk aar` - after-action review: what was planned, what happened, filled in from facts; you write only why, missed, next (fk aar --since 2h --lang ro)
- `fk brief` - coordination brief: situation, decisions waiting for you, tasks by station, filled in from facts
- `fk debrief` - the same as fk aar: what did you do, in a short checked report
- `fk order` - job order for a side session: situation filled in, limits and reporting fixed, you write mission and tasks
- `fk report` - the same as fk sitrep: a short checked status report
- `fk sitrep` - the status report, filled in from facts and checked (fk sitrep --lang ro; fk sitrep check FILE checks one)
- `fk status` - how far we are: where we started, % done, jobs, problems, what waits for you

**size**

- `fk find` - find files, or lines in a file
- `fk recycle` - same as rm: move files to the Recycle Bin / trash
- `fk rm` - trash files; delete a worktree that is on GitHub
- `fk space` - where did the disk space go: a screen with the arrow keys (biggest folders and files, find, recycle with a check first)

**software**

- `fk has` - is this program installed here? one line: where, which version, which probe found it (fk has git)
- `fk programs` - Find installed programs and write local tool cards (old name kept)
- `fk sw` - what programs are installed here: fk sw find NAME, fk sw list, fk sw audit

**sync**

- `fk sync` - is this computer in step with GitHub?
- `fk update` - update Fieldkit on this computer, git checkout or release folder, to the newest checked version; fk undo takes it back

**task**

- `fk agent-adapters` - which coding agents this computer can start and stop
- `fk hard` - start ONE hard job on the stronger model (Opus-class worker): fk hard BRIEF.md; every other job stays cheap
- `fk peer-jobs` - list the jobs running on the other computer
- `fk stop-job` - stop one job by its id (add --on PEER for the other computer)
- `fk truth` - of the jobs that said done, how many reached main? (merged, open, closed, no PR)

**tester-path**

- `fk tester-path` - before a tester gets a command: run it from an empty home folder and refuse it if it leaves a reader wondering (fk tester-path 'next' 'sitrep')

**theme**

- `fk colores` - elige los colores de la pantalla, faciles de leer (arriba/abajo, Enter guarda, Esc mantiene)
- `fk culori` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk tema` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk tema-es` - elige los colores de la pantalla, faciles de leer (arriba/abajo, Enter guarda, Esc mantiene)
- `fk teme` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk theme` - pick readable screen colours (Up/Down, Enter saves, Esc keeps); fk theme list | audit | ID

**thermal**

- `fk heat` - GO or WAIT: is the computer cool enough to start a job?
- `fk sensors` - every hardware sensor on one screen: CPU, fan, zones, battery, disks (Windows)

**tidy**

- `fk tidy-plan` - shows what a cleanup would do, changes nothing (old name kept)
- `fk tidy-prove` - proves whether local changes are already published (old name kept)
- `fk tidy-run` - cleans up projects, every step with a way back (old name kept)
- `fk tidy-status` - old and forgotten work across local and GitHub, read-only (old name kept)
- `fk tidy-verify` - checks local copies match GitHub (old name kept)

**timers**

- `fk timers` - show every place that could stop something on a timer, and why it is safe (slow is not stuck)

**tinymodel**

- `fk tiny.data` - training pairs for a small local model, from your finished jobs, private data held back: fk tiny.data

**tools**

- `fk tools` - every tool Fieldkit knows
- `fk tools.measure` - how many tool cards are left to merge, and the list size in tokens

**tree**

- `fk kernel` - the kernel harness as a tree: where it stands and its cookbook, step by step
- `fk tree` - every harness as a tree: what GitHub, sessions, icons, screens, Firefox, kernel and OpenCode tools can do, with their cookbooks

**undo**

- `fk anuleaza` - undo, under its Romanian name: take back what I just did
- `fk undo` - undo something I just did: the last 10 actions, type a number

**update**

- `fk updates` - what on this machine is behind what was published

**voice**

- `fk mute` - keep one session silent: a word from its title
- `fk quiet` - stop the voice alerts
- `fk speak` - turn the voice alerts on (they speak only when there is something new for you)
- `fk unmute` - let that session speak again
- `fk voice` - voice alerts: on or off, what is muted, why the last ones were silent

**web**

- `fk web` - search the internet or read a page with Gorilla Web (direct, no browser opened)
- `fk web-search` - search the internet with Gorilla Web (DuckDuckGo and others), no browser opened

**who**

- `fk busy` - what is using the processor and the disk right now, and whose it is
- `fk crashed` - why a program crashed: crash records and local dumps
- `fk locks` - which programs hold this file or folder open
- `fk memory` - where the memory went: RAM, the biggest programs, local models loaded
- `fk talkers` - which programs talk on the network, and who listens on which port

**win-kb**

- `fk msdocs` - search Microsoft's own Windows documentation offline: passages and the address to cite
- `fk msdocs-get` - install the Microsoft Windows documentation index (download, or --from-source, or --local PATH)
- `fk msdocs-pack` - make the release pack of the Microsoft documentation index (what the emerge recipe win-kb runs)
- `fk msdocs-sources` - which Microsoft documentation repos are in the pack and which are left out, and why
- `fk msdocs-status` - is the Microsoft documentation index installed, how many articles, from which sources

**win11**

- `fk explorer-dump` - save the proof when Windows Explorer next crashes
- `fk win11-app-debloat-check` - win11-app-debloat --check: what is on now, read-only (old name kept)
- `fk win11-copilot-check` - win11-copilot --check: what is on now, read-only (old name kept)
- `fk win11-explorer-separate-check` - win11-explorer-separate --check: what is on now, read-only (old name kept)
- `fk win11-onedrive-check` - win11-onedrive --check: what is on now, read-only (old name kept)
- `fk win11-recommendations-check` - win11-recommendations --check: what is on now, read-only (old name kept)
- `fk win11-services-check` - win11-services --check: what is on now, read-only (old name kept)
- `fk win11-text-input-guard-check` - win11-text-input-guard --check: what is on now, read-only (old name kept)
- `fk win11-update-deferral-check` - win11-update-deferral --check: what is on now, read-only (old name kept)
- `fk win11-update-distribution-check` - win11-update-distribution --check: what is on now, read-only (old name kept)
- `fk win11-visual-effects-check` - win11-visual-effects --check: what is on now, read-only (old name kept)
- `fk win11-xbox-services-check` - win11-xbox-services --check: what is on now, read-only (old name kept)

**winadmin**

- `fk wa` - the Windows admin menu: type a number, it runs that one command (fk wa list for the list)

**wintweak**

- `fk update-no-restart` - Stop Windows Update restarting this computer by itself; updates still install (needs administrator; --undo puts it back)
- `fk update-no-restart-check` - Is the no-automatic-restart policy in place? Read-only
- `fk win11` - The Windows 11 tweaks framework: modules, fit, OEM check, run a module (old name kept)
- `fk win11-app-debloat` - Remove preinstalled Windows apps by tier (old name kept)
- `fk win11-copilot` - Turn Copilot off on Windows 11 (old name kept)
- `fk win11-explorer-dump` - Save the proof when Windows Explorer next crashes (old name kept)
- `fk win11-explorer-separate` - Open folder windows in their own process (old name kept)
- `fk win11-fit` - Check which Windows 11 tweaks fit this PC (old name kept)
- `fk win11-modules` - The Windows 11 tweaks modules completeness check (old name kept)
- `fk win11-oem` - Check OEM apps and drivers before tweaking Windows 11 (old name kept)
- `fk win11-onedrive` - Block OneDrive on this machine (old name kept)
- `fk win11-recommendations` - Turn off Start menu recommendations and tips (old name kept)
- `fk win11-services` - Disable background services by profile (old name kept)
- `fk win11-text-input-guard` - Install guard that ends a stuck TextInputHost (old name kept)
- `fk win11-update-deferral` - Hold Windows feature updates for 3, 6 or 12 months (old name kept)
- `fk win11-update-distribution` - Stop Windows Update Delivery Optimization peering (old name kept)
- `fk win11-visual-effects` - Turn off Windows visual animations (old name kept)
- `fk win11-xbox-services` - Disable Xbox background services (old name kept)

**zero**

- `fk zero.off` - turn the coordinator (Zero) off: no check-in and no Zero hints; guards and fk inbox still work
- `fk zero.on` - turn on one coordinator session (Zero) that watches your other sessions

---

# For developers: how it works, and how to check it

Written for someone who will audit, fork or change the code. It covers the same release as the plain-language part above; neither is a summary of the other.

<!-- developer track: in full, on this page -->

### Summary

v0.12.0 installed from the source zip has no command tree on a host without `git`: `core/generated.py` started `git` to find its cache folder and did not catch `FileNotFoundError`, so `cmdtree.json` was never written. This release fixes that, adds installers for Windows, Debian/Ubuntu and macOS (Intel), and stops an update from installing the same commit more than once.

### Known alternatives considered

Shipping the generated files inside the zip was not chosen: they depend on the Python version, and a build takes seconds. A signed installer was not chosen: no certificate. A frozen single executable was not chosen: `fk update` and the hooks need the source tree.

### Architecture impact

The installers wrap `install.ps1 -Setup` and `install.sh --setup`; there is one install path. On Debian and macOS the package holds a kit (`packaging/make-kit.sh`), and the first `fk` sets up `~/.local/share/Fieldkit` from it. `release.yml` makes the archive first, builds and installs the three packages through `installers.yml`, and only then the candidate.

### Toolchain

```
Python 3.11 or newer. Windows: Inno Setup 6. Debian: `dpkg-deb`. macOS: `pkgbuild` and `productbuild`, minimum 10.13, Intel.
```

### Resource deltas

| What | Before | After |
|------|--------|-------|
| First start without git | no command tree | command tree built in 3.8 s on the development laptop |
| Windows setup file | none | about 71 MB, brings Python; 185 MB on the disk, installed in 53 s |
| Debian package | none | about 34 MB; 130 MB on the disk, first start 13 s |
| macOS package | none | about 69 MB, brings Python; 300 MB on the disk, first start 49 s |

The times are from the clean GitHub computers that proved this release; an old laptop with a slow disk needs longer.

### Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/core/generated.py`` | modified | A missing `git` raised `FileNotFoundError`; no `cmdtree.json`. | A missing `git` reads as no cache; the files are built in place. |
| ``fieldkit/core/publictext.py`` | modified | `gh api -F name=@FILE`: the home folder in the path became `~`. | The path stays; the text of the file is cleaned. |
| ``fieldkit/core/relupdate.py`` | modified | A wheel install in `site-packages` was taken for a release folder: an update moved every other package to `.update-backup`. | A package folder is never updated in place; release and wheel installs also get rules, hooks and skills. |
| ``fieldkit/__init__.py`` | modified | No check. | Refuses to load when a release was unpacked over a package folder, so the 0.12.0 updater puts every file back. |
| ``install.ps1`, `install.sh`` | modified | Questions at every step; one line on the error stream ended the install (PowerShell 5.1). | `-Setup` and `--setup` for the installers; the last check cannot end the install. |
| ``packaging/`` | added | No packages. | Inno Setup file, `.deb` and `.pkg` builders, one kit script. |
| ``.github/workflows/installers.yml`` | added | Installs were tested on runners that have git. | Builds, installs, starts, searches and removes each package; Debian and Ubuntu in plain containers. |
| ``.github/workflows/release.yml`` | modified | The candidate held the zip. | The zip is made first; the packages are built from it and proven before the candidate. |
| ``fieldkit release candidate`` | added | The folder of a release was made by hand. | Made from the installers that one GitHub run built and proved. |

### Subsystem changes

**UPDATE:** An update looks inside the lock and leaves a level copy that starts alone; the command stays in place while the copy is replaced.

### Test coverage

- **Added:** Install proofs on `windows-latest`, `debian:stable`, `ubuntu:latest`, `macos-15-intel`; mutation plans for the installers, the generated files and the text cleaner.
- **Removed:** None.
- **Notes:** The macOS runner has git, so a start without it is proven there only through the shared code. Not tried on 2010 hardware.

### Security posture

No new network service and no telemetry. The packages are not signed; `SHA256SUMS-v0.12.1.txt` lists every file. The Debian maintainer scripts and the macOS package never write to agent settings.

### Deployment

**Prerequisites:**
- None for the packages
- Python 3.11 or newer and Git for the source tree

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.12.1` is listed by `git tag -l v0.12.1`
# install
git checkout v0.12.1
# Expected: `HEAD is now at` the `v0.12.1` commit
# verify
python -m fieldkit --version
# Expected: `0.12.1`
# verify_active
python -m fieldkit portable
# Expected: Every component listed as present; exit status `0`
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.12.0`

### Known issues

**[medium]** A 0.12.0 wheel install retries the update at most every 10 minutes and rolls back each time
- Cause: The 0.12.0 updater takes `site-packages` for a release folder and does not remember a refused try
- Remedy: Install 0.12.1 again the same way (`--wheel`)

**[low]** SmartScreen or Gatekeeper warns
- Cause: The packages are not signed
- Remedy: Compare the checksum with `SHA256SUMS-v0.12.1.txt`, then run it

**[low]** No package for Apple silicon, Fedora or Arch (deferred to next version)
- Cause: Not built and not tested
- Remedy: `install.sh`

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Resource table | 📄 stated in input | installers.yml artifacts of run 51671451414; build time measured on 2026-12-24 |
| Every package comes from the tag | 📄 stated in input | release.yml calls installers.yml with the archive of the tag |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*
