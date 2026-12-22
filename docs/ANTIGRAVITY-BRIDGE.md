# Antigravity bridge

> Before you build or change a hook, loop, guard, check, CI step or a port here: `fk dont` (what NOT to build and
> what works instead, measured; `fieldkit/method/dont.yaml`). A roadblock you find becomes a row there the same day.

## In plain words
Fieldkit can now list, message and follow Antigravity coding sessions on this computer, and an Antigravity session can
join Zero's net as a station, like a Claude session. Whatever an Antigravity session says comes back wrapped as
"untrusted data": it is read, never obeyed. The bridge opens no new port.

## For developers
- `fieldkit antigravity sessions [--source all|desktop|cli] [--device DEV]`: names of `~/.gemini/antigravity{,-cli}/conversations/*.db` (databases are never opened). `--device` asks the other computer through the link's fixed `antigravity-sessions` probe (`sessions` remains OpenCode's probe).
- `fieldkit antigravity send --prompt T [--device DEV] [--station NAME | --conversation ID | --continue]`:
  - Local (`--conversation ID` / `--continue`): runs `agy --print --output-format json`; stdout comes back inside `<untrusted-data source="antigravity:ID">`, a closing tag inside is defused.
  - Station (`--station NAME [--device DEV]`): delivers via `fieldkit zero send` / cable to `antigravity:NAME` (locally or on `DEV`) and returns a fenced confirmation.
  - Remote CLI (`--device DEV [--conversation ID | --continue]`): sends the signed cable verb `antigravity-send` (cable-only, gated by `link.yaml` `allow_start` containing `agy` or `antigravity`), runs `agy` on the peer, and returns the fenced stdout reply.
- `fieldkit antigravity listen --as NAME [--since OFF] [--seconds S] [--follow]`: runs the session's ear (`link_relay` ear mode as `antigravity:NAME@MACHINE`) as one quiet background command (`0` tokens while idle); wakes on Zero/cable traffic for `antigravity:NAME` or general cable notes, prints each message fenced, and shows the one-line reply command (`fieldkit zero send --as antigravity:NAME ...` or `fieldkit peers link send ...`).
- `stream`: `agy --print` stream-json; each line out is `{"untrusted": true, "source": ..., "line": ...}`.
- `station NAME`: `fieldkit zero checkin --as antigravity:NAME`. Roll call, orders and reports use the same net verbs as for `claude:` and `opencode:` stations (Antigravity pulls: its GEMINI.md rule runs `fieldkit net checkin`).
- GUI hooks: `fieldkit/autopilot/room.py` normalizes Antigravity `UserPromptSubmit` / `PreToolUse` stdin JSON (including `conversation_id`, `workspace_roots`, `user_prompt`), checks the session in as `antigravity:<id>@<host>`, and provides a project-level hooks.json status/install helper (`antigravity_doctor` / `antigravity_install` and `python -m fieldkit.autopilot.room antigravity-hooks`). `fieldkit/zero/channels.py` reports active Antigravity ear and hook channels instead of blind pull-only.
- Security: nothing listens. The cable relay (47077) is the existing link listener with Fieldkit's pairing key and HMAC; the crate's own key file and :47078 orchestrator are not used. `check_bind` (and `fieldkit antigravity bind-check ADDR`) allows loopback and 10.77.0.0/24 only; tests prove 0.0.0.0, ::, LAN and public addresses are refused.
- Rust: the verbs `sessions`, `send`, `stream`, `bind-check` (without `--device` or `--station`) run in `rust/agy-tools/src/bridge.rs` (std only, about 5 ms start, waits for agy so no zombie; unit tests in `cargo test`, built by `fieldkit emerge run agy-tools`). Python (`bridge.py`) is the fallback when the binary is not built, and owns `station`, `listen`, and all `--device` / `--station` calls.
- Not ported: `orchestrator.rs` (2551 lines, own listener, own HMAC). Follow-up brief `state/briefs/antigravity-orchestrator-port.md` (not in git).

## Gorilla.Opencode
Opencode already has stations: `fieldkit zero send --as opencode:NAME --to antigravity:NAME@host "TEXT"` rides the net
log and the cable; the Antigravity side reads it with `fieldkit net checkin` (pull). Direct push to an Antigravity
session needs `agy` on the Opencode machine: Opencode runs `fieldkit antigravity send` as a tool call. No Opencode code
change is needed for that; a native `/antigravity` command is the follow-up in the brief above.

## Session length: Antigravity compacts itself (`start-session` & hooks)
- **One rule for every agent (`fieldkit/tokens/surfaces.yaml`, `rotate.py`):** WARN at 60% and ROTATE at 75% of the model's real window (1M for Gemini, 200k for a Claude model). Antigravity compacts its own conversation, so context alone is never ROTATE: no lock, no successor. Set your own lines in `fieldkit.local.json` under `rotate.antigravity`.
- **Deterministic Hooks (`fieldkit/antigravity/hooks.py`):** `fieldkit rules install` installs `PreToolUse`, `PreInvocation`, `PostInvocation`, and `Stop` into the global Antigravity `hooks.json` using `windowless(python)` on Windows.
  - Over 60% of the window: a one-time `session rotation: WARN` notice; every tool stays allowed.
  - The lock below applies only to an application whose `compacts` is `false`: `PreToolUse` returns `decision: "deny"` (never `force_ask`) for non-handover tools while allowing `git status/diff/add/commit`, `fieldkit antigravity start-session`, and MCP `antigravity_start_session`. An `agy` terminal session is denied nothing until its successor has written its first record.
  - After successor verification: writes `state/rotate/rotated/<old_id>.json`, causing `PostInvocation` to return `{"terminationBehavior": "terminate"}` immediately at 0 extra tokens. The message that names the successor is given once; a retry within a minute gets only the stop.
- **Successor Spawn (`fieldkit antigravity start-session` / MCP `antigravity_start_session`):**
  - IDE surface: strictly validates `ANTIGRAVITY_LS_ADDRESS` on loopback (`127.0.0.1` / `::1`), calls `ConversationService/CreateConversation` with `model` (`gemini-4-neon-medium` or `gemini-4-carbon-medium`) and `/goal` prompt, pins the new session at the top of the left sidebar via `UpdateConversation`, verifies `GetConversation`, and pre-writes Economy Mode (`cap = 0`) in `state/mode/<new_id>.json`.
  - CLI fallback: launches a visible `agy` tab/window (`--mode auto --dangerously-skip-permissions --model <model> --effort medium -i "/goal ..."`).
  - Multi-rotation chains automatically inherit `job_id` and the original SHA-256 plan snapshot across unlimited rotations.
