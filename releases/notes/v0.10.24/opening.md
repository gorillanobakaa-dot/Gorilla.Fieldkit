## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.24 adds `fieldkit tidy`, a deterministic repository reconciliation tool backed by the `gorilla-tidy` Rust binary that proves which local branches, worktrees, and uncommitted changes are already in the published GitHub release and safely cleans up proven drift without losing work.

## Should you download it?

Download it if you work across multiple Git branches and worktrees and want one command (`fieldkit tidy status`, `prove`, `plan`, `run`, `verify`) that shows what is not in the published release, reconciles proven drift, and protects unmerged or failed-port work.

## Why this matters

Checking whether local repositories match GitHub and cleaning stale branches no longer requires hand-rolled git audits or model guesswork: every classification prints its commit or patch evidence, and every destructive action is journaled with a restore line.
