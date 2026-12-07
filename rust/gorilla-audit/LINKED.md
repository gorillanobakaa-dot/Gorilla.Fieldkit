# Linked repositories (proposal P0): licence, interface, revision looked at

Observed 2026-12-07 through the GitHub API. "Revision" is evidence of what was looked at, not a pin: nothing here is
fetched at that revision.

## Our own

| Repository | Licence | Newest revision | Gathered copy | Interface used | Decision |
|-|-|-|-|-|-|
| Gorilla.Fieldkit | AGPL-3.0 | 5cc66cad07e3 | this repository | `fieldkit audit`, `fieldkit guard`, `fieldkit integration check` | host harness |
| Gorilla.Opencode | MIT | 3e48edec5bb3 | none | consumer only; its session database is read by `sessions` | no link |
| gorilla-size | AGPL-3.0 | d6b4de2f8b2c | 6ca8358 | `fieldkit size --json`; machine profile file | reuse profile |
| pfind | AGPL-3.0 | d749a33e577e | 8e6e858 | `fieldkit pfind --json --no-color` | optional search |
| dual-track-doc-generator | no licence file | 25dd6d55696a | 94e6a6c | `dual_track.py session prep TARGET --since REF --narrative FILE` | adapter (P5) |
| code-review-toolkit | private, no licence file | a06434a75ece | b95ce79 | `code_review.py TARGET --audience agent --results-dir DIR` | adapter (P4), never with `--llm-endpoint` |
| TPFanCtrl2 | Unlicense | 86b68a6d4fc6 | none | none | audited project only |

The gathered copies are older than the newest revisions. An adapter says which copy it ran.

## Candidates from the proposal, none linked, vendored or installed

| Repository | Licence | Newest revision | Language | Why not used |
|-|-|-|-|-|
| Aletheore/Aletheore | AGPL-3.0 | cd0f473ec741 | Python | the engine collects its own evidence |
| google/lightflow | Apache-2.0 | 53a757ac1bf6 | Python | reference for stages; `audit` has its own |
| jdmsharpe/repo-scout | MIT | 2b4b46405768 | Rust | `git` and `remote` cover it |
| johnaparker/git-scan | MIT | 0b77017c5593 | Python | `remote` covers it |
| cli/cli | MIT | 73e7b01ed3b2 | Go | used as the installed `gh` program |
| strictdoc-project/strictdoc | not recognized by GitHub | 371e80f8187e | Python | no explicit trace links to import |
| itsallcode/openfasttrace | GPL-3.0 | a141b63f58cd | Java | needs a Java runtime |
| ast-grep/ast-grep | MIT | 9813b00dc346 | Rust | optional; not installed by this tool |
| rhysd/actionlint | MIT | 011a6d15e749 | Go | optional; not installed by this tool |
| anvesx/repo-analyser | no licence file | feb17c89eb39 | Python | no licence |
| GitoxideLabs/gitoxide | Apache-2.0 | 8b8bb8b2ad09 | Rust | Git itself is used; no crate is linked |

Not checked: the interfaces of the candidates were not run. Before one is used, read its licence file and try it.
