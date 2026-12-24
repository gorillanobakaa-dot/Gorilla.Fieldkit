//! Per-command help (proposal section 11.2): aliases, options, privilege and network effects, exit codes, a
//! Windows, a POSIX and a JSON example, and the next step. Also `install`: puts this program on PATH as
//! `gorilla-audit` and the short `ga` (only when no other `ga` exists), never touching PATH itself.

use std::path::PathBuf;

pub fn for_cmd(cmd: &str) -> Option<&'static str> {
    Some(match cmd {
        "agent-sessions" | "as" | "sessions-w2" => crate::sessions_w2::HELP,
        "handoff" => crate::handoff_w5b::HELP,
        "roundup" => crate::roundup_w5::HELP,
        "harvest" => crate::harvest_w5::HELP,
        "capture" => crate::capture_w5::HELP,
        "audit" => "ga a PATH [--repo R ...] [--repos-under D] [--since 7d|DATE] [--offline] [--out DIR] [--fresh] [--dry-run]
  aliases: audit, a, audit-folder, audit-project     privilege: none   network: GitHub, read only (--offline: none)
  The whole audit in 14 stages, with no AI model. It reads the folder, every repository in it or named in its
  plans, and GitHub. It compares what the plans say with the code, and says what to do first.
  It changes nothing: the run is kept in the state folder of this program, or in --out, which must be outside.
  It runs no tests: it reads the results of the checks of the current commit.
    --fresh     do every stage again      --dry-run   only say what would be read and where the run would be
  exit: 0 all was checked and nothing was found | 1 error | 2 bad usage | 3 findings, or something was not checked
EXAMPLES
  Windows:  ga a \"C:\\Users\\me\\Desktop\\Improvements\" --repos-under \"C:\\Users\\me\\src\"
  POSIX:    ga a ~/plans --repo ~/src/app --since 14d
  JSON:     ga a . --offline --format json
NEXT: ga report
",
        "status" | "resume" | "report" | "evidence" => "ga status|resume|report|evidence [RUN] [--finding F-..] [--limit N]
  aliases: st; continue; rep; ev     privilege: none   network: only resume (GitHub, read only)
  RUN is the name of a run (A-..), its first characters, or its folder. Without it: the last one.
    status      every run, or the stages of one      resume   go on with a run that was stopped
    report      the report in plain words; says no if a file of it was changed
    evidence    the findings, one JSON line each (20, or --limit N)
  exit: 0 fine | 1 no such run, or it is not finished or was changed | 2 bad usage | 3 findings or not all was checked
EXAMPLES
  Windows:  ga report
  POSIX:    ga evidence A-12ab --limit 100
  JSON:     ga status --format json
NEXT: repair the first finding, then ga a PATH again
",
        "convert" => "ga md PATH|URL ... [--out FILE.md]
  aliases: convert, md, to-md          privilege: none   network: none (YouTube: yt-dlp, only if installed)
  Any file to Markdown: txt, code, PDF, docx, xlsx, pptx, odt, epub, zip, html, csv, json, ipynb, xml, sqlite,
  images, audio tags. Speech needs whisper, YouTube needs yt-dlp: `ga deps plan` installs them after a yes.
  exit: 0 fine | 1 a file could not be read | 2 bad usage
EXAMPLES
  Windows:  ga md \"C:\\Users\\me\\Desktop\\report.pdf\" --out \"C:\\Users\\me\\Desktop\\report.md\"
  POSIX:    ga md ~/Downloads/notes.docx ~/Downloads/sheet.xlsx --out ~/notes.md
  YouTube:  ga md https://youtu.be/VIDEO_ID
  JSON:     ga md report.pdf --format json
NEXT: open the .md file, or ga deps check FOLDER to see what speech/video files still need
",
        "sessions" => "ga s find|export|scan ID [--full] [--raw] [--out FILE.md]
  aliases: sessions, session, s;  find = f, search;  export = e, x, md     privilege: none   network: none
  One AI session as Markdown from the real local stores: Claude Code, Codex, Kiro, Gorilla OpenCode,
  Antigravity, agy. ID can be the full id or its first characters. --full keeps tool output in full.
  export redacts secrets, e-mail addresses and home-folder user names; --raw keeps them.
  scan reads the raw session and prints counts by kind only, never the text that matched.
  Redaction knows fixed shapes only: run fieldkit privacy scan FILE before publishing.
  exit: 0 fine | 1 no store holds that id | 2 bad usage | 3 scan found something
EXAMPLES
  Windows:  ga s f a0ec1e0d
            ga s x a0ec1e0d --out \"C:\\Users\\me\\Desktop\\session.md\"
            ga s scan a0ec1e0d
  POSIX:    ga s export a0ec1e0d --full --out ~/session.md
  JSON:     ga s find a0ec1e0d --format json
NEXT: ga md the exported file is already Markdown; share or read it
",
        "deps" => "ga deps [scan|check PATH|plan [PATH] [--machine]|install PLAN_ID|list]
  aliases: deps, d, dependencies, dep
    scan    (discover)  which tools are installed: git, gh, yt-dlp, ffmpeg, whisper (default verb)
    check   (verify)    what PATH needs (audio/video -> ffmpeg + whisper, .git -> git, YouTube URL -> yt-dlp)
    plan    (missing)   an install plan with an ID, sizes and the exact commands; nothing runs
    install (setup)     runs a saved plan after ONE typed `yes` at a real terminal, probes again, writes a receipt
    list    (status)    saved plans and receipts
  privilege: scan/check/plan/list none. install: Windows winget per user (no admin); with --machine one UAC
             prompt for the whole plan. Linux: sudo apt-get|dnf|pacman (your password, in the terminal). macOS: brew.
  network: install downloads from the package manager's own source only; nothing is piped into a shell.
  Not interactive (an agent, a pipe): the plan is printed, nothing installed, exit 3. No versions are pinned.
  exit: 0 nothing missing / installed | 1 error or declined | 2 bad usage | 3 something missing
EXAMPLES
  Windows:  ga deps
            ga deps plan \"C:\\Users\\me\\Videos\"
            ga deps install 1a2b3c4d5e6f
            ga deps plan --machine          (install for all users: one UAC prompt)
  POSIX:    ga deps check ~/Recordings
            ga deps plan ~/Recordings && ga deps install 1a2b3c4d5e6f
  JSON:     ga deps scan --format json
NEXT: ga deps plan, then ga deps install PLAN_ID
",
        "install" => "gorilla-audit install [--dry-run]
  Copies this program to the Fieldkit bin folder (Windows %LOCALAPPDATA%\\Fieldkit\\bin, POSIX ~/.local/bin)
  as gorilla-audit, plus the short name ga when no other `ga` is on PATH. It never edits PATH: if the folder
  is not on PATH it prints the one command that adds it. privilege: none   network: none
  exit: 0 installed | 1 copy failed | 3 installed but the folder is not on PATH
EXAMPLES
  Windows:  .\\target\\release\\gorilla-audit.exe install
  POSIX:    ./target/release/gorilla-audit install --dry-run
  JSON:     (no JSON form; text only)
NEXT: open a new terminal and type ga --help
",
        "read" => "ga r PATH      aliases: read, r, read-this     privilege: none   network: none
  Inventory of a folder: files, sizes, kinds, repositories, newest documents.   exit: 0 | 1 | 2
EXAMPLES
  Windows:  ga r \"C:\\Users\\me\\Desktop\\Improvements\"
  POSIX:    ga r ~/Projects
  JSON:     ga r . --format json
NEXT: ga explain PATH for read + git in one overview
",
        "explain" => "ga explain PATH      aliases: explain, summary, what-is-going-on     privilege: none   network: none
  read + git in one overview.   exit: 0 | 1 | 2 | 3 (dirty or unpushed repositories)
EXAMPLES
  Windows:  ga summary \"C:\\Users\\me\\Documents\\Scripts\"
  POSIX:    ga summary ~/src
  JSON:     ga summary . --format json
NEXT: ga g PATH for the Git detail
",
        "git" => "ga g PATH [--since 14d]      aliases: git, g, git-audit     privilege: none   network: none
  Local Git evidence of every repository under PATH.   exit: 0 | 1 | 2 | 3 (dirty, unpushed, diverged)
EXAMPLES
  Windows:  ga g \"C:\\Users\\me\\Documents\\Scripts\" --since 14d
  POSIX:    ga g ~/src
  JSON:     ga g . --format json
NEXT: ga remote --repos-under PATH to compare with GitHub
",
        "remote" => "ga remote --repo R ... [--repos-under D] [--offline]   aliases: remote, reconcile, github, prs, quality
  privilege: none   network: git ls-remote and gh (read only; --offline: none)   exit: 0 | 1 | 2 | 3
EXAMPLES
  Windows:  ga prs --repos-under \"C:\\Users\\me\\Documents\\Scripts\"
  POSIX:    ga prs --repo ~/src/app
  JSON:     ga prs --repo . --format json
NEXT: merge or push what is LOCAL-AHEAD
",
        "session-cost" => "ga session-cost [SESSION ...] [--list [N]] [--live [--interval S] [--polls N]] [--warn-usd X] [--calls] [--assume NAME=PUBLIC] [--since T] [--until T] [--json] [--doctor] [--facts] [--prices FILE] [--source all|claude-code|antigravity|codex|gorilla-opencode|generic|ibm-bob]
  aliases: session-cost, meter      privilege: none      network: none
  What an AI coding session costs in dollars, the same numbers and JSON keys as the old `fk session-cost`.
  Reads Claude Code transcripts (CLAUDE_CONFIG_DIR or ~/.claude), Antigravity, Codex (also .jsonl.zst), Gorilla
  OpenCode, the generic usage files and IBM Bob (nothing measured yet). Writes nothing.
    SESSION               a transcript .jsonl or a session id (its first characters); none: the newest session
    --list [N]            the N newest sessions (default 5)
    --live                keep running; print the running total after every call (--interval S, default 5)
    --polls N             with --live: stop after N looks (tests)
    --warn-usd X          a loud warning when a session passes X dollars; exit 3
    --calls               one line per call (with --json: call_list)
    --assume NAME=PUBLIC  price an internal model name as a public one (stated in the report)
    --since T --until T   only calls in [T, U); a date is local midnight; --until is exclusive
    --json                one JSON object per session, nothing else on stdout
    --doctor              what this computer has for the meter
    --facts               after the read, what rotation and hand-over ask of each session: folder, branch, task, pull requests
  exit: 0 fine | 1 error | 2 bad usage or not found | 3 a session passed --warn-usd
EXAMPLES
  Windows:  ga session-cost --list 3 --prices \"C:\\fieldkit\\tokens\\prices.json\"
  POSIX:    ga session-cost --since 2026-12-20 --until 2026-12-21 --json
  JSON:     ga session-cost 1a2b3c --calls --json
NEXT: ga session-cost --live --warn-usd 5
",
        "cost-daily" => "ga cost-daily [--date DAY] [--peer FILE ...] [--json] [--machine TAG] [--plan FILE] [--peer-name NAME] [--prices FILE]
  aliases: cost-daily      privilege: none      network: none
  One line for the owner: a day's AI dollars on this machine, the most expensive session and what it did (its Board row,
  else its first prompt), and both machines' total when the other machine's file is here: `fk cost daily`, same keys and text.
    --date DAY     the day, YYYY-MM-DD (default yesterday, local)
    --peer FILE    the other machine's `cost daily --json` (repeat it; else the link's received/ folder is read)
    --plan FILE    the Board file (PLAN.md; else FIELDKIT_COORDINATION_DIR)
    --json         one JSON object, nothing else on stdout
    --machine TAG  this machine's tag (the caller passes `fieldkit machine`'s)
  exit: 0 fine | 1 error | 2 bad usage or a --peer file not found
EXAMPLES
  Windows:  ga cost-daily --date 2026-12-20 --machine L15
  POSIX:    ga cost-daily --date 2026-12-20 --peer ~/cost-daily-vaio-2026-12-20.json
  JSON:     ga cost-daily --json
NEXT: ga cost-report --since DAY
",
        "cost-report" => "ga cost-report --since T [--until T] [--peer FILE ...] [--bill USD] [--mine] [--json] [--machine TAG] [--peer-name NAME] [--prices FILE]
  aliases: cost-report      privilege: none      network: none
  Both machines' AI dollars over a window, one row per local day: the same numbers and keys as `fk cost report`.
    --peer FILE    the other machine's `cost report --json` or `cost daily --json` file (repeat it)
    --bill USD     the owner's real bill for the same window: the gap and the share the report sees
    --mine         only this machine's numbers (the file to put over the cable)
    --json         one JSON object, nothing else on stdout
    --machine TAG  this machine's tag (the caller passes `fieldkit machine`'s)
  exit: 0 fine | 1 error | 2 bad usage or a --peer file not found
EXAMPLES
  Windows:  ga cost-report --since 2026-12-01 --bill 300
  POSIX:    ga cost-report --since 2026-12-01 --until 2026-12-08 --peer ~/cost-report-vaio.json
  JSON:     ga cost-report --since 2026-12-20 --mine --json
NEXT: ga cost-report --since DAY --bill USD
",
        "rotate" => "ga rotate verdict --context N --usd X [--usd-at-most X] [--source S] [--model M] [--entrypoint E] [--path P] [--compactions N] [--unpriced N] [--zero] [--no-compact] [--surfaces FILE] [--json]
  rotate compact-act|compact-line|warn-line (row JSON on stdin) | owner-turn PROMPT | rule-present FILE | lifecycle-rule FILE
  rotate meter-file STATE_DIR PATH | fresh-meter | load-meter FILE
  rotate title-of FILE | worktree-branch FOLDER | worktree-head FOLDER
  rotate stem PATH | ago-h TS NOW | under CWD FOLDER | cell TEXT | user-text (JSON on stdin) | is-archived ID GONE...
  rotate caller | start-text|next-step|done-line [--owner] [--transcript F] (row JSON on stdin) | agent-rule SOURCE KEY | can-compact (row on stdin) | note-drop CTX (meter on stdin) | coordination-dir ROOT
  rotate zero-session|permanent-zero STEM [--host H] [--root R] | said-dir|pr-cache-file ROOT | read-mark FILE | successor STEM [--root R] | handover-call TOOL (input JSON on stdin)
  rotate taken-over-ids ROTATE_DIR | archived-ids ROTATE_DIR (one id per line)
  rotate config [--local FILE] | cfg-for-source SOURCE [--local FILE] (JSON)
  rotate facts FILE (meter JSON on stdin) -> the meter after the new transcript lines
  rotate judged [--local FILE] [--root R] [--host H] (session facts JSON on stdin) -> level, why, window, compactable
  rotate cumulative-done|earlier-learned|latest-work JOB --dir D [--max-items N] [--max-chars N] (the handover journal)
  rotate agy-session HOME LAUNCH_ID SINCE | rotate first-record ROOT NEW [--wait S] (the new session of a window start)
  rotate stop-refusal [--root R] [--host H] (PreToolUse call JSON on stdin) -> refusal text + exit 3, or none; exit 4 = old Python
  rotate table [--local FILE] (judged rows JSON array on stdin) | rotate activity-mtime PATH [--source S]
  rotate rule-text [--root R] | rotate inherit-work SESSION --dir D (the ROTATE rule block; the job a successor inherits)
  rotate window|lines [--model M] [--source S] | rotate surface --source S [--entrypoint E] | rotate stop-allow COMMAND
  privilege: none   network: none
  The rotate rule of fk rotate with no AI model: WARN at 60 %, ROTATE at 75 % of the model's real window; a compacting
  agent is WARN only until the shared line. stop-allow says whether a command may still run past ROTATE (exit 0 yes, 3 no).
  exit: 0 OK | 1 WARN or COMPACT | 2 ROTATE | 3 (stop-allow) not allowed
EXAMPLES
  Windows:  ga rotate verdict --context 130000 --usd 10 --source claude-code --json
  POSIX:    ga rotate stop-allow git status
  JSON:     ga rotate verdict --context 90000 --usd 1 --json
NEXT: fk rotate check
",
        "teach" => "ga teach propose LOG.md --out DIR [--name N] [--home H]
ga teach [SESSION|newest|FILE] --out LOG.md [--since T] [--tools Bash,PowerShell] [--max-chars N] [--title T]
  privilege: none      network: none      exit: 0 | 1 | 2
  a pipeline draft, signature stubs and card candidates from a teaching log (old: fieldkit teach propose)
EXAMPLES
  ga teach propose teaching.md --out drafts
NEXT: edit the drafts, then fieldkit pipeline plan NAME
",
        "relapse" => "ga relapse scan PATH ... --out DIR [--parts N] [--prices FILE] [--rules FILE]
  aliases: relapse, again      privilege: none      network: none
  Which failures came back after somebody promised to repair them. Reads session logs line by line, so a 1 GB file
  needs little memory: md, txt, jsonl, SQLite (with its -wal file) and zip. It calls no AI model.
    scan PATH ... --out DIR   writes relapse.md (for a person), relapse.json, failures.tsv (each time, with what
                              failed), worklist.tsv (each failure seen twice), promises.tsv, owner.tsv;
                              `fk relapse export` turns them into CSV files for a spreadsheet;
                              the ledger: calls.tsv (every call, its attempt and earlier failures), results.tsv
                              (every outcome), messages.tsv (tokens and price), call_messages.tsv; relapse.json
                              `ledger` proves every entry is counted (`fk relapse verify` counts it all again)
    --prices FILE             the price table (fieldkit/tokens/prices.json); without it every dollar is $0
    --parts N                 also cuts the text worth reading into N parts for N readers; `check DIR` then refuses
                              every finding whose quote is not in its text
    show DIR | open DIR | json DIR   the screen of what came back | the whole count as text | the result as data
    todo DIR [--mistakes FILE]       the work list (WORKLIST.md): one row per failure, its barrier, its next step; --format json for a model
    export DIR [--dest OUT]          CSV tables for Excel or a database: failures, occurrences, promises, by_day, calls, messages, worklist.json, README.md
    verify DIR [FILE ...] --prices FILE   counts every call, error and dollar again with a second reader; writes VERIFY.md and MANIFEST.json (SHA-256 of every file); exit 3 if they differ or only part was counted twice
    week DIR --baseline FILE         this week's outcomes against the audited week, per 1,000 calls
    debts DIR --ledger FILE   failures seen twice become debts; prints the one to repair next
    pay ID ... --commit SHA --test PATH   closes a debt only if the commit is on main and changes that test
    rules                     the failure rules as text; change a copy and pass it with --rules
    cost --prices FILE --out DIR [--week | --from DATE --to DATE | --date DAY | --since DAY [--until DAY]] [--mixes] [--home DIR] [--adapters DIR]
                              what every agent's sessions on this machine cost: per agent, model, day, session and
                              role (orchestrator, worker, helper); each message once; no price shows NO PRICE;
                              --mixes re-prices the same tokens under mixes.yaml; writes cost.md, cost.json, cost.csv
    --format json             with cost or models: the same numbers as the file, one JSON object on stdout
    models (same flags)       one table per model and week: tool calls, failures blocked by our own harness (blocks.yaml)
                              apart from the model's own, output per message; writes models.md, models.json, models.csv
    archive --dest DIR        copies every agent's session logs into DIR (never deletes) so they outlive the agent's cleanup
  exit: 0 fine | 1 error | 2 bad usage | 3 something came back, a debt is open, or a file was not read whole
EXAMPLES
  Windows:  ga relapse scan \"C:\\Users\\me\\Desktop\\session.md\" --out \"C:\\Users\\me\\Desktop\\relapse\"
  POSIX:    ga relapse scan ~/session.jsonl --out ~/relapse
  JSON:     ga relapse scan ~/session.jsonl --out ~/relapse --format json
NEXT: ga relapse debts DIR --ledger FILE
",
        "triage" => "ga cleanup DIR --repo R ... [--plan FILE]   aliases: triage, admin, cleanup   privilege: none   network: none
  KEEP / REVIEW / RECYCLE per file from Git evidence; never deletes.   exit: 0 | 1 | 2 | 3
EXAMPLES
  Windows:  ga cleanup \"C:\\Users\\me\\Desktop\\old\" --repo \"C:\\Users\\me\\src\\app\" --plan recycle.txt
  POSIX:    ga cleanup ~/Desktop/old --repo ~/src/app
  JSON:     ga cleanup DIR --repo R --format json
NEXT: fieldkit size recycle the paths in the plan
",
        "verdict" => "ga decide DIR --repo R ... [--out FILE.md] [--plan FILE]   aliases: verdict, decide
  privilege: none   network: --fetch only   exit: 0 | 1 | 2 | 3
EXAMPLES
  Windows:  ga decide \"C:\\Users\\me\\Desktop\\Improvements\" --repos-under \"C:\\Users\\me\\Documents\\Scripts\" --out v.md
  POSIX:    ga decide ~/plans --repo ~/src/app --offline
  JSON:     ga decide DIR --repo R --format json
NEXT: read --out; recycle DONE with fieldkit size recycle
",
        "matrix" => "ga reqs SOURCE ... --repo R ... [--out FILE.md]   aliases: matrix, requirements, reqs
  privilege: none   network: none   exit: 0 | 1 | 2 | 3
EXAMPLES
  Windows:  ga reqs \"C:\\Users\\me\\Desktop\\spec.md\" --repo . --out matrix.md
  POSIX:    ga reqs ~/spec.md --repo ~/src/app
  JSON:     ga reqs spec.md --repo . --format json
NEXT: work the Not started rows
",
        _ => return None,
    })
}

fn bin_dir() -> Option<PathBuf> {
    if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA").map(|p| PathBuf::from(p).join("Fieldkit").join("bin"))
    } else {
        std::env::var_os("HOME").map(|p| PathBuf::from(p).join(".local").join("bin"))
    }
}

pub fn install_self(dry: bool) -> Result<u8, (u8, String)> {
    let me = std::env::current_exe().map_err(|e| (1, e.to_string()))?;
    let dir = bin_dir().ok_or((1, "no LOCALAPPDATA / HOME".to_string()))?;
    let ext = if cfg!(windows) { ".exe" } else { "" };
    let main = dir.join(format!("gorilla-audit{ext}"));
    let short = dir.join(format!("ga{ext}"));
    let other_ga = crate::reader::which("ga").filter(|p| p.canonicalize().ok() != short.canonicalize().ok());
    let on_path = std::env::var_os("PATH").map(|p| std::env::split_paths(&p).any(|x| x == dir)).unwrap_or(false);
    println!("copy  {} -> {}", me.display(), main.display());
    match &other_ga {
        Some(p) => println!("skip  ga: another `ga` already exists at {}; use gorilla-audit", p.display()),
        None => println!("copy  {} -> {}", me.display(), short.display()),
    }
    if dry { println!("DRY RUN: nothing copied"); return Ok(0); }
    std::fs::create_dir_all(&dir).map_err(|e| (1, e.to_string()))?;
    if me != main { std::fs::copy(&me, &main).map_err(|e| (1, format!("{}: {e}", main.display())))?; }
    if other_ga.is_none() && me != short { std::fs::copy(&me, &short).map_err(|e| (1, format!("{}: {e}", short.display())))?; }
    if on_path {
        println!("INSTALLED. NEXT: open a new terminal, then: {} --help", if other_ga.is_none() { "ga" } else { "gorilla-audit" });
        Ok(0)
    } else {
        println!("INSTALLED, but {} is not on PATH. Add it yourself (nothing was changed):", dir.display());
        if cfg!(windows) {
            println!("  [Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path','User') + ';{}', 'User')", dir.display());
        } else {
            println!("  echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.profile");
        }
        Ok(3)
    }
}
