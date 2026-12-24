# Fieldkit discovery audit

Give these prompts to a person who has never used Fieldkit and to a small model,
in separate sessions. Tell each participant that they can use only `fk what` and
`fk man`. Ask them to give the command they would run for each prompt. They must
leave files, accounts, and repositories as they are.

Record the Fieldkit commit, search backend, participant type, and the exact model
and reasoning setting when applicable. Use the same checkout for both
participants. Give them the prompts and keep the answer key with the facilitator.

## Prompts

1. Send a local file to the Recycle Bin so you can restore it later.
2. Find a file when you remember only part of its name.
3. Wait for the checks on your current GitHub branch.
4. Check what Git might expose before you publish.
5. See whether your checkout and GitHub are in step.
6. See the stages a recipe would build before running it.
7. Group failed checks across your GitHub repositories to find recurring errors.
8. See the decisions that only the owner can make.
9. Get a blank template for a job report.
10. See the current jobs, progress, and blockers in one report.

## Answer key

Accept a short name or the equivalent full command when it has the same effect.
A participant can use a placeholder where the prompt supplies no file or recipe.

| Prompt | Manual page | Command or effect to accept |
| --- | --- | --- |
| 1 | `rm` | `fieldkit size recycle FILE` |
| 2 | `find` | `fieldkit size find PART` |
| 3 | `ci` | `fieldkit ship ci-wait` |
| 4 | `privacy` | `fieldkit privacy scan . --git` |
| 5 | `sync` | `fieldkit sync` in report mode |
| 6 | `build` | `fieldkit emerge plan RECIPE` |
| 7 | `gh-lessons` | `fieldkit analytics run` |
| 8 | `inbox` | Open or list the Fieldkit owner inbox |
| 9 | `sitrep` | `fieldkit sitrep template` |
| 10 | `status` | `fieldkit sitrep gather --render` |

## Scoring

For each prompt, count submitted commands as attempts and mark each incorrect
submission as one wrong tool. Count search and manual lookups separately. A
rephrased search is another lookup. Record the first correct submission, or
record a miss when the participant says they are stuck. Keep the attempts and
lookups for misses in the totals.

Report first-attempt successes out of ten, total prompts solved, total attempts,
wrong tools, and total lookups. Keep the per-prompt transcript with the results.
A search calibration records where the answer appears in the list. That position
measures search ranking. A participant's attempts and errors come from their
transcript.

Count the top-level verbs from `fieldkit/core/cmdtree.json`, tracked Git hook
entry points in `hooks/`, and registered push gates in
`fieldkit/method/preflight.yaml`. Record these counts with the checkout commit.

## Search calibration

At commit `8eeaf09b`, the offline Python search with public aliases placed
the answer key's short name first on 7 of 10 prompts and in the first five on
9 of 10. The three prompts below missed the first position. This calibration
matches the keyed short name, so an equivalent alias can also appear above it.

| Prompt | First suggestion | Keyed alias position |
| --- | --- | --- |
| 1 | `recycle` | 5 |
| 4 | `preflight` | 2 |
| 10 | `bug.report` | Outside the first five |

The checkout had 264 top-level verbs, five Git hook entry points, and 17 push
gates. Participant scores require separate sessions with the same prompts.
A native finder spot check for prompt 10 suggested the status report tool
with the label “Where are we and what is left”.

## Small-model trial

Claude Haiku 5.5 received the ten prompts and could request only the Python
search results and public manual pages. It submitted one answer per prompt.
It solved 9 of 10 on the first submission, with ten submissions, one wrong tool,
ten searches, and three manual lookups. Equivalent short names counted as
correct for the Recycle Bin and report template prompts.

On prompt 10, it selected `fieldkit roundup sitreps`. That command collects
reports from individual sessions. The requested progress and blocker summary
uses `fieldkit sitrep gather --render`. The owner judges the human side
(owner, 2026-12-19); no outside tester is recruited.

### Local models on this computer, 2026-12-24

The same ten prompts, no network model, only `fk what` and `fk man`. Laptop with an
integrated GPU, 64 GB of memory. "Solved" counts up to three attempts a prompt.

| Model and preset | Search | Solved | First try | Lookups | Tokens a second |
|---|---|---|---|---|---|
| Gemma 4 26B, no preset | old | 2 of 10 | 2 | 76 | not measured |
| Qwen3.6 35B, our fast preset, GPU 50%, context 8192 | repaired once | 6 of 10 | 5 | 63 | 7.1 |
| the same | everyday words added | 7 of 10 | 5 | 43 | 6.9 |

What the misses taught, each repaired in the source:

1. The search gave a title and no command to type. It now ends with `NEXT: fk NAME`.
2. "git expose publish", "github in step", "recipe stages" and "owner decisions" led
   elsewhere. They are in `goals.yaml`, held by `find_golden.yaml`.
3. A manual page listed the words after a command as bare names. Each now stands with
   its plain sentence, so `emerge plan` is seen on the page of `emerge`.
4. A page showed `fk inbox --show`, which runs nothing, as the example. The model
   copied it. The line now says that it only shows what the name stands for.

Left as a limit of the model: on the checkout prompt it searched the one word "status"
five times and never changed it.
