# Portable Fieldkit: what a new computer gets (G11.32, owner order 2026-12-14)

Plain words: Fieldkit used to be a car whose mirrors and seat belts stayed in the owner's garage. `fk portable` is the
delivery checklist: it looks at each part, fits what is missing, and tests the brakes once.

Check it: `fk portable` (the items), `fk portable prove` (the guards fire), `fk portable apply` (fit what is missing).
The list is data: `fieldkit/portable/manifest.yaml`. CI proves it in an empty home on Ubuntu, Windows and macOS
(`.github/e2e/portable.py stranger` and `update`).

| Item | In the repo as | Installed by | Updated by | Status |
|---|---|---|---|---|
| Claude Code hooks (router, room, rotate, Zero anchor, owner command, trim) | `fieldkit/autopilot/room.py` (commands use the Python that ran the installer: no user name in any path) | `rules install`, every profile (was: owner profile only) | `sync --apply` rules row, portable row | closed |
| Antigravity / Gemini hooks | `fieldkit/antigravity/hooks.py` | `rules install`, every profile | same | closed |
| Global rules files (CLAUDE.md, AGENTS.md, GEMINI.md, Kiro, Gorilla OpenCode) | `rules/rules.yaml` | `rules install`; both installers | `sync --apply` rules row | closed |
| Skills | `skills/`, adopted third party | `install_skills.py`; both installers now run it | `sync --apply` skills row | closed |
| Subagent definitions and `CLAUDE_CODE_SUBAGENT_MODEL` | `fieldkit/tokens/agent_models.py` | `agent-models doctor --install`; both installers now run it | `sync --apply` portable row | closed |
| Keeper timer | `fieldkit/lifecycle/keeper.py` | asked by both installers (5c); the first `task start` also installs it | idempotent | closed (machine item, `--machine`) |
| `fieldkit.local.json` | `fieldkit.local.example.json` | a person copies it (INSTALL.md step 3) | never overwritten | by design |
| Guards that fire (push by hand, permanent delete, prompt hook) | router rows, `fieldkit/autopilot/toolrouter.py` | come with the hooks | come with the hooks | proved by `fk portable prove` and CI |
| Gorilla OpenCode before_tool hook | `fieldkit/zero/hooks.py` | `fk portable apply` (installers run it) | same | closed (G11.32d). OpenCode plugins beyond the hook: cannot close, they ship inside the OpenCode build (`gorilla-opencode` recipe), not as files Fieldkit writes |
| Codex native hooks (Zero inbox, tool router) | `fieldkit/zero/hooks.py` | `fk portable apply` (installers run it) | same | closed (G11.32d). Kiro: cannot close, no hook file format we can write; it gets the rules file only |
| `settings.json` outside hooks (`permissions`, `env`, `outputStyle`) | owner's own choices | not written, on purpose | not touched | by design |
| Memory conventions (`~/.claude/projects/*/memory`) | text in the rules | per project, by the agent | n/a | by design |
| Hog watch timer | `fieldkit/hog/install.py` | `fk portable apply --machine` (G11.45) | idempotent | closed (machine item) |
| Anything else this computer has | found by `fk gaps` (hooks, skills, tasks, git hooks, rules files, local keys) | each gap is a plan row; `fieldkit/gaps/gaps.yaml` names what is on purpose | daily keeper rule `gaps` | closed (G11.45) |
| Rust `gorilla-hook` fast path | `rust/gorilla-hook` | `fieldkit hookd switch` (owner machines) | n/a | cannot close: needs a compiled binary (`fk compileonce`, no runtime compile); a stranger uses the Python hook, same guards |

A merge never overwrites the user's own entries: hooks are added beside theirs and the old file is kept in
`state/rules-backup/claude-settings` first.

A new hook command in the code that a fresh install does not write fails `tests/test_portable.py` (it scans every `"{py}" -m fieldkit.X --hook` line). e2e-portable also asserts `fk` in a new shell, the rules files, the hooks and the keeper timer plan (G11.32d).
