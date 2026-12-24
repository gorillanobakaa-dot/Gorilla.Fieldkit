# Fieldkit 0.12.0: one session front door, Rust readers, a 3 CPU-second keeper round, 446 proof plans, and a measured don't list

**Version:** 0.12.0
**Date:** 2026-12-24

---

## Summary

1,025 pull requests (3,856 commits, 2,419 files) merged between `v0.11.1` (19 December 2026) and 24 December. They come from unattended runs and from a line-by-line audit of the tree (401,729 of 409,048 lines read). Scope: session tools behind `fk session` with a Rust engine, review and inbox screens, message rules, roadmap writer, keeper and hook cost, merge train and CI selection, tool-router precision, proof plans, and the don't list.

## Known alternatives considered

A higher memory budget for the hook server was not chosen: the 50 MB budget protects 4 GB laptops, so the unread ledger was cut from 10.8 MB to 2.5 MB instead. A fixed number of parallel job starts was not chosen: the bound follows the machine (one on a two-core laptop). Removing the Python session readers was not chosen: they are the fallback until the ready-made Rust program is proven on a new install.

## Architecture impact

Work stops on proof only, never on elapsed time. `fk session` is a facade over the existing readers. The don't list is data (`fieldkit/method/dont.yaml`) that briefs and hooks quote before an edit. `slotfill` asks the ledger, GitHub and the last job's answer before a paid start.

## Toolchain

```
Python 3.11 or newer; Rust crates are std only and optional. Release: `fieldkit emerge run fieldkit --mode release --var tag=v0.12.0`, then `fieldkit ship gh-release v0.12.0`.
```

## Resource deltas

| What | Before | After |
|------|--------|-------|
| Keeper round, CPU | 26 to 60 s (22 Dec) | 2.3 to 5.3 s, median 3.2 s (24 Dec, 8 rounds) |
| Keeper round, memory | 250 MB | 63 to 76 MB |
| Tool-router hook call | 0.3 to 0.4 s | 0.11 s |
| Job start | 33 to 164 s | median 15 s (19 starts; two outliers, 105 and 293 s) |
| Unread ledger read by the hook | 10.8 MB, 21,028 rows | 2.5 MB, 4,736 rows |
| `ship overlap` at a push | 35 to 42 s | 4.2 s |
| `codegate` on 237 files | 55 s | 8 s |
| 425 manual pages | 6.5 s | 1.3 s |
| Refused agent calls per 1,000 | 99.5 (16 Dec) | 41.8 (24 Dec) |

All measured on a 12-thread laptop with 64 GB. No figure was measured on 2010 hardware.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/sessionfront/` | added | Ten session commands, each with its own parser | `fk session VERB`; old commands stay as aliases |
| `rust/gorilla-audit/` | modified | Audit and relapse reader | Also cost, agent-sessions, rotate, hand-off, harvest, capture and counters, with a parity test against the Python answers |
| `.github/workflows/audit-binaries.yml` | added | Cargo needed on the user's computer | Ready programs for Windows x64, static Linux x64, macOS x64 and arm64, built from the tag |
| `fieldkit/roadmap/` | added | Status asked from a model | `ROADMAP.md` generated from git, pull requests and plan rows |
| `fieldkit/method/dont.yaml` | added | Lessons in prose | 226 rules: id, cost, replacement, proof file or `open` |
| `.github/workflows/proofs.yml` | added | Proof plans ran on one laptop | Every `tests/*_mutations.yaml` runs nightly; a pull request runs the plans it changes |
| `fieldkit/lifecycle/slotfill.py` | modified | A finished row could get paid jobs again | Waits for the merge, for changed text, or closes when the gap is gone |
| `fieldkit/lifecycle/spares.py` | added | `git worktree add` at each start (38 s) | One folder kept ready per job place |
| `fieldkit/review.py` | modified | One request opened the whole list | `fk review N` shows one request; repeated keys are idempotent |

## Subsystem changes

**SESSIONS:** One YAML adapter per agent; `cost --week` counts every agent that writes its usage.

**MERGE TRAIN:** Batches join green pull requests; a red member is dropped alone; reruns only failed jobs; direct merges when the queue is short.

**TOOL ROUTER:** Judges the statement that runs, not quoted text; refuses an identical repeat with the next command.

**INTERFACE:** Message rules in `fieldkit/ui/message_rules.yaml`, swept from an empty home folder in CI; five languages, English by default.

**TOOLS:** 413 cards became 394 while functions were added: 27 academic cards are one.

**ENGINEERING:** `docs/ENGINEERING.md`: standard library first, bounded memory, no speculative layers; every rule has a gate.

## Test coverage

- **Added:** Test files 881 to 1,126; mutation plans 246 to 446.
- **Removed:** Tests of the removed languages and of the retired dispatcher.
- **Notes:** Tests run in GitHub CI on Windows and Linux; install paths also on macOS. A mutation that survives fails the proofs run.

## Security posture

No new network service and no telemetry. The live copy that hooks run from refuses branch switches after the lockout of 2026-12-20 (`docs/incidents/`). Commits may carry only allowed identities. Computer names are no longer written to GitHub.

## Deployment

**Prerequisites:**
- Python 3.11 or newer
- Git

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.12.0` is listed by `git tag -l v0.12.0`
# install
git checkout v0.12.0
# Expected: `HEAD is now at` the `v0.12.0` commit
# verify
python -m fieldkit --version
# Expected: `0.12.0`
# verify_active
python -m fieldkit portable
# Expected: Every component listed as present; exit status `0`
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.11.1`

## Known issues

**[medium]** Refusals stay near 42 per 1,000 (deferred to next version)
- Cause: About 10 per 1,000 are rightful; the rest are shapes the router still misreads
- Remedy: `fieldkit refusals --json list` shows each; the next log review follows this release

**[low]** The hook server restarts about every 60 calls (deferred to next version)
- Cause: Its working set sits 2 to 3 MB under the 50 MB budget
- Remedy: None needed: the cold path answers meanwhile

**[low]** `fk session` answers from Python
- Cause: The ready Rust program was not found
- Remedy: Update from the release; the answers are the same

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 1,025 pull requests, 3,856 commits, 2,419 files | 📄 stated in input | git log, git rev-list and git diff --shortstat v0.11.1..origin/main, 2026-12-24 |
| Resource table | 📄 stated in input | docs/plan/rows G18.96, G18.98, G18.107, G18.74 and the keeper timing log |
| All binaries come from the tag | 📄 stated in input | audit-binaries.yml workflow_call from release.yml |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*