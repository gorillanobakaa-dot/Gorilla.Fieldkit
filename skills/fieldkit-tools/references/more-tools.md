# More tools (moved from SKILL.md, G19.213)

More tools by job: `fieldkit web browsers` (card web-browsers: every installed browser), `fieldkit web fetch URL` (card web-fetch: a page as text, using Gorilla.Web or an installed browser when HTTP is blocked),
`fieldkit web more CURSOR` (card web-more: next slice of a saved Gorilla.Web page or search), `fieldkit web download URL --output FILE` (card web-download: download a file via Gorilla.Web and print its SHA-256),
`fieldkit web search WORDS` (card web-search: Gorilla.Web or the Gorilla OpenCode engines), `fieldkit web doctor` (card web-doctor: which browsers cannot be driven
and the fix), `fieldkit network` / `fieldkit show` / `fieldkit diagnose` / `fieldkit connect` (cards network, network-show, network-diagnose, network-connect: unified cross-platform Wi-Fi, routing, router, and 100% offline connection diagnostics; see skill fieldkit-network), `fieldkit app NAME` (find and start a program), `fieldkit observe` (open files, ports, processes), `fieldkit free PATH` (a file somebody left open never stops the work: closes only its window, never one with unsaved text; `free list`),
`fieldkit rules` (the core rules as data, linted), `fieldkit review` (the owner's one review of parked ideas and
inbox items), `fieldkit onestart` (card onestart: every owner-only action a job may need, checked and asked once before the job starts), `fieldkit cmd check TEXT|--file F` (card cmd: before you give anyone a command, a sudoers line or a brief, check that every fieldkit verb exists; exit 3 names the closest real command).
fieldkit appcapture start|show|stop|recycle|status APP   capture a desktop app's real requests (tokens redacted) before writing any client code; fieldkit modelcatalog verify checks a client's model ids/UA against the backend's real reply (docs/APP-TRAFFIC-FIRST.md)
`fieldkit economy check|apply [AGENT|--all]` (card economy): deterministic agent economy enforcer (policy, check, apply).
`fieldkit agents ask --to AGENT BRIEF` (card agents): two-way agent bridge in Economy mode (local, cable, SSH).


## From the SECOND.BRAIN scripts and lessons (G9.15)

`fieldkit ff-ftl-repair gate|dedup-brand|variant-keys|graft TREE [--apply]` (card ff-ftl-repair: Fluent files a brand rename damaged; run `gate` after any .ftl edit), `fieldkit ff-manifest-verify SNAPSHOT TREE` (card ff-manifest-verify: a tree against sha256 manifests), `fieldkit ff-lesson-preflight tree TREE | prefs FILE` (card ff-lesson-preflight: the 154 build's failures and the telemetry-off prefs), `fieldkit kernel-preflight --script BUILD.sh --version X.Y.Z` (card kernel-preflight: .deb names, patch registry, read-only vault; lessons in docs/KERNEL-LESSONS.md), `fieldkit net-webrtc-diag monitor|packets` (card net-webrtc-diag), `fieldkit size-dupfuncs FOLDER` (one function name in two files); also `fieldkit uk-data`, `fieldkit brain`, `fieldkit brain-lessons` (references/second-brain.md).

## Scripts that did the same job with other values, as one tool (G9.3)

`fieldkit kerneltweak list | config TREE | install-files TREE --preview|--apply|--undo|--verify` (card kerneltweak):
the debian-kernel injector's 249 `.config` flags and the installer's 12 patched files as data, on any kernel source tree,
Windows or Linux; an old card id (`tb-debian-kernel-kernel-config-injector`) does what its script did, and the scripts
that do more (namer, make_patches, self-test) still run themselves. `fieldkit firefox oneshot capture | list | ID
--preview|--apply|--undo|--verify` (card firefox-oneshot): the one-shot Firefox source patches read without running
them; each one that only replaces text becomes data (private, in local/firefox/oneshot.yaml) and `--verify` says
whether the fix is still in the tree. Windows tweaks: `fieldkit wintweak` (skill fieldkit-win11).

