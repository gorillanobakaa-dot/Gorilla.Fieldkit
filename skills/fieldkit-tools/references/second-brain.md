# SECOND.BRAIN tools (G9.18, G9.20)

The data stays on the owner's disk. Only these tools are public. Path: `FIELDKIT_BRAIN_DIR` (or `FIELDKIT_UK_DB` for the
UK file), else `{"brain": {"root": FOLDER, "uk_db": FILE}}` in fieldkit.local.json, else `~/Documents/SECOND.BRAIN`.

`fieldkit uk-data tables [WORDS] | find POSTCODE-OR-PLACE-OR-CODE | get TABLE [--where COL=VAL] [-n N]` (card uk-data,
short name `fk uk-data`): the UK open-data file (ONS postcodes, TfL, Ofcom, area codes), read-only. Every answer names
its table, publisher and licence. Exit 3: nothing found or the file is not on this computer.
