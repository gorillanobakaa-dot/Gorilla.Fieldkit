# rsi: how Fieldkit learns

A mistake is made once, written down, turned into something that stops it, and offered to every other harness.
`fk rsi` shows the tree. It runs without a model and without a network.

## The one workflow

| Step | What you do | Command |
|------|-------------|---------|
| Record | Write down what failed and what fixed it. | `fk rsi mistakes add "WHAT FAILED - WHAT FIXED IT"` |
| Distil | Gather the notes; turn recorded work into patterns. | `fk rsi mistakes collect`, `fk rsi capture distill pairs` |
| Rule | Give a repeated mistake a record with its barriers. | `fk rsi mistakes mistake ID`, `fk rsi mistakes dont` |
| Check | Fail when a mistake seen twice has nothing that stops it. | `fk rsi mistakes check` |
| Share | See which harness has taken which lesson. | `fk rsi share` |

Recording an AI's scripts is `fk rsi capture` (off until you switch it on for one lesson).
What was reached and must stay is `fk rsi floors`.

## The one lesson store

`fieldkit/method/mistakes.yaml` is the one lesson store. A lesson counts when it has a record there.
The don't list (`fieldkit/method/dont.yaml`) holds its rules. Notes written with `add` are only the waiting room.

## The old names

`fk capture`, `fk lessons`, `fk mistake`, `fk dont`, `fk learned`, `fk lessons-wire` and `fk goals` work as before.
