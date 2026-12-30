# How the harness learns from a mistake

Languages: [English](LEARNING-LOOP.md) · [Español](LEARNING-LOOP.es.md) · [Italiano](LEARNING-LOOP.it.md) · [Português](LEARNING-LOOP.pt.md) · [Română](LEARNING-LOOP.ro.md)

## Plain track

Think of a shop with a notebook by the till. When something goes wrong, someone writes it down. Then the shop
fixes the cause, pins a note on the wall ("never do this again"), and adds a step to the opening checklist.

Fieldkit keeps that notebook for you, in the background. Four things happen:

1. The mistake is written down.
2. It is fixed at the source, with a check that would fail if the mistake came back.
3. A rule and a checklist step are added, so the next helper reads them before it acts.
4. The next release carries the fix to every install.

This is not a model that trains itself. It is a harness that keeps what was learned, so you never have to
remember it or explain it twice.

What is not built yet: a mistake is still noticed by a person or by an alarm. The harness does not yet notice
every one by itself. The open work is plan rows G19.544 (every rule has a check that runs) and G19.548, step 8.

## Developer track

Flow: `fieldkit lessons mistake` records it, the fix lands in the source with a test that can fail
(`fieldkit mutate`), then a rule in `fieldkit/method/dont.yaml` (`fk dont`), a step in the project's
`cookbook.yaml`, a plan row in `docs/plan/rows`, and the next public release.

Each project gets it in its own harness (GitHub, Gorilla OpenCode, the Firefox build).
Count it: `fk learned --days N`. On 2026-12-29, over 365 days: 593 rules, 436 cookbook steps, 63 gates, 318 signatures.
Rules with a test and mistakes recorded: NOT counted for this page; `fieldkit lessons check` is the check CI runs.
Sources: [docs/research/LEARNING-LOOP-SOURCES.md](research/LEARNING-LOOP-SOURCES.md). Why: `fieldkit explain lessons-learned`.

See what each harness has taken from the others: `fieldkit lessons wire`. See which rules have a check that can fail: `fieldkit lessons proofs`. Find disagreeing records: `fieldkit lessons notice`. All three read files only: no model, no network, same on Windows and Linux.

## Two ways in, one loop

A lesson reaches the harness in two ways. A mistake happens and is recorded (`fieldkit lessons mistake`). Or a person
teaches one on purpose with capture (`fieldkit capture start`, then `fieldkit capture off --distill`). Both end in the
same table: `fieldkit lessons wire` lists each lesson per harness, taken or not taken. A captured lesson that was
distilled is offered to its own project and, with `--every-project`, to every harness. It is the same record shape and
the same table, and capture still works alone, with no model and no network. Code: `lessonwire.offer_captured`.
