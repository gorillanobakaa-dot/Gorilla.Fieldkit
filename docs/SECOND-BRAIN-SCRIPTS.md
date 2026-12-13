# SECOND.BRAIN scripts and lessons sorted into the harnesses (G9.15, owner order 2026-12-09)

SECOND.BRAIN came from the VAIO over the cable. Its scripts were written on Linux for one laptop, with fixed paths. Each
one was read and given one verdict. Originals were copied, never changed or deleted. The three inventory files
(`SCRIPT_INVENTORY.md`, `SCRIPT_REGISTRY_GENERATED.md`, `SCRIPTS_REORGANIZATION_COMPLETE.md`) were read as data: they
list far more scripts than the folder holds (the count of 173 files is mostly the git folder of `dual-track`, the
recovery kit's lists and `__pycache__`); about 55 real scripts exist.

## New tools (public cards, code in the repo, Windows and Linux)

| Card | Harness | From | What it does now |
|---|---|---|---|
| `ff-ftl-repair` | firefox | `ftl_dedup_brand.py`, `ftl_fix_variant_keys.py`, `ftl_graft_missing_messages.py` | collapse doubled brand words, take brand words out of `PLATFORM()` variant keys, graft missing vanilla messages, parse gate (0 Junk); dry run unless `--apply`; line endings kept |
| `ff-manifest-verify` | firefox | `snapshot_manifest_verify.sh` | a tree against sha256 manifests of a snapshot; a manifest line can never point outside the tree |
| `ff-lesson-preflight` | firefox | ERROR_DATABASE, `Lessons.Dual.Track`, `Telemetry.Forensics` | source checks for four failures the 154 build paid for, and the prefs of `telemetry_prefs.yaml` (Glean, Normandy, Merino, crash reports) checked in a user.js, prefs.js or StaticPrefList.yaml |
| `kernel-preflight` | kernel | `Kernel.Lessons` | `.deb` names, patch registry, read-only vault (see `docs/KERNEL-LESSONS.md`) |
| `net-webrtc-diag` | network | `webrtc_diagnostic.py`, `webrtc_wireshark.py` | CPU per browser process role and UDP sockets (psutil, no `pgrep`/`ss`), or a tshark capture summarised |
| `size-dupfuncs` | files | `ast_duplicate_function_scanner.py` | the same function name defined in two files of a folder |

Triage signatures added (the same failure is never diagnosed twice): kernel `fixdep-race`, `deb-double-version`,
`patched-file-skipped`, `lto-needs-clang`; Firefox (Linux set) `xpcom-load-symlink`, `lld-strip-emit-relocs`,
`rust-style-pref-macro`, `js-prefs-missing-member`, `clang21-incomplete-type-trait`, `binding-alias-conflict`,
`out-of-line-return-type`, `setting-group-duplicate`, `about-logo-missing`. Those 154 lessons that the 160 work already
names (atomic float, StaticPrefs member, signature drift, Fluent messages, GPU window null) were not repeated.
The telemetry scanner (`fieldkit telemetry scan`) now also flags the Merino suggest hosts and the remote-settings host.

## Private card (not on GitHub)

`machine-recovery-kit` (devices, Linux only): the VAIO's save-inventory and reinstall-toolbelt scripts, copied to
`toolbox/vaio-recovery-kit/`, card in `local/tools.yaml`. It names this laptop's programs, so it stays private.

## Merged into an existing tool (no second tool)

| Script | Already done by |
|---|---|
| `analysis/scan_coding_agents.py` | `peers-link-agents` (which agents this computer has) |
| `documentation/dual-track/dual_track.py` and its release notes | the `dual-track-doc-generator` project (academic domain) |
| `documentation/update_rules.py`, `update_rules_unmodified.py`, `archive/update_rules_impact.py`, `update_agent_rules_and_claude.py` | `fieldkit rules build` and `rules sync` |
| `Machine.Recovery.Kit` (the lists) | `fieldkit installed` and the installed-programs cards, for what this computer has |

## One-off or dead, not carded

- Edits of one markdown file at a fixed path: `data-transformation/add_layman.py`, `process_lessons.py`,
  `translate_gpu_layman.py`, `documentation/update_all_media_mds.py`, `update_docs_phase2_3.py`, `update_gpu_status.py`,
  `update_gpu_structure.py`, and in the temporary folder `consolidate_docs`, `restructure_readme_712`.
- `infrastructure/setup_antigravity_billing.py`: splits an API key out of a settings file and writes it to `.bashrc`
  (it also prints the key). Done once, and a tool that handles a key in clear is not made; Antigravity has its own
  harness (`antigravity-*`).
- `temporary/compare_will_change`: asks two small local models one Gecko rendering question; the model harness
  (`models-*`, model-eval) is the place for model comparisons.
- `archive/*` (superseded, v1): `append_telemetry_findings.py`, `mass_ingest_concepts.py`,
  `metamaterial_design_system.py`, `update_rules_impact.py`.
- The text and snippet files of the temporary folder (`Snippet_Library`, `Gorilla_AI_Skillset_Index`, `ERROR_DATABASE`,
  journals, READMEs): knowledge, not scripts; the error database became the signatures above.

## Handled by other sessions (not touched here)

`brain-management/*` (Chroma, FTS5, ingest, recall, janitor, scribe, compilers, lawyer variants) belongs to the
database and brain work: `lex.Lawyer`, `Chroma.DB.and.Brain.xml`, `brain`, `Estate.Memory`. `verify_organization.py`,
`migrate_lessons.py`, `generate_brain_concepts.py`, `model_distillation_engine.py` and `llm_singularity_compiler.py`
were left with them.

## From Firefox.154.Documentation.tar (231 entries, 6 names with `?` skipped)

Firefox 154 is superseded (the build is on 160), so only what still helps was taken: the compile and runtime lessons of
`Lessons.Dual.Track` (signatures and preflight above), and `Telemetry.Forensics` (the Merino dossier, the Glean
lobotomy report and the intel master: the pref list, the hosts of the scanner, and the doctrine kept in
`telemetry_prefs.yaml`: stubs and soft gates, never a retry of excision). The 5 MB consolidation ledger, the about-page
logo size fixes (superseded by the 160 branding), the media and GPU records, `Doc.Tooling.Scripts`,
`Guides.And.Workflow` and `Hardware.Diagnostics` are left in the tar.

Also not carded: `Firefox.Scripts.Used.For.Fixes/` `verify_theme_launch.sh` and `ff154.launcher.sh` (one profile and
one binary path of the 154 build; the 160 launcher is the Firefox harness's), `memory_tier_extract.py` and
`memory_db_corruption_audit.py` (they read the brain database, which other sessions own).

## Estate.Memory (G9.19, owner order 2026-12-09)

Seven lesson atoms (brain tooling, agent behaviour, shell traps, system and hardware, provenance) and the Chroma collection
`estate.chroma_db`. They stay on the owner's disk (`FIELDKIT_BRAIN_DIR` or `brain.root` in `fieldkit.local.json`); only the
tool is public.

- `fieldkit brain-lessons find WORDS` is the searchable source: SQLite FTS5 in memory, the cue fields weigh most
  (aliases, symptoms, `when_to_recall`), and the answer is the cue to look and the wrong instinct. `list` and `check`
  (the atom rules of `SCHEMA.md`: both cue fields present, about 500 words) go with it.
- `ingest_lessons.py` is replaced by that tool for everything that needs no vectors. Its Chroma half needs chromadb and
  sentence-transformers: not installed by Fieldkit (see G9.21 below), so meaning search stays the owner's own step.
- Triage signatures: none. A signature needs a failure with a recognisable log line, and none of the seven atoms names
  one (they are habits of work: delete only after verifying the copy, check the premise, a global `sed` matches more
  than meant). They are found by `brain-lessons find` before the work, not by a log after it.
