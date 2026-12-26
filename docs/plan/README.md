# The master plan, on disk

1. `docs/plan/rows/` holds the rows still to do in the open plan: one file per row, open it with any text editor.
2. `docs/plan/done/` holds the finished and dropped rows of the open plan; nothing is ever deleted.
3. `docs/plan/closed/FIRST--LAST/` holds each finished plan, unchanged: its rows, `PLAN.md` (start, end, counts, where each row went) and `SHA256SUMS`.
4. One command counts them, with no model and no network: `fieldkit plan master left` (short: `fk master`).
5. `fieldkit plan master close` (fk plan-close) ends the open plan after a review of each row left; `fieldkit plan master verify` (fk plan-verify) proves a closed plan unchanged.
