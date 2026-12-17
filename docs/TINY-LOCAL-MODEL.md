# A tiny local model for the harness (G15.25, idea I-121)

## In plain words

The goal: a small model that lives on the laptop and runs Fieldkit's routine work, so no paid provider is needed
for it. It learns from Fieldkit's own records: what was captured, the lessons, and the finished briefs with their
results. Everything stays on the machine. Nothing is sent out and nothing personal is published.

## Five tests (docs/VISION.md)

1. Long horizon: training and use run from a file and a command, with no model awake and no approval.
2. Lay users: one command, one plain result line.
3. Small models: the model is small by design; its job is the same file-and-command steps a person would do.
4. Every agent and provider: the data format is plain JSONL; any trainer or runtime can read it.
5. Aliases: each stage below gets an `fk` alias in the same PR that adds its command.

## Stages (each one is its own PR)

| Stage | What | Done when |
|-------|------|-----------|
| 1 | This plan, and the rule that training data is built only from local, privacy-scanned sources | merged |
| 2 | `fieldkit tinymodel dataset` (planned; the command does not exist yet): write `state/tinymodel/train.jsonl` (prompt, answer pairs) from lessons, finished briefs and their reports, using the `fk sessions` export; every row passes `fieldkit privacy scan` first; rows from failed jobs are dropped | a test proves a seeded secret and a failed job never reach the file |
| 3 | `fieldkit tinymodel eval` (planned; the command does not exist yet): a fixed held-out set of routine tasks (find a tool, pick the right command, write a report) scored by a script, not by a model | score printed as one line |
| 4 | `fieldkit tinymodel train` (planned; the command does not exist yet): fine-tune a small open model within the machine's measured limits (`admit`, `models-gguf`; VAIO and Mac have no AVX2), run through `fieldkit guard --` | model file plus eval score |
| 5 | Route: `fieldkit models menu` lists the local model; the spend guard sends routine rows to it and climbs to a paid model on a failed eval | a row finished with the local model and no provider call |

## Limits

- Training needs measured RAM, CPU and heat figures from the tools above, never numbers from memory.
- The dataset is private. It is never committed (`state/` is untracked) and never published with a release.
- A model that fails its eval is not routed to; the harness falls back to the current provider.
