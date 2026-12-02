# v0.10.24, for developers
**Date:** 2026-12-02

---

## Summary

Covers `v0.10.23..origin/main`, pull requests 811, 812, 813, 814, and 815: adds the `gorilla-tidy` Rust crate and `fieldkit tidy` CLI (`status`, `prove`, `plan`, `run`, `verify`), fixes full-worktree permanence scanning, maps required CI checks from `ci_os_jobs.yaml`, and wires `tidy` into tool cards, hooks, the tool router, the keeper, sitrep, and `skills/fieldkit-tidy/SKILL.md`.

## Known alternatives considered

Not available in the source material.

## Architecture impact

- `rust/gorilla-tidy/` implements deterministic git and gh release proofs (`MERGED`, `SAME-PATCH`, `SAME-TREE`, `SAME-CONTENT`, `SUPERSEDED`, `EMPTY`, `PORT-FAILED`, `NOT-IN-RELEASE`, `STATE-NOISE`, `REAL-WORK`, `UNPROVEN`) and claim verification (`--claims`) with JSON output.
- `fieldkit/tidy/` (`cli.py`, `inventory.py`, `actions.py`, `ports.py`) wraps `gorilla-tidy`, plans and executes journaled reconciliation (`state/tidy/journal.jsonl`), writes conflict/port-failed briefs, probes household peers, and registers `fk` front-door aliases.
- `fieldkit/lifecycle/permanence.py` scans every worktree during explicit checks and prints `tidy status --quiet`.
- `fieldkit/method/ship.py` reads required Linux and Windows check names from `fieldkit/method/ci_os_jobs.yaml`.
- `fieldkit/desk/tools.yaml` adds `tidy` and per-command cards (`tidy-status`, `tidy-prove`, `tidy-plan`, `tidy-run`, `tidy-verify`); `fieldkit/autopilot/toolrouter.py` routes hand-rolled `git cherry`, `git worktree list`, and `git branch --merged` audits to `fieldkit tidy prove`; `fieldkit/lifecycle/keeper.py` and `keeper.yaml` add a 2-hour `tidy` rule; `fieldkit/sitrep/gather.py` embeds the TIDY status line; `fieldkit/tokens/rotate.py` runs `tidy status --quiet` in `stop_hook`; `skills/fieldkit-tidy/SKILL.md` provides the one-paragraph weak-model recipe.

## Tests

Covered on Linux and Windows CI by `tests/test_tidy.py`, `tests/test_tidy_proof.py`, `tests/test_tidy_wiring.py`, `tests/test_permanence.py`, `tests/test_ship_audit_release.py`, `tests/test_autopilot_toolrouter.py`, `tests/test_fk_front.py`, and `.github/e2e/tidy.py`.
