# SECOND.BRAIN tools (G9.18, G9.20)

The data stays on the owner's disk. Only these tools are public. Path: `FIELDKIT_BRAIN_DIR` (or `FIELDKIT_UK_DB` for the
UK file), else `{"brain": {"root": FOLDER, "uk_db": FILE}}` in fieldkit.local.json, else `~/Documents/SECOND.BRAIN`.

`fieldkit uk-data tables [WORDS] | find POSTCODE-OR-PLACE-OR-CODE | get TABLE [--where COL=VAL] [-n N]` (card uk-data,
short name `fk uk-data`): the UK open-data file (ONS postcodes, TfL, Ofcom, area codes), read-only. Every answer names
its table, publisher and licence. Exit 3: nothing found or the file is not on this computer.

`fieldkit brain search WORDS | recall WORDS | write lesson --title T --problem P --solution S | rebuild [--dry-run]` (card
brain, G9.20 and G9.21): the SECOND.BRAIN concepts, on Windows and Linux. `search` is SQLite FTS5 and always works.
`recall` needs chromadb and sentence-transformers, which the tool never installs (the first use downloads a model, the
owner decides): without them it says so and points to `search`. `rebuild` checks the new brain.db before it replaces the
old one (kept as brain.db.bak-STAMP); `write` never overwrites a lesson. The XML concepts are the truth.

`fieldkit brain-lessons list | find WORDS [-n N] | check` (card brain-lessons, G9.19): the Estate.Memory lesson atoms.
`find` answers with the cue to look (when_to_recall) and the wrong instinct, the two fields the atoms exist for.
`check` applies the rules of Estate.Memory/SCHEMA.md (both cue fields present, about 500 words). Exit 3 on a failing atom.

The sorting of every SECOND.BRAIN script and lesson: docs/SECOND-BRAIN-SCRIPTS.md.
