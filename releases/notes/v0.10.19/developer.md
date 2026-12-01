- **Skills on demand (#748):** names only for Claude Code, one stub for other agents, `fieldkit skills find|load|check` and a drift line.
- **Output trimming (#730, #736):** `fieldkit trim -- CMD` keeps the exit code and the full output in 200 reused files; a PostToolUse hook shortens long Bash results.
- **Shipping (#724, #727, #732, #740, #747):** `ship push --auto --job NAME` (`--hold` records a branch); classic branch protection checks are counted; one release entry point; `ship audit` names the worktree that holds the base; `ship ... --help` is allowed by the hard lines.
- **Guard (#746):** a fresh TPFanControl status with `fault=1` and `bios_verified=0` refuses or stops the job; a missing or stale status changes nothing.
- **Sessions (#726, #729, #731, #742, #744):** `session-review` find, select and export; `handoff --list` reads the Gorilla OpenCode database; `handoff --dry-run` is read-only; session cost totals are counted once; a faster Stop hook.
- **Tools (#723, #731, #735):** `gorilla-audit` (Rust, standard library only) with an emerge recipe; `fieldkit office convert`; OCR names each file.
- **Model tuning (#733, #734, #737, #738, #739, #741, #743, #745):** current MTP flag, modelKey loading including virtual models, saved load defaults, battery warning, KV type and expert count reports.
- **CI (#725, #728):** whole-suite runs fall back to a file-count split on low duration coverage; pip downloads are cached in the release workflow.

How to check it: `fieldkit integration check --repo . --changed v0.10.18`, and the `tests` workflow on the tagged commit.
