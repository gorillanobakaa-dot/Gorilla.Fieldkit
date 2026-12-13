# Tools and procedures that do the same job (plan row F6)

One line per pair or group: what stays, what becomes an old name, or why both stay. Found from `fieldkit/desk/tools.yaml`
(611 cards: cards sharing one command, and cards whose titles share half their words) and from the skills and core rules.
The merges themselves belong to other rows.

## Cards that start the same command

| Cards | Decision | Why / where |
|---|---|---|
| `rules`, `rules-song` | keep both | one command, two jobs: the core rules as data, and the check across every project's instruction files |
| `shot`, `shot-look` | keep both | reading numbers off a screenshot and comparing two screenshots are different questions |
| `antigravity-harness`, `antigravity-bridge` | `antigravity-harness` stays; `antigravity-bridge` should become its old name | same command and the same product, two cards only split the verb list. Merge row: P51 |

## Cards with near-identical titles

| Cards | Decision | Why |
|---|---|---|
| `win11-*` and `win11-*-check` (twelve pairs) | keep both | `-check` only reads; the other changes Windows. Different safety class, so two cards is right |
| `harness-firefox`, `harness-opencode`, `harness-kernel` | keep both | one per project |
| `dual-track-session-render`, `dual-track-release-render` | keep both | different documents from different inputs |
| `searchfox-includers`, `searchfox-deps` | keep both | opposite directions of one graph |
| `take-ownership`, `take-drive-ownership` | keep both | one file against a whole drive: very different risk |

## Procedures

| Procedures | Stays | Becomes the old way | Why / row |
|---|---|---|---|
| `fieldkit emerge run` / `fieldkit pipeline run` | `emerge` | `pipeline run` typed by hand (skill `fieldkit-build`) | core rule BUILDS: every build goes through emerge; pipelines stay as what emerge calls. P41e |
| `fieldkit guard` / `python -m fieldkit.core.preflight` / `fieldkit hog preflight` | `guard` to run a command | the module form stays internal | `hog preflight` is the checks alone. Keep both names; no new row |
| `fieldkit ship preflight` / `fieldkit guard`'s preflight | keep both | - | same word, different jobs: static gates before a push against machine health before heavy work |
| `fieldkit sync` / `fieldkit update` | keep both | - | git checkouts against installed programs (`update` exists because checkouts are not installs) |
| `fieldkit pfind` / `fieldkit size find` / `fieldkit tools find` | keep all three | - | content, disk and tool catalogue |
| `fieldkit rotate handover` / `fieldkit handover` | keep both | - | a session successor against a fix handed to another person |

## Not covered

Skills against commands were compared only for the rows above; functions duplicated inside the code were measured
separately in stage F (20 groups, 227 lines).
