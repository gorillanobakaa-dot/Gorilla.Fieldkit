# Gorilla Scorecard Audit

How often did each AI model, at each effort level, finish a job **on the first try**? This counts it from records
already on your computer (Claude Code, Codex, Kiro, OpenCode, Antigravity) and your GitHub pull requests. It guesses
nothing: a model or effort no record shows is "unknown" or "not recorded". It only reads.

Needs Python 3.11+ and PyYAML (`pip install pyyaml`). GitHub data needs `gh`, logged in; without it the local records
are still counted and the run says GitHub was not read.

```
scorecard.cmd              (Windows)
sh scorecard.sh            (Linux, macOS)
```

`scorecard.cmd --cost` / `sh scorecard.sh --cost` answers the money question: dollars per **finished** job, every try
counted, and whether starting on Opus at once is cheaper. It writes `cost.routing.md` and `cost.routing.yaml`; a number
with no record is `n/a`. Prices are in `prices.json`, formulas and thresholds in `scorecard.yaml`.

Options: `--months N`, `--out DIR`, `--offline` (reuse the last GitHub answer), `--json`, `--ledger DIR`.

Results, in `./model-scorecard`: `README.md` (summary, Romanian), `success.failure.profile.for.models.yaml`
(every number, per kind of task), `raw.csv` (one line per job with the rule applied).

The rules (what counts as success, model failure or harness stop), the kind keywords and each agent's log locations
are in `scorecard.yaml` and at the top of the YAML result. A new agent is a new block in `scorecard.yaml`.

This copy is made by `fieldkit models scorecard --export-standalone DIR`; change the code in Gorilla Fieldkit.

## Pe scurt (română)

Arată cât de des reușește fiecare model din prima, pe fiecare tip de lucrare. Pornești `scorecard.cmd` (Windows) sau
`sh scorecard.sh` (Linux, macOS) și citești `model-scorecard/README.md`. Doar citește, nu schimbă nimic.
Cu `--cost` arată câți dolari costă fiecare lucrare **terminată** și dacă e mai ieftin să pornești direct pe Opus.
