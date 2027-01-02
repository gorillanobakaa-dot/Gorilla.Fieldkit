# Portable Fieldkit: what a new computer gets (G11.32, owner order 2026-12-14)

Plain words: Fieldkit used to be a car whose mirrors and seat belts stayed in the owner's garage. `fk portable` is the
delivery checklist: it looks at each part, fits what is missing, and tests the brakes once.

Check it: `fk portable` (the items), `fk portable prove` (the guards fire), `fk portable apply` (fit what is missing).
The list is data: `fieldkit/portable/manifest.yaml`. CI proves it in an empty home on Ubuntu, Windows and macOS
(`.github/e2e/portable.py stranger` and `update`).

What belongs to the whole computer (watchers, timers, menus, ready programs) is set up by `fk portable apply --machine`.
Every installer asks for it with one question and `fk portable remove` takes it out again. Four doors keep the list whole
(owner, 2 January 2027: "every time we're publishing a new version the user will get everything"):

1. `tests/test_everything_is_listed.py`: code that starts something by itself or adds a menu entry stands on the list, or
   under `left_out` with a plain reason. Otherwise the tests are red.
2. `fieldkit/desk/readybin.py check`: the release opens its finished package and stops when a program or a tool collection
   is missing.
3. `.github/installers/verify-*`: GitHub installs that same package as a new user on Windows, Linux and a Mac, says yes to
   everything, asks for each item of the list, and takes it all out again.
4. `fieldkit ship release-ready` asks `fieldkit/gaps/system.py`: what does the computer that publishes have that no new
   computer would get? One answer stops the release.

| Item | In the repo as | Installed by | Updated by | Status |
|---|---|---|---|---|
| Claude Code hooks (router, room, rotate, Zero anchor, owner command, trim) | `fieldkit/autopilot/room.py` (commands use the Python that ran the installer: no user name in any path) | `rules install`, every profile (was: owner profile only) | `sync --apply` rules row, portable row | closed |
| Antigravity / Gemini hooks | `fieldkit/antigravity/hooks.py` | `rules install`, every profile | same | closed |
| Global rules files (CLAUDE.md, AGENTS.md, GEMINI.md, Kiro, Gorilla OpenCode) | `rules/rules.yaml` | `rules install`; both installers | `sync --apply` rules row | closed |
| Skills | `skills/`, adopted third party | `install_skills.py`; both installers now run it | `sync --apply` skills row | closed |
| Subagent definitions and `CLAUDE_CODE_SUBAGENT_MODEL` | `fieldkit/tokens/agent_models.py` | `agent-models doctor --install`; both installers now run it | `sync --apply` portable row | closed |
| Keeper timer | `fieldkit/lifecycle/keeper.py` | the one question of every installer; the first `task start` also installs it | idempotent | closed (machine item, `--machine`) |
| `fieldkit.local.json` | `fieldkit.local.example.json` | a person copies it (INSTALL.md step 3) | never overwritten | by design |
| Guards that fire (push by hand, permanent delete, prompt hook) | router rows, `fieldkit/autopilot/toolrouter.py` | come with the hooks | come with the hooks | proved by `fk portable prove` and CI |
| Gorilla OpenCode before_tool hook | `fieldkit/zero/hooks.py` | `fk portable apply` (installers run it) | same | closed (G11.32d). OpenCode plugins beyond the hook: cannot close, they ship inside the OpenCode build (`gorilla-opencode` recipe), not as files Fieldkit writes |
| Codex native hooks (Zero inbox, tool router) | `fieldkit/zero/hooks.py` | `fk portable apply` (installers run it) | same | closed (G11.32d). Kiro: cannot close, no hook file format we can write; it gets the rules file only |
| `settings.json` outside hooks (`permissions`, `env`, `outputStyle`) | owner's own choices | not written, on purpose | not touched | by design |
| Memory conventions (`~/.claude/projects/*/memory`) | text in the rules | per project, by the agent | n/a | by design |
| Hog watch timer | `fieldkit/hog/install.py` | `fk portable apply --machine` (G11.45) | idempotent | closed (machine item) |
| Ready programs and tool collections | `fieldkit/desk/ready_programs.json` | in the release's zip | the release's zip | closed (machine item) |
| Gorilla Size and Gorilla Trash, the Recycle Bin, Take Ownership and Fix blurry icons menus | `fieldkit/desk/`, `fieldkit/icons/iconkit.py` | `fk portable apply --machine` | idempotent | closed (machine items; menus on Windows) |
| Net check, scorecard, heat guard, temperature journal, online watchdog | the `JOB` of each tool | `fk portable apply --machine` | the keeper moves a timer to the updated copy; a program that runs old code ends and is started again | closed (machine items) |
| The voice, the Windows 11 typing guard, folder windows in their own process | `fieldkit/voice/hook.yaml`, `toolbox/windows-11-tweaks`, `fieldkit/win11/explorer-separate` | `fk portable apply --machine` | idempotent | closed (machine items) |
| Anything else this computer has | found by `fk gaps` (hooks, skills, tasks, programs that start at sign-in, right-click entries, programs, git hooks, rules files, local keys) | each gap is a plan row; `fieldkit/gaps/gaps.yaml` names what is on purpose | daily keeper rule `gaps` | closed (G11.45) |
| Rust `gorilla-hook` fast path | `rust/gorilla-hook` | `fk portable apply --machine` (`fieldkit hookd ready`) | the release's zip; the release proves it against the Python hooks first | closed (machine item) |

A merge never overwrites the user's own entries: hooks are added beside theirs and the old file is kept in
`state/rules-backup/claude-settings` first.

A new hook command in the code that a fresh install does not write fails `tests/test_portable.py` (it scans every `"{py}" -m fieldkit.X --hook` line). e2e-portable also asserts `fk` in a new shell, the rules files, the hooks and the keeper timer plan (G11.32d).
