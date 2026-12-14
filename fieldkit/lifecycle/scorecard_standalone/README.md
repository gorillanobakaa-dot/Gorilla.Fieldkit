# Gorilla Scorecard Audit

**What does a finished job really cost you, depending on the model you start it on?** This counts it from the logs your
coding agents already keep on your computer: every retry, every re-read of the context, and the money spent on jobs
that never finished. It recommends a start per kind of task only when two ways of starting have at least ten jobs each.
It guesses nothing (`NO_DATA`, `NO_PRICE`) and only reads.

Token counts are read for **Claude Code** and **Codex**. Kiro, OpenCode and Antigravity logs hold none it can use, and
the report says so. A job is finished when its pull request merged or the session made a commit. A session with more
than five typed messages is a conversation: its money is shown apart.

Needs Python 3.11+ and PyYAML (`pip install pyyaml`). GitHub data needs `gh`, logged in; without it the local records
are still counted and the run says GitHub was not read.

```
scorecard.cmd              (Windows)
sh scorecard.sh            (Linux, macOS)
```

Options: `--months N`, `--out DIR`, `--offline` (reuse the last GitHub answer), `--json`, `--lang ro`, `--cost` (only
the two money files), `--ledger DIR`.

Results, in `./model-scorecard`: `README.md` (the answer first, then the money tables, then first-try success),
`cost.routing.md` and `cost.routing.yaml`, `success.failure.profile.for.models.yaml`, `raw.csv`.

Prices are in `prices.json` (the report says when they were read). Formulas, thresholds, kind words and each agent's
log places and token fields are in `scorecard.yaml`; a new agent is a new block there.

This copy is made by `fieldkit models scorecard --export-standalone DIR`; change the code in Gorilla Fieldkit.

## Pe scurt (română)

Arată câți dolari reali te costă fiecare lucrare **terminată**, după modelul pe care o pornești. Pornești
`scorecard.cmd --lang ro` (Windows) sau `sh scorecard.sh --lang ro` (Linux, macOS) și citești
`model-scorecard/README.md`. Doar citește, nu schimbă nimic.
