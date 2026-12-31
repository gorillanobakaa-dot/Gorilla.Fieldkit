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

## Repairs that Fieldkit starts by itself

A repair job costs credit, so the fault is proven first, by a check that uses no AI. All four answers must be yes:

1. Is it really broken? Two crashes in a row count. A refusal, a limit or a slow job does not.
2. Does it matter? Each kind of fault says what it does to you, what it does to the project and which goal it serves.
3. Is nobody repairing it already?
4. Has this alarm been right? After one false alarm its kind starts nothing until the part that raised it is changed.

A no or an unknown starts nothing. When a job does start you get a message in the chat: what started, why, each fault in
plain words, where it is, what was checked, and the full path of the saved review. A second message says how it ended.
A false alarm is written down as a lesson. `fk rsi repairs` shows every such job and counts the false alarms (goal: 0).
The kinds and the words of the message are data: `fieldkit/lifecycle/selfrepair.yaml`. A kind that is not listed there
starts nothing.

Recording an AI's scripts is `fk rsi capture` (off until you switch it on for one lesson).
What was reached and must stay is `fk rsi floors`.

## The one lesson store

`fieldkit/method/mistakes.yaml` is the one lesson store. A lesson counts when it has a record there.
The don't list (`fieldkit/method/dont.yaml`) holds its rules. Notes written with `add` are only the waiting room.

## The old names

`fk capture`, `fk lessons`, `fk mistake`, `fk dont`, `fk learned`, `fk lessons-wire` and `fk goals` work as before.
