# Fieldkit documentation, two tracks per group

Every group of `fieldkit/` modules is documented twice by the workflow Gorilla.Documentation.IBM.Style (`fieldkit docs`): a **layman** track for someone who has never opened a terminal, and a **developer** track for someone who will audit or change the code. Neither is a summary of the other.

This page is written by `fieldkit docs index`; do not edit it by hand. The quality score is dual_track.py's own score out of 100 (structure and evidence, not prose quality). The Gorilla check is `fieldkit docs check`: PASS means every section, step, comparison, command, number and privacy rule held. Stale means a source file changed after the last render.

| Group | What it covers | Layman | Developer | Score (layman / developer) | Gorilla check | Last render | State |
|---|---|---|---|---|---|---|---|
| `economy` | Deterministic agent economy enforcer - policy, check, apply, startup diet, restore and guard | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `agents` | Two-way agent bridge in Economy mode - ask, doctor, SSH fallback | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `network` | One human network command on Windows, Linux and macOS - Wi-Fi radios, scan, saved profiles, connect, offline diagnose from the OS logs, routes, router and LAN, with aliases and examples | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `autopilot` | Unattended work - the hard lines no session crosses, the runbook runner, the owner's inbox and one-command publish | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `emerge` | Compile jobs like Portage - a recipe per product, content-addressed stages, offload to the other machine, a model only when a stage fails | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `github-setup` | Guided, verified GitHub setup - profiles, plain-words explanations, plan, apply with consent, check for known mistakes, undo | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `repair` | Small repair and check tools ported from Kiro - cp1252, missing imports, conflict markers, brace parity, ps1 syntax, guarded stop, worktrees, Board rows, Mach-O, TPFan ini | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `pycache` | Python compiled once on the hot path - stale and missing bytecode, the .pth that keeps writing on, warm, import cost cold vs warm, profile, worktree comparison | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `hog` | The resource watchdog - memory hogs, leaks, idle local models, orphaned runners, pinned CPU, heat and disk, checked every 5 minutes | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `observe` | See inside the machine, the same on Linux, Windows and macOS - who holds a file or a port, a process in full, folder changes, what a process opens, its usage over time, system events | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `lifecycle` | Zero friction - everything that can wait on the owner's click found on every machine, side jobs started headless instead of as session cards, and finished or idle sessions listed with the RAM they hold for archiving | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `zero` | The agent net, the military way - Zero (net control) established with a fencing epoch, a 2IC, check-ins on a lease, roll calls with a fixed sitrep, clocks, an append-only net log | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `scratch` | The scratch root - marked job folders for test copies and transfers, deleted directly and only when yours or stale, and the owner's Defender exclusion | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `tokens` | What AI coding sessions cost and where their tokens went, and session rotation - monster sessions handed over to fresh ones | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `antigravity` | Antigravity - agent config checks (hooks, MCP doors, plugins, workflow migration) run by the Rust agy-tools binary built from source, and the session bridge (list, send, stream, a station on Zero's net; loopback and cable only) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `skills` | Agent Skills - every agentskills.io rule checked, network doors in adopted skills, the same skills installed on every machine, and the adopted Anthropic skills' scripts as commands | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `terminal` | A terminal window opened in front of a person, with the command ready | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `teach` | A teaching log from a session transcript (what was run, in order, with what came back) | [layman](teach/teach_layman.md) | [developer](teach/teach_developer.md) | 97 / 89 | PASS | 2026-10-14 | **stale** |
| `sitrep` | A situation report a reader can take in a few seconds at a time (ADHD, dyslexia, autism) | [layman](sitrep/sitrep_layman.md) | [developer](sitrep/sitrep_developer.md) | 97 / 95 | PASS | 2026-10-14 | **stale** |
| `watchdog` | The online watchdog (rejoin the wifi by itself, or say so out loud) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `wifi` | Why the wifi is slow, answered from the hardware (card bands, streams, channels) | [layman](wifi/wifi_layman.md) | [developer](wifi/wifi_developer.md) | 98 / 90 | PASS | 2026-10-13 | **stale** |
| `net` | Which interface carries your traffic, what kind of line it is, and what antenna the cellular bands need | [layman](net/net_layman.md) | [developer](net/net_developer.md) | 98 / 90 | PASS | 2026-10-13 | **stale** |
| `shot` | Reading numbers off a screenshot and reasoning about which layer is limiting; cropping, enlarging and comparing screenshots and measuring their text | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `image` | Pictures offline - compress and convert with the real codecs, measured quality, comparing, reading the text in them and finding personal text before publishing | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `voice` | A voice worth listening to, on Linux (piper, speech-dispatcher, the loudness chain) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `agent-door` | The agent door (command line, agent interface, MCP server) | [layman](agent-door/agent-door_layman.md) | [developer](agent-door/agent-door_developer.md) | 97 / 91 | PASS | 2026-10-02 | **stale** |
| `core` | The core engine (pipelines, next, privacy, settings, snapshots) | [layman](core/core_layman.md) | [developer](core/core_developer.md) | 98 / 91 | PASS | 2026-10-02 | **stale** |
| `tool-collection` | The tool desk (registry, cards, readiness, gather, harvest) | [layman](tool-collection/tool-collection_layman.md) | [developer](tool-collection/tool-collection_developer.md) | 98 / 92 | PASS | 2026-10-02 | **stale** |
| `office` | Office documents (read, create, check, scrub, deliver) | [layman](office/office_layman.md) | [developer](office/office_developer.md) | 98 / 91 | PASS | 2026-10-02 | **stale** |
| `builds-releases-thermal` | Builds, release checks and the thermal governor | [layman](builds-releases-thermal/builds-releases-thermal_layman.md) | [developer](builds-releases-thermal/builds-releases-thermal_developer.md) | 96 / 96 | PASS | 2026-10-02 | **stale** |
| `exam` | The exam (small models with and without the kit) | [layman](exam/exam_layman.md) | [developer](exam/exam_developer.md) | 97 / 88 | PASS | 2026-10-02 | **stale** |
| `port-engine` | The Firefox port engine (build harness tasks and decisions) | [layman](port-engine/port-engine_layman.md) | [developer](port-engine/port-engine_developer.md) | 98 / 92 | PASS | 2026-10-02 | **stale** |
| `verify-and-build` | Verify the ported tree, repair it and run the build | [layman](verify-and-build/verify-and-build_layman.md) | [developer](verify-and-build/verify-and-build_developer.md) | 97 / 92 | PASS | 2026-10-02 | **stale** |
| `install-and-proof` | Install the built browser and prove it | [layman](install-and-proof/install-and-proof_layman.md) | [developer](install-and-proof/install-and-proof_developer.md) | 98 / 91 | PASS | 2026-10-02 | **stale** |
| `audio` | The Linux sound chain, read-only (each stage, what is done twice, the exact fix) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `career` | A CV and a UK job hunt for one candidate (fixed rules, verified facts only, never submits) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `academic` | Academic work for students in seven countries (the dates asked, references, style, language, words, plagiarism pre-check, the next step) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `laptop` | A laptop's everyday repairs: the processor locked slow, voice alerts when an AI needs you, low sound, the volume, the NVIDIA panel, the wallpaper, identical AI rule files | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `hdmi` | The HDMI Harness for an agent: read-only checks, and connect the TV with the GPU-driver repair, elevated and waited for | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `win11` | The Windows 11 tweaks framework, driven safely: modules, fit to this PC, the maker's buttons, elevated runs | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `app` | Find and start any program by name on Windows, Linux and macOS: every match, how it was found, started detached and verified | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `peers` | Messages between AI sessions on this computer, in Gorilla OpenCode's protocol: list, send, wait | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `mandate` | A project mandate: the owner's one approval for a whole project, valid and checkable on both computers | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `evidence` | Research evidence that can be checked later: pages kept by hash, every claim of a run against its page | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `web` | Web pages through a real headless browser when the plain HTTP reader is blocked or gets nothing | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `methods` | How the work gets done, as tools (wait, mutate, regress, drift, mcp-probe, survey, i18n, ship, handover) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `mcp-remote` | One-shot remote HTTP/SSE MCP client - inspect server tools, preview with --dry-run, or run one tool call without installing the server permanently | [layman](mcp-remote/mcp-remote_layman.md) | [developer](mcp-remote/mcp-remote_developer.md) | 94 / 88 | PASS | 2026-12-04 | fresh |
| `icons` | Sharp desktop icons on any computer (IconKit: the icon cache, .ico frames and checks, crisp recoloured icons) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `gtktheme` | A GTK theme that holds when a window loses focus, and a theme fix that actually shows on screen | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `leftovers` | What removed packages, other desktops and virtual machines left behind on a Linux desktop, found and cleaned without touching the running session | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `firmware` | Does every device plugged into a Linux machine have the firmware its driver needs (built-in drivers included) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `mac` | Reach an old Mac on the local network over SSH: find it when its address changes, check it, run things on it | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `macair` | Gorilla for the MacBook Air (old Intel Macs, macOS 10.13): the Mac decisions checked in the source, the 11-inch layout budget, the published patch series, install and measured verification on the Mac | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `firefox` | The one Firefox cookbook (Linux .deb, Windows, macOS 10.13): status, next step, release chain, handover package, lessons as rules | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `cookbook` | The project registry (projects/<id>/project.yaml) and the deterministic brief loaded at session start by cwd: load, list, show, check | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `netbench` | Network benches B1-B5 (bytes, load time, throughput, HTTP/3 buffers, RAM, keepalive) through an emulated link, local servers only | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `decision-briefs` | Decision briefs, never a bare question (what is affected, every option, its cost, the recorded answer) | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `migration-control` | Migration control (intent ledger, stages and gates, SITREP, drift guard) for porting to a new Firefox | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `leakgate` | Leakgate, the fail-closed leak and telemetry release gate | [layman](leakgate/leakgate_layman.md) | [developer](leakgate/leakgate_developer.md) | 97 / 90 | PASS | 2026-10-02 | **stale** |
| `visual` | Visual quality, crisp icons and aligned pages of the built browser | not rendered | not rendered | - | FAIL (2) | - | **never rendered** |
| `documentation` | Gorilla.Documentation.IBM.Style, the documentation workflow itself | [layman](documentation/documentation_layman.md) | [developer](documentation/documentation_developer.md) | 97 / 91 | PASS | 2026-10-04 | **stale** |

Coverage: every `.py` file under `fieldkit/` belongs to exactly one group.

Groups are defined in [`docs/groups.yaml`](../groups.yaml). Numbers in these documents come from [`MEASUREMENTS.md`](MEASUREMENTS.md) or from the source; anything else is written as "not measured".
