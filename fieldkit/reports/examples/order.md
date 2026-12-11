<!-- report: order -->
# Job order: the comms and reports harness

## Situation

- Reports today follow no fixed shape.
- Older work in the Review folder was never reported back.

## Mission

Build one checked report harness so that the owner can verify every job by hand.

## Intent

- Every report has a published shape and a checker.

## Tasks

1. Write the schema.
2. Write the checkers and the state file tool.
3. Wire the gates.

## Limits

- Never weaken a guard.
- Tests run in CI only.

## Done when

1. The pull request is merged on green CI.
2. The next public release includes it.

## Support

- The doctrine summary in the sources page.

## Reporting

- Send a sitrep to Zero every 30 minutes and when the job ends.
