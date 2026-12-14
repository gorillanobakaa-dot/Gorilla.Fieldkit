# Audit report with sections A to F: decision (row G13.8, 2026-12-13)

**Decision: no separate A-F report is written.** The sections it promised already exist as checked work, and a second
document would drift from them.

Evidence (merged on main):

- Findings sorted, noise rules with their reason shown: F1, PR 1236 (merge 5b508dab), result list in
  `state/briefs/wave1/F1-urgent-findings.md`.
- Tools and procedures that do the same job, each line with a row or a reason to keep both: F6, PR 1238
  (merge b2a4bc4c), `docs/TOOL-OVERLAPS.md`.
- Refusals give a real command: PR 835 and 836.

What stays open and is not a report: the Rust audit engine (G13.7). Each run of it writes its own checked report;
that is where a future requirements matrix belongs.

Limit: the installed `gorilla-audit` is still the 2026-12-08 build (F1 note); that is a release matter, not a report.
