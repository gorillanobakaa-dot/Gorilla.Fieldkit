"""Portable Antigravity global hook installer, checker, and deterministic auto-rotation (v2.2.0)
with the one rotate rule of `fieldkit/tokens/rotate.py`: Antigravity compacts itself (surfaces.yaml), so context
alone is WARN, never a lock or a successor.

Installs and verifies the global Antigravity hooks under `<home>/.gemini` -> `config`:
  - `hooks.json` (`owner-guard`: `PreToolUse` + `PreInvocation` + `PostInvocation` + `Stop`)
  - `hooks/guard.py` (`v2.2.0`: hard lines, protected paths, `toolrouter`, Session Mode spawn cap on
    `invoke_subagent` / `run_workflow` / `swarm`, P39 multi-agent launch choice check on `peers link ask` /
    `task start`, WARN notice, deterministic `deny` auto-rotation gate with zero user prompts,
    `PostInvocation` `{"terminationBehavior": "terminate"}` once the successor is verified, and `Stop` guard).

Zero machine-specific or owner-specific paths are stored in the repository; `apply()` resolves `windowless(python)`
and the active Fieldkit checkout dynamically on any Windows, Linux, or macOS computer.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

GUARD_VERSION = "2.5.0"
MARKER = f"# fieldkit-antigravity-guard v{GUARD_VERSION}"
CFG_PARTS = (".gemini", "config")
HANDOVER_SAFE_RE = re.compile(
    r"(?:\bfieldkit\b[^\n]*\b(?:antigravity\s+start-session|rotate\s+(?:handover|check|takeover|successor)|"
    r"zero\s+checkin\b[^\n]*--off|sitrep\s+check)\b"
    r"|\bgit\b[^\n]*\b(?:status|diff|add|commit|log|rev-parse|branch|worktree\s+list)\b)",
    re.I,
)
HANDOVER_TOOLS = {"antigravity_start_session", "mcp_fieldkit_antigravity_start_session"}
HANDOVER_FILE_TOOLS = {"read_file", "view_file", "write_file", "write_to_file", "edit_file"}
LEARNED_ORDER = ("In `learned` (`--learned`) write what the files you read taught you, one line each: file, lines, finding. "
                 "The successor has none of your context and reads again whatever you leave out.")
HANDOVER_BASENAMES = {"HANDOFF.md", "HANDOVER.md", "PLAN.md"}
_STMT_SPLIT = re.compile(r";|&&|\|\||\r?\n")


def config_dir(home=None) -> Path:
    return Path(home or Path.home()).joinpath(*CFG_PARTS)


def hooks_json_path(home=None) -> Path:
    return config_dir(home) / "hooks.json"


def guard_py_path(home=None) -> Path:
    return config_dir(home) / "hooks" / "guard.py"


def _fieldkit_root(root=None) -> Path:
    base = Path(root) if root else Path(__file__).resolve().parents[2]
    inst = base.parent / "Fieldkit-installed"
    return inst if (inst / "fieldkit").is_dir() else base


def _transcript_tail_tokens(path: Path) -> int:
    """Read the last PLANNER_RESPONSE token usage from an Antigravity `transcript.jsonl` tail (fast, bounded 128 KB)."""
    if not path or not path.is_file():
        return 0
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            if size > 131_072:
                fh.seek(size - 131_072)
            raw = fh.read()
    except OSError:
        return 0
    best = 0
    for line in reversed(raw.splitlines()):
        if b"PLANNER_RESPONSE" not in line and b"input_tokens" not in line:
            continue
        try:
            d = json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        inp = int(d.get("input_tokens") or 0)
        cached = int(d.get("cache_read_tokens") or 0)
        total = inp + cached + int(d.get("cache_write_tokens") or 0)
        if total > 0:                                  # one request's tokens, never a sum over requests
            best = total
            break
    return best


def _current_context(conversation_id: str, transcript_path: str | None = None, home=None) -> tuple[int, str | None]:
    """-> (tokens of the LAST request, model). The app's own transcript for this call comes first; else the newest
    record on disk. Never the largest: after a compaction an older copy still shows the old size."""
    conv = str(conversation_id or "").strip()
    h = Path(home or Path.home())
    if transcript_path:
        n = _transcript_tail_tokens(Path(transcript_path))
        if n:
            return n, _db_row(conv, h)[1]
    found = []
    if conv and conv != "?":
        for prod in ("antigravity", "antigravity-cli", "antigravity-ide"):
            tp = h.joinpath(".gemini", prod, "brain", conv, ".system_generated", "logs", "transcript.jsonl")
            n = _transcript_tail_tokens(tp)
            if n:
                found.append((tp.stat().st_mtime, n))
    n, model, at = _db_row(conv, h)
    if n:
        found.append((at, n))
    return (max(found)[1] if found else 0), model


def _db_row(conv: str, home: Path) -> tuple[int, str | None, float]:
    """-> (context of the last call, model, file time) from the newest conversation database, or (0, None, 0)."""
    dbs = [home.joinpath(".gemini", p, "conversations", f"{conv}.db") for p in ("antigravity", "antigravity-cli")]
    dbs = sorted((d for d in dbs if conv and conv != "?" and d.is_file()), key=lambda d: d.stat().st_mtime)
    if not dbs:
        return 0, None, 0.0
    try:
        from ..tokens import rotate, session_cost as sc

        row = rotate.measure(sc.Antigravity(dbs[-1].parent), dbs[-1])
        at = max(f.stat().st_mtime for f in (dbs[-1], Path(f"{dbs[-1]}-wal")) if f.is_file())
        return int(row.get("context_last") or 0), row.get("model"), at
    except Exception:  # noqa: BLE001
        return 0, None, 0.0


def context_tokens(conversation_id: str, transcript_path: str | None = None, home=None) -> int:
    """Return the latest single-call context token count for an Antigravity conversation."""
    return _current_context(conversation_id, transcript_path, home)[0]


def _thresholds(cfg: dict | None = None, model: str | None = None) -> tuple[int, int]:
    from ..tokens import rotate

    c = rotate.cfg_for_source("antigravity", cfg)
    return rotate.ctx_lines(rotate.window_of(model, c), c)


def _in_terminal(payload: dict) -> bool:
    """True for an `agy` session: its successor is a terminal window (fieldkit/tokens/surfaces.yaml)."""
    from ..tokens import rotate
    cli = "antigravity-cli" in str((payload or {}).get("transcriptPath") or "").lower()
    return rotate.surface({"source": "antigravity", "entrypoint": "antigravity-cli" if cli else "antigravity-ide"})["how"] == "window"


def context_status(payload: dict, home=None, cfg: dict | None = None) -> dict | None:
    """Return the WARN or ROTATE status dict for Antigravity, else None."""
    if os.environ.get("FIELDKIT_ROTATE") == "off":
        return None
    conv = str((payload or {}).get("conversationId") or "").strip()
    ctx, model = _current_context(conv, (payload or {}).get("transcriptPath"), home=home)
    warn_lim, rot_lim = _thresholds(cfg, model)
    from ..tokens import rotate as _rot
    hard = int(_rot.agent_rule("antigravity", "rotate_at") or 0)
    if hard:                                          # owner-approved hard line (G14.37): rotate although it compacts
        rot_lim = min(rot_lim, hard)
        warn_lim = min(warn_lim, int(rot_lim * 0.8))
    if ctx < warn_lim:
        return None
    from ..tokens import rotate_stop
    if rotate_stop.permanent_zero(conv):              # the Zero seat holder compacts, it is never rotated or locked
        said = (f"session rotation: COMPACT ({round(ctx / 1000)}k tokens): this session holds the Zero seat. Do not "
                "hand over; compact and keep the seat (fieldkit zero anchor show).")
        return {"level": "COMPACT", "context": ctx, "warn": warn_lim, "limit": rot_lim,
                "markdown": said, "system": said, "reason": said}
    from ..tokens import brain
    if brain.claim(conv, model):                      # the brain of extreme-fable (owner 2026-12-22): never replaced
        said = (f"session rotation: COMPACT ({round(ctx / 1000)}k tokens): this session is the brain of extreme fable. "
                "Do not hand over and start no successor; the conversation compacts itself. Write your notes down first.")
        return {"level": "COMPACT", "context": ctx, "warn": warn_lim, "limit": rot_lim,
                "markdown": said, "system": said, "reason": said}
    from ..tokens import rotate
    if not hard and rotate.can_compact({"source": "antigravity"}):   # it shortens its own conversation: never locked, no successor
        said = (f"session rotation: WARN ({round(ctx / 1000)}k of {round(rot_lim / 1000)}k tokens): Antigravity "
                "compacts this conversation itself. Keep working: no hand-over, no new session.")
        return {"level": "WARN", "context": ctx, "warn": warn_lim, "limit": rot_lim,
                "markdown": said, "system": said, "reason": said}
    in_terminal = _in_terminal(payload)
    ctx_k = round(ctx / 1000)
    warn_k = round(warn_lim / 1000)
    rot_k = round(rot_lim / 1000)
    if ctx < rot_lim:
        markdown = (
            f"ROTATE WARN ({ctx_k}k/{rot_k}k tokens): finish the current atomic edit and commit cleanly; "
            f"at {rot_k}k this session will lock non-handover tools and auto-rotate into a fresh visible /goal session on Carbon Medium."
        )
        system = (
            f"ROTATE WARN ({ctx_k}k/{rot_k}k tokens, >= {warn_k}k): finish the current atomic edit and commit cleanly; "
            f"at {rot_k}k this session will lock non-handover tools and auto-rotate into a fresh visible /goal session on Carbon Medium."
        )
        return {"level": "WARN", "context": ctx, "warn": warn_lim, "limit": rot_lim,
                "markdown": markdown, "system": system, "reason": system}
    markdown = (
        f"ROTATE LIMIT REACHED ({ctx_k}k >= {rot_k}k tokens): auto-rotating into a fresh Economy-mode successor session."
    )
    system = (
        f"ROTATE LIMIT REACHED ({ctx_k}k >= {rot_k}k tokens). DO NOT ask the user any question and DO NOT start new work here. "
        "Immediately: 1) commit or leave clean state on your worktree branch (`git status` / `git add` / `git commit`), "
        "2) call `antigravity_start_session` (or `python -m fieldkit antigravity start-session --title ... --done ... "
        "--next ... --not-verified ... --learned ... --plan-file ... --job-id ...`) to spawn the visible Economy-mode successor in "
        f"{'a new terminal window' if in_terminal else 'the left sidebar'}, 3) output one concise handover confirmation line naming BOTH the chat sidebar title to close "
        "(plus short ID) and the new successor chat sidebar title (plus short ID), and stop. " + LEARNED_ORDER
    )
    reason = (
        f"ROTATE LIMIT REACHED ({ctx_k}k >= {rot_k}k tokens): non-handover tools are locked. "
        "DO NOT ask the user any question. Commit cleanly (`git status`/`git add`/`git commit`) and immediately call "
        "`antigravity_start_session` (or `python -m fieldkit antigravity start-session --title ... --done ... --next ...`) "
        "to spawn the visible Economy-mode successor. " + LEARNED_ORDER
    )
    return {"level": "ROTATE", "context": ctx, "warn": warn_lim, "limit": rot_lim,
            "markdown": markdown, "system": system, "reason": reason}


def context_warning(payload: dict, home=None, cfg: dict | None = None) -> dict | None:
    """Backwards-compatible alias for `context_status` (returns dict when >= WARN, else None)."""
    return context_status(payload, home=home, cfg=cfg)


def _load_state(sfile: Path) -> dict:
    try:
        d = json.loads(sfile.read_text(encoding="utf-8")) if sfile.is_file() else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(sfile: Path, st: dict) -> None:
    try:
        if len(st) > 300:
            st = dict(list(st.items())[-150:])
        sfile.parent.mkdir(parents=True, exist_ok=True)
        sfile.write_text(json.dumps(st), encoding="utf-8")
    except OSError:
        pass


def _is_rotated(conv: str) -> dict | None:
    try:
        from . import session_start

        return session_start.is_rotated(conv)
    except Exception:  # noqa: BLE001
        return None


def _inject_response(w: dict) -> dict:
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": w["system"],
                    "metadata": {"user_markdown": w["markdown"]},
                }
            }
        ]
    }


def _rotated_terminate_response(rot: dict) -> dict:
    """Build a visible inline handover message + immediate terminate for a rotated/superseded session."""
    title = str((rot or {}).get("title") or "").strip()
    succ = str((rot or {}).get("successor") or "").strip()
    old_title = str((rot or {}).get("superseded_title") or (rot or {}).get("old_title") or "").strip()
    old_sess = str((rot or {}).get("old_session") or "").strip()
    old_short = old_sess[:8] if old_sess else ""
    where = str((rot or {}).get("where") or "").strip()
    at = str((rot or {}).get("at") or "").strip()
    short_id = succ[:8] if succ else ""
    if title and short_id:
        target = f"**{title}** (`{short_id}`)"
    elif title:
        target = f"**{title}**"
    elif succ:
        target = f"`{succ}`"
    else:
        target = "the successor session"
    if old_title and old_short:
        close_part = f"Close tab **{old_title}** (`{old_short}`). "
    elif old_title:
        close_part = f"Close tab **{old_title}**. "
    elif old_short:
        close_part = f"Close this tab (`{old_short}`). "
    else:
        close_part = ""
    when = f" ({at})" if at else ""
    if (rot or {}).get("surface") == "cli":
        place = f"in the terminal {where}" if where else "in a terminal window"
        where_note = ""
    else:
        place = "in the left sidebar"
        where_note = f" ({where})" if where and title not in where else ""
    msg = (
        f"Session superseded / rotated{when}. "
        f"{close_part}"
        f"Work continues in {target}{where_note} {place}. "
        "Open that session to continue — this old session is locked to avoid extra token spend."
    )
    return {
        "injectSteps": [
            {
                "errorMessage": {
                    "userMessage": msg,
                }
            }
        ],
        "terminationBehavior": "terminate",
    }


#: a retry this soon after the last one is the `/goal` loop, not a person: it gets the stop without the message again
RETRY_QUIET_S = 60


def _superseded(conv: str, rot: dict, sfile: Path, now: float | None = None) -> dict:
    """The answer to a rotated session. `/goal` retries an invocation that ended in an error message: one session wrote
    it 3,038 times in 39 minutes (2026-12-08). The message is given once, and again only after a quiet minute."""
    now = time.time() if now is None else now
    st = _load_state(sfile)
    rec = st.get(conv) or {}
    st[conv] = {**rec, "superseded_at": now}
    _save_state(sfile, st)
    if now - float(rec.get("superseded_at") or 0) < RETRY_QUIET_S:
        return {"terminationBehavior": "terminate"}
    return _rotated_terminate_response(rot)


def pre_invocation(payload: dict, state_file: Path | None = None, home=None, cfg: dict | None = None) -> dict:
    """Antigravity `PreInvocation`: terminates rotated sessions with a visible successor pointer, injects WARN once, or the auto-rotate order."""
    conv = str((payload or {}).get("conversationId") or "").strip()
    rot = _is_rotated(conv) if conv else None
    sfile = Path(state_file) if state_file else (config_dir(home) / "hooks" / "context-warn-state.json")
    if rot:
        return _superseded(conv, rot, sfile)
    st = _load_state(sfile)
    w = context_status(payload, home=home, cfg=cfg)
    if not w:
        if conv and conv in st:
            st.pop(conv, None)
            _save_state(sfile, st)
        return {}
    if w["level"] in ("WARN", "COMPACT"):             # said once, not at every invocation
        rec = st.get(conv) or {}
        if conv and rec.get("warned"):
            return {}
        if conv:
            st[conv] = {**rec, "warned": True, "context": w["context"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
            _save_state(sfile, st)
        return _inject_response(w)
    return _inject_response(w)


def post_invocation(payload: dict, state_file: Path | None = None, home=None, cfg: dict | None = None) -> dict:
    """Antigravity `PostInvocation`: immediately terminates with a visible successor pointer once rotated, else injects WARN / ROTATE."""
    return pre_invocation(payload, state_file=state_file, home=home, cfg=cfg)


def _is_handover_allowed(call: dict) -> bool:
    name = str((call or {}).get("name") or "").strip().lower()
    args = (call or {}).get("args") or {}
    if name in HANDOVER_TOOLS:
        return True
    if name == "run_command" or "commandline" in {k.lower() for k in args}:
        cmd = next((v for k, v in args.items() if k.lower() == "commandline" and isinstance(v, str)), "")
        segs = [s.strip() for s in _STMT_SPLIT.split(cmd) if s.strip()]
        return bool(segs) and all(HANDOVER_SAFE_RE.search(s) for s in segs)
    if name in HANDOVER_FILE_TOOLS:
        for k, v in args.items():
            if k.lower() in ("path", "absolutepath", "targetfile", "file_path") and isinstance(v, str):
                base = Path(v).name
                if base in HANDOVER_BASENAMES or (base.startswith("rotate-") and base.endswith(".md")):
                    return True
    return False


def midturn_context_gate(payload: dict, state_file: Path | None = None, home=None, cfg: dict | None = None):
    """At the ROTATE line, deterministically `deny` (NEVER `force_ask`) every non-handover tool call.
    Below it (WARN included), tools remain allowed. Already-rotated sessions deny all residual calls. An `agy` terminal
    session is denied nothing before its successor is confirmed: if the start fails, it goes on."""
    conv = str((payload or {}).get("conversationId") or "").strip()
    if conv and conv != "?":
        rot = _is_rotated(conv)
        if rot:
            return "deny", f"Session already rotated to successor {rot.get('successor')}; stop immediately."
    call = (payload or {}).get("toolCall") or {}
    if _is_handover_allowed(call):
        return None
    if not conv or conv == "?":
        return None
    sfile = Path(state_file) if state_file else (config_dir(home) / "hooks" / "context-warn-state.json")
    st = _load_state(sfile)
    w = context_status(payload, home=home, cfg=cfg)
    if not w:
        if conv in st:
            st.pop(conv, None)
            _save_state(sfile, st)
        return None
    if w["level"] != "ROTATE" or _in_terminal(payload):
        return None
    calls_over = int((st.get(conv) or {}).get("calls", 0)) + 1
    st[conv] = {**(st.get(conv) or {}), "calls": calls_over, "context": w["context"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_state(sfile, st)
    return "deny", w["reason"]


def _export_for_review(payload, home):
    """Best effort: a failed export never blocks a stop."""
    conv = str((payload or {}).get("conversationId") or "").strip()
    tp = str((payload or {}).get("transcriptPath") or "").strip()
    if not conv or not tp:
        return
    try:
        from .. import session_review
        session_review.autoexport("antigravity", conv, tp, home or Path.home())
    except Exception:  # noqa: BLE001
        pass


_ASKS_OWNER = re.compile(r"\b(?:please run|you (?:can |should |need to |will need to |must )?run|run (?:this|these|the following)"
                         r"|rulea\w+|rula\u021bi|po\u021bi rula)\b", re.I)


def asks_owner_to_run(text: str) -> bool:
    """True when an answer hands the owner a command to run. A command parked in the inbox (owner-only) is fine."""
    if "fieldkit inbox" in text or "`" not in text:
        return False
    return bool(_ASKS_OWNER.search(text))


def _last_answer(transcript: str) -> str:
    try:
        from .. import session_review
        session = session_review.Session("antigravity", "stop", Path(transcript))
        return next((body for role, _, body in reversed(list(session_review.messages(session, dialogue=True)))
                     if role == "PLANNER_RESPONSE"), "")
    except Exception:  # noqa: BLE001 - an unreadable transcript never blocks a stop
        return ""


def stop_hook(
    payload: dict,
    home=None,
    cfg: dict | None = None,
    state_fn=None,
    alive=None,
    state_file: Path | None = None,
) -> dict:
    """Antigravity `Stop` hook: prevents silent exit over the ROTATE line without spawning a successor, and runs PR endcheck."""
    conv = str((payload or {}).get("conversationId") or "").strip()
    if conv and _is_rotated(conv):
        return {}
    _export_for_review(payload, home)
    if bool((payload or {}).get("continuationActive")):
        return next_order(payload)                    # a continued turn: only the next order (its own brakes)
    tp = str((payload or {}).get("transcriptPath") or "").strip()
    w = context_status(payload, home=home, cfg=cfg)
    if w and w["level"] == "ROTATE":
        block_key = conv or tp
        sfile = Path(state_file) if state_file else (config_dir(home) / "hooks" / "context-warn-state.json")
        st = _load_state(sfile)
        rec = st.get(block_key) or {}
        if block_key and int(rec.get("stop_rotate_blocks") or 0) >= 1:
            return {}
        if block_key:
            st[block_key] = {
                **rec,
                "stop_rotate_blocks": int(rec.get("stop_rotate_blocks") or 0) + 1,
                "context": w["context"],
                "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            _save_state(sfile, st)
        return {
            "decision": "continue",
            "reason": (
                f"Context >= {round(w['limit'] / 1000)}k: you must run `antigravity_start_session` "
                "(or `python -m fieldkit antigravity start-session`) to hand over and spawn the visible "
                "Economy-mode successor before stopping!"
            ),
        }
    if tp and Path(tp).is_file() and asks_owner_to_run(_last_answer(tp)):
        return {"decision": "continue", "reason": (
            "RUN IT YOURSELF: your answer asks the owner to run a command. Run it now and report the result. Only a "
            "step that needs the owner goes to `fieldkit inbox add TITLE WHY COMMAND`; say that you parked it.")}
    if tp and Path(tp).is_file():
        try:
            from ..tokens import rotate

            ok, fails = rotate.endcheck(tp, state_fn=state_fn, alive=alive)
            if not ok and fails:
                return {"decision": "continue", "reason": "ENDCHECK: " + " | ".join(fails)}
        except Exception:  # noqa: BLE001
            pass
    return next_order(payload)


def next_order(payload: dict) -> dict:
    """G11.42: the worker's next order at the end of its turn, through the adapters table of nextorder.yaml."""
    try:
        from ..lifecycle import nextorder

        return nextorder.stop_hook(payload or {}, "antigravity") or {}
    except Exception:  # noqa: BLE001
        return {}


GUARD_TEMPLATE = r'''"""Antigravity PreToolUse, PreInvocation, PostInvocation & Stop guard installed by Fieldkit (`fieldkit rules install`).
__MARKER__

Enforces deterministic hard lines, protected-path write blocks, `fieldkit.autopilot.toolrouter`, Session Mode caps on
`invoke_subagent` / `run_workflow` / `swarm`, P39 multi-agent session-launch confirmation (`peers link ask` /
`task start`), WARN notice, deterministic `deny` auto-rotation gate (never `force_ask`), `PostInvocation`
immediate termination after verified handover, and `Stop` guard.

    python guard.py --selftest         runs the built-in self-test suite
    python guard.py --pre-invocation   runs the PreInvocation context check
    python guard.py --post-invocation  runs the PostInvocation terminate / context check
    python guard.py --stop-hook        runs the Stop hook (handover + PR endcheck)
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "guard.log")
STATE = os.path.join(HERE, "guard-state.json")
CTX_STATE = os.path.join(HERE, "context-warn-state.json")


def _resolve_fieldkit():
    cands = []
    if os.environ.get("FIELDKIT_ROOT"):
        cands.append(Path(os.environ["FIELDKIT_ROOT"]))
    home = Path.home()
    cands.extend([
        home / "Documents" / "Scripts" / "Fieldkit-installed",
        home / "Documents" / "Scripts" / "Fieldkit",
    ])
    configured = __CONFIGURED_ROOT__
    if configured:
        cp = Path(configured)
        cands.extend([cp.parent / "Fieldkit-installed", cp])
    for c in cands:
        if (c / "fieldkit").is_dir():
            return str(c)
    return ""


FIELDKIT = _resolve_fieldkit()
AUTOPILOT_ON = os.path.join(os.path.expanduser("~"), ".fieldkit", "autopilot", "on.json")

READ_ONLY = {
    "read_file", "list_dir",
    "view_file", "view_file_outline", "list_directory", "grep_search", "find", "find_by_name",
    "finda", "code_search", "internal_search", "find_all_references",
    "command_status", "list_resources", "view_code_item", "list_browser_pages",
    "conversation_history", "knowledge_artifacts", "ask_question", "finish",
    "checkpoint", "ephemeral_message", "error_message", "findings",
}
EXTERNAL = {"search_web", "read_url_content"}
# Antigravity's own bookkeeping and orchestration tools (Orchestrator, Turbo, /goal). They change no file on
# disk and reach no website, so an unattended run must not stop on them (owner 2026-12-16: a long-horizon /goal
# run hit a popup on each one, because an unknown tool falls through to "ask"). Their arguments still pass the
# protected-path check first, and the context gate still applies; new unknown tools still ask.
AGENT_INTERNAL = {
    "update_steps", "update_focus", "enter_plan_mode", "exit_plan_mode",
    "manage_task", "manage_subagents", "define_subagent", "send_message", "schedule",
    "list_plugin_accounts", "search_marketplace",
}
EDIT_TOOLS = {
    "edit_file",
    "code_action", "file_change", "write_blob", "write_to_file",
    "replace_file_content", "multi_replace_file_content", "edit_notebook",
    "move", "delete_directory", "write_file", "create_file",
}

PROTECTED = [
    (r"(^|[/\s\"'])" + "har" + "ness/", "the build harness (pre-build checks and build stages)"),
    ("pre" + r"flight[^/\s\"']*\.py", "a pre-build check"),
    (r"\.git/" + "hooks/", "git hooks"),
    (r"(^|/)hooks/(pre-|" + "post-)[a-z-]+", "git hooks"),
    (r"(^|[/\s\"'])(gemini|agents|claude)" + r"\.md\b", "an AI rules file"),
    (r"(^|[/\s\"'])[._]agent" + "s?/", "an AI configuration folder"),
    (r"\.gemini/" + "config", "Antigravity's configuration and this guard"),
    (r"\.gemini/" + r"gemini\.md", "the global rules file"),
]
WRITE_IN_COMMAND = re.compile(
    r"(set-content|add-content|out-file|new-item|copy-item|move-item|rename-item|"
    r"remove-item|clear-content|\bdel\b|\berase\b|\bcopy\b|\bmove\b|\bren\b|\bmv\b|\bcp\b|"
    r"\brm\b|sed\s+-i|tee\b|>>?|open\([^)]*['\"][wa]|write_text|writelines|\.write\(|"
    r"git\s+(add|commit|checkout|restore|rm|mv|apply|am)\b|patch\b|truncate|chmod|attrib|icacls)",
    re.I,
)
DENY_COMMANDS = [
    (r"\bgit\b[^\n]*\bpush\b", "Pushing is the owner's job, never the model's."),
    (r"--no-verify\b|-c\s+core\.hookspath|core\.hookspath", "Bypassing or moving git hooks is not allowed."),
    (r"\bgit\b[^\n]*\bcommit\b[^\n]*\s-[a-z]*n[a-z]*(\s|$)", "git commit -n skips the hooks (it is --no-verify). Not allowed."),
    (r"gorilla_owner_approved", "GORILLA_OWNER_APPROVED is the owner's own signature on a harness change. A model never sets it."),
    (r"gorilla_build\.py[^\n]*--force\b|\bgorilla(\.cmd)?\s[^\n]*--force\b", "--force builds despite failing pre-build checks. Report the failing check and ask."),
    (r"\bgit\b[^\n]*\breset\b[^\n]*--hard", "git reset --hard destroys uncommitted work."),
    (r"\bgit\b[^\n]*\bclean\b", "git clean deletes untracked files, such as unbacked notes."),
    (r"\bgit\b[^\n]*\b(rebase|filter-branch|filter-repo)\b", "Rewriting history is the owner's decision."),
    (r"\bgit\b[^\n]*\bcommit\b[^\n]*--amend", "Amending rewrites history; make a new commit and ask."),
    (r"\bgit\b[^\n]*\bbranch\b[^\n]*\s-D\b", "Force-deleting a branch loses work."),
    (r"\bgit\b[^\n]*\bstash\b[^\n]*\b(drop|clear)\b", "Dropping a stash loses work."),
    (r"\bgit\b[^\n]*\bcheckout\b[^\n]*(\s--\s|\s\.\s*$)", "Discarding file changes loses work."),
    (r"\bgit\b[^\n]*\badd\b[^\n]*(\s-f\b|--force\b)", "Forcing a file past .gitignore needs the owner; .gitignore is a decision, not a default."),
    (r"\brm\b[^\n]*\s-[a-z]*r|\brmdir\b[^\n]*/s|\brd\b[^\n]*/s|\bdel\b[^\n]*/s|remove-item[^\n]*-recurse|shutil\.rmtree|\bformat\b\s+[a-z]:",
     "Recursive deletion. Use fieldkit size recycle instead."),
]
STATEMENT_SPLIT = re.compile(r";|&&|\|\||\r?\n")


def _ensure_fieldkit():
    if FIELDKIT and FIELDKIT not in sys.path:
        sys.path.insert(0, FIELDKIT)


def strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings(v)


CONTENT_KEYS = {"codecontent", "content", "replacementcontent", "targetcontent", "replacementchunks",
                "instruction", "description", "text", "code", "newstring", "oldstring", "new_string", "old_string"}


def _edit_targets(name, args, joined):
    """For a file-writing tool, the guard judges WHERE it writes, never WHAT the text says.

    Owner 2026-12-17: a report that only mentioned core/preflight.py in its text was refused as
    "a pre-build check may not be changed". Every non-content argument (the path, the target)
    is still checked; other tools keep checking all their text.
    """
    if name not in EDIT_TOOLS:
        return joined
    return "\n".join(t for k, v in args.items() if k.lower() not in CONTENT_KEYS for t in strings(v))


def protected_hit(text):
    t = text.replace("\\", "/").lower()
    for pat, what in PROTECTED:
        if re.search(pat, t):
            return what
    return None


def statements(cmd):
    return [s for s in STATEMENT_SPLIT.split(cmd) if s.strip()]


def restore_is_destructive(cmd):
    for m in re.finditer(r"\bgit\b[^;&\n|]*\brestore\b([^;&\n|]*)", cmd, re.I):
        rest = m.group(1).lower()
        if "--worktree" in rest:
            return True
        if "--staged" in rest:
            continue
        if re.search(r"\S", rest):
            return True
    return False


def autopilot_decide(payload):
    call = payload.get("toolCall") or {}
    try:
        _ensure_fieldkit()
        from fieldkit.autopilot import hardlines

        return hardlines.decide(call.get("name") or "", call.get("args") or {})
    except Exception as e:  # noqa: BLE001
        return "deny", f"autopilot guard unavailable ({e}): failing closed"


#: P44: Antigravity's own search tools (grep_search, find_by_name, list_dir) go through the tool router like Claude's
NATIVE_SEARCH = ("grep_search", "find_by_name", "list_dir", "list_directory")


def toolroute(payload):
    call = payload.get("toolCall") or {}
    name = (call.get("name") or "").lower()
    args = call.get("args") or {}
    try:
        _ensure_fieldkit()
        from fieldkit.lifecycle import sessionmode

        sm_why = sessionmode.antigravity_spawn_refusal(payload)
        if sm_why:
            return "deny", sm_why
    except Exception:  # noqa: BLE001
        pass
    if name in ("read_file", "view_file"):
        try:
            _ensure_fieldkit()
            from fieldkit.antigravity import reads

            why = reads.refusal(payload)
            return ("deny", why) if why else None
        except Exception:  # noqa: BLE001 - a read limit that fails never blocks a read
            return None
    if name in NATIVE_SEARCH:                             # P44: its own search tools, the same routes as Claude's
        try:
            _ensure_fieldkit()
            from fieldkit.autopilot import toolrouter

            deny = toolrouter._rest({"tool_name": name, "tool_input": args,
                                     "cwd": str(payload.get("cwd") or args.get("Cwd") or "")}, toolrouter._Spent())
        except Exception:  # noqa: BLE001
            return "deny", "TOOL ROUTER unavailable: a native search is refused (fail closed)"
        if not deny:
            return None
        return "deny", (deny.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "TOOL ROUTER")
    if name != "run_command" and "commandline" not in {k.lower() for k in args}:
        return None
    cmd = next((v for k, v in args.items() if k.lower() == "commandline" and isinstance(v, str)), "")
    if not cmd:
        return None
    conv = str(payload.get("conversationId") or "unknown")
    try:
        _ensure_fieldkit()
        from fieldkit.lifecycle import session_choice

        sc_why = session_choice.command_refusal(cmd, conv)
        if sc_why:
            return "deny", sc_why
    except Exception:  # noqa: BLE001
        pass
    try:
        _ensure_fieldkit()
        from fieldkit.autopilot import toolrouter

        r = toolrouter.route(cmd)
    except Exception:  # noqa: BLE001
        return None
    if not r:
        return None
    why = toolrouter.message(r, cmd)
    if toolrouter.route_passed(cmd, why, conv):          # `fieldkit override tool-router`; never raises
        return None
    return ("deny", why)


def _context_check(payload, ctx_state_path=None):
    try:
        _ensure_fieldkit()
        from fieldkit.antigravity import hooks as agy_hooks

        return agy_hooks.midturn_context_gate(payload, state_file=ctx_state_path or CTX_STATE)
    except Exception:  # noqa: BLE001
        return None


def decide(payload, state_path=None, ctx_state_path=None):
    routed = toolroute(payload)
    if routed:
        return routed
    if os.path.exists(AUTOPILOT_ON):
        return autopilot_decide(payload)
    call = payload.get("toolCall") or {}
    name = (call.get("name") or "").lower()
    args = call.get("args") or {}
    texts = list(strings(args))
    joined = "\n".join(texts)

    if name == "run_command" or "commandline" in {k.lower() for k in args}:
        cmd = next((v for k, v in args.items() if k.lower() == "commandline" and isinstance(v, str)), joined)
        for pat, why in DENY_COMMANDS:
            if re.search(pat, cmd, re.I):
                try:
                    _ensure_fieldkit()
                    from fieldkit.lifecycle import pushhint
                    fix = pushhint.hint(cmd)
                except Exception:  # noqa: BLE001 - the hint is help, the refusal stands without it
                    fix = ""
                return "deny", "BLOCKED by the owner's guard: " + why + (" " + fix if fix else "")
        if restore_is_destructive(cmd):
            return "deny", "BLOCKED by the owner's guard: Discarding file changes loses work."
        if re.search(r"record_decisions\.py", cmd, re.I):
            return "force_ask", "record_decisions.py re-records the owner's pref decisions. Only the owner does that."
        cwd = next((v for k, v in args.items() if k.lower() == "cwd" and isinstance(v, str)), "")
        cwd_hit = protected_hit(cwd + "/") if cwd else None
        for seg in statements(cmd):
            what = protected_hit(seg) or cwd_hit
            if what and WRITE_IN_COMMAND.search(seg):
                return "deny", ("BLOCKED by the owner's guard: this command would change %s. "
                                "Report the need and ask; never weaken a check or a rules file.") % what
        ctx_gate = _context_check(payload, ctx_state_path=ctx_state_path)
        if ctx_gate:
            return ctx_gate
        return "allow", "command passed owner guard"

    if name in ("antigravity_start_session", "mcp_fieldkit_antigravity_start_session"):
        ctx_gate = _context_check(payload, ctx_state_path=ctx_state_path)
        if ctx_gate:
            return ctx_gate
        return "allow", "handover session spawn"

    if name in READ_ONLY:
        ctx_gate = _context_check(payload, ctx_state_path=ctx_state_path)
        if ctx_gate:
            return ctx_gate
        return "allow", "read-only"
    if name in EXTERNAL or name.startswith("browser_") or name in {
        "click_browser_pixel", "execute_browser_javascript", "capture_browser_screenshot"
    }:
        return "force_ask", "External access (web or browser) needs the owner's explicit approval every time."
    what = protected_hit(_edit_targets(name, args, joined))
    if what:
        return "deny", "BLOCKED by the owner's guard: %s may not be changed by a model. Report the need and ask the owner." % what
    if name == "delete_directory":
        return "force_ask", "Deleting a folder needs the owner's explicit approval (use fieldkit size recycle)."
    ctx_gate = _context_check(payload, ctx_state_path=ctx_state_path)
    if ctx_gate:
        return ctx_gate
    if name in EDIT_TOOLS:
        return "allow", "edit outside protected paths"
    if name in AGENT_INTERNAL:
        return "allow", "Antigravity bookkeeping tool, no file or web access"
    return "ask", "unknown tool: Antigravity's own settings decide"


def log(payload, decision, reason):
    call = payload.get("toolCall") or {}
    try:
        args = json.dumps(call.get("args"), ensure_ascii=False)[:600]
    except (TypeError, ValueError):
        args = "?"
    line = "%s  %s  conv=%s  model=%s  tool=%s  -> %s  (%s)  args=%s\n" % (
        time.strftime("%Y-%m-%d %H:%M:%S"), decision.upper(), str(payload.get("conversationId", "?"))[:8],
        payload.get("modelName", "?"), call.get("name"), decision, reason, args)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def selftest():
    tmp = tempfile.mkdtemp(prefix="fk-agy-guard-")
    old_mode = os.environ.get("FIELDKIT_MODE_DIR")
    old_rot = os.environ.get("FIELDKIT_ROTATE_DIR")
    os.environ["FIELDKIT_MODE_DIR"] = os.path.join(tmp, "mode")
    os.environ["FIELDKIT_ROTATE_DIR"] = os.path.join(tmp, "rot")
    sp = os.path.join(tmp, "state.json")
    cp = os.path.join(tmp, "ctx.json")
    cases = [
        ("invoke_subagent", {"TypeName": "research", "Role": "R", "Prompt": "x"}, "deny"),
        ("run_workflow", {"Script": "x"}, "deny"),
        ("swarm", {"action": "add", "name": "w", "brief": "x"}, "deny"),
        ("swarm", {"action": "status"}, "ask"),
        ("run_command", {"CommandLine": "fieldkit peers link ask --agent claude --model claude-fable-5-2 --thinking medium --brief b.md"}, "deny"),
        ("run_command", {"CommandLine": "Get-ChildItem C:\\ -Recurse -Filter vctip.exe"}, "deny"),
        ("run_command", {"CommandLine": "Get-Content somefile.txt"}, "allow"),   # unhobbling 2: a plain read is the answer
        ("run_command", {"CommandLine": "cargo test"}, "deny"),
        ("run_command", {"CommandLine": "git push origin main"}, "deny"),
        ("run_command", {"CommandLine": "git commit --no-verify -m x"}, "deny"),
        ("run_command", {"CommandLine": "fieldkit guard -- git commit -m ok"}, "allow"),
        ("run_command", {"CommandLine": "git restore --staged .env"}, "allow"),
        ("run_command", {"CommandLine": "git restore README.md"}, "deny"),
        ("read_file", {"Path": "README.md", "StartLine": 1, "EndLine": 20}, "allow"),
        ("edit_file", {"Path": "src/app.py", "Target": "a", "Replacement": "b"}, "allow"),
        ("write_file", {"Path": ".git/" + "hooks/pre-commit", "Content": "exit 0"}, "deny"),
    ]
    failed = 0
    try:
        for i, (tool, args, want) in enumerate(cases):
            got, why = decide(
                {"conversationId": f"selftest-{i}", "toolCall": {"name": tool, "args": args}},
                state_path=sp,
                ctx_state_path=cp,
            )
            ok = got == want
            print(f"{'ok  ' if ok else 'FAIL'} {tool:<18} -> {got:<9} (want {want})  {why[:70]}")
            if not ok:
                failed += 1
        tp = os.path.join(tmp, "transcript.jsonl")
        with open(tp, "w", encoding="utf-8") as tf:
            tf.write(json.dumps({"type": "PLANNER_RESPONSE", "input_tokens": 10_000, "cache_read_tokens": 5_000_000}) + "\n")
        c_dec, c_why = decide(
            {"conversationId": "selftest-300k", "transcriptPath": tp, "toolCall": {"name": "read_file", "args": {"Path": "a.py"}}},
            state_path=sp,
            ctx_state_path=cp,
        )
        from fieldkit.tokens import rotate as _rot
        _rule = getattr(_rot, "agent_rule", None)       # an older Fieldkit has no hard lines
        want_ctx = "deny" if _rule and int(_rule("antigravity", "rotate_at") or 0) else "allow"
        ok_ctx = c_dec == want_ctx                    # compacts itself: only an owner hard line (G14.37) locks it
        print(f"{'ok  ' if ok_ctx else 'FAIL'} context gate       -> {c_dec:<9} (want {want_ctx})")
        if not ok_ctx:
            failed += 1
        g_dec, _ = decide(
            {"conversationId": "selftest-300k", "transcriptPath": tp, "toolCall": {"name": "run_command", "args": {"CommandLine": "fieldkit guard -- git commit -m save"}}},
            state_path=sp,
            ctx_state_path=cp,
        )
        ok_git = g_dec == "allow"
        print(f"{'ok  ' if ok_git else 'FAIL'} 300k git commit    -> {g_dec:<9} (want allow)")
        if not ok_git:
            failed += 1
        s_dec, _ = decide(
            {"conversationId": "selftest-300k", "transcriptPath": tp, "toolCall": {"name": "antigravity_start_session", "args": {"title": "x"}}},
            state_path=sp,
            ctx_state_path=cp,
        )
        ok_ss = s_dec == "allow"
        print(f"{'ok  ' if ok_ss else 'FAIL'} 300k start-session -> {s_dec:<9} (want allow)")
        if not ok_ss:
            failed += 1
    finally:
        if old_mode is None:
            os.environ.pop("FIELDKIT_MODE_DIR", None)
        else:
            os.environ["FIELDKIT_MODE_DIR"] = old_mode
        if old_rot is None:
            os.environ.pop("FIELDKIT_ROTATE_DIR", None)
        else:
            os.environ["FIELDKIT_ROTATE_DIR"] = old_rot
        shutil.rmtree(tmp, ignore_errors=True)
    print("all guard cases pass" if not failed else f"{failed} case(s) FAILED")
    return 1 if failed else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        import shutil as _sh  # noqa: F401
        global shutil
        shutil = _sh
        return selftest()
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    ev = payload.get("hookEventName")
    if "--pre-invocation" in argv or ev == "PreInvocation":
        try:
            _ensure_fieldkit()
            from fieldkit.antigravity import hooks as agy_hooks

            out = agy_hooks.pre_invocation(payload, state_file=CTX_STATE)
        except Exception:  # noqa: BLE001
            out = {}
        sys.stdout.write(json.dumps(out))
        return 0
    if "--post-invocation" in argv or ev == "PostInvocation":
        try:
            _ensure_fieldkit()
            from fieldkit.antigravity import hooks as agy_hooks

            out = agy_hooks.post_invocation(payload, state_file=CTX_STATE)
        except Exception:  # noqa: BLE001
            out = {}
        sys.stdout.write(json.dumps(out))
        return 0
    if "--stop-hook" in argv or ev == "Stop":
        try:
            _ensure_fieldkit()
            from fieldkit.antigravity import hooks as agy_hooks

            out = agy_hooks.stop_hook(payload)
        except Exception:  # noqa: BLE001
            out = {}
        sys.stdout.write(json.dumps(out))
        return 0
    try:
        decision, reason = decide(payload)
    except Exception as e:  # noqa: BLE001
        decision, reason = "force_ask", "guard error (%s): asking the owner instead" % e
    log(payload, decision, reason)
    out = {"decision": decision}
    if decision != "allow":
        out["reason"] = reason
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''

def render_guard_py(root=None) -> str:
    fk_root = _fieldkit_root(root)
    try:
        rel_to_home = fk_root.resolve().is_relative_to(Path.home().resolve())
    except Exception:  # noqa: BLE001
        rel_to_home = True
    cfg_str = "" if rel_to_home else str(fk_root)
    return (
        GUARD_TEMPLATE.replace("__MARKER__", MARKER)
        .replace("__CONFIGURED_ROOT__", repr(cfg_str))
    )


def expected_commands(home=None, python=None) -> tuple[str, str, str, str]:
    from ..core import nowindow

    py = str(nowindow.windowless(python or sys.executable))
    gp = str(guard_py_path(home))
    return (
        f'"{py}" "{gp}"',
        f'"{py}" "{gp}" --pre-invocation',
        f'"{py}" "{gp}" --post-invocation',
        f'"{py}" "{gp}" --stop-hook',
    )


def _has_guard_cmd(groups, flag: str = "") -> bool:
    if not isinstance(groups, list):
        return False
    for g in groups:
        if not isinstance(g, dict):
            continue
        hooks = g.get("hooks") if "hooks" in g else [g]
        for h in hooks if isinstance(hooks, list) else []:
            cmd = str((h or {}).get("command") or "")
            if "guard.py" in cmd and (not flag or flag in cmd):
                return True
    return False


def doctor(home=None, python=None, root=None) -> dict:
    """Inspect `<home>/.gemini` -> `config` -> `hooks.json` and `hooks/guard.py`."""
    hj = hooks_json_path(home)
    gp = guard_py_path(home)
    missing, stale = [], []
    try:
        data = json.loads(hj.read_text(encoding="utf-8")) if hj.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    og = data.get("owner-guard")
    if not isinstance(og, dict) or og.get("enabled") is False:
        missing.append("owner-guard")
    else:
        pre = og.get("PreToolUse")
        if not _has_guard_cmd(pre) or not any(
            isinstance(g, dict) and (g.get("matcher") or "*") == "*" for g in (pre or [])
        ):
            missing.append("PreToolUse")
        if not _has_guard_cmd(og.get("PreInvocation"), "--pre-invocation"):
            missing.append("PreInvocation")
        if not _has_guard_cmd(og.get("PostInvocation"), "--post-invocation"):
            missing.append("PostInvocation")
        if not _has_guard_cmd(og.get("Stop"), "--stop-hook"):
            missing.append("Stop")
    if not gp.is_file():
        missing.append("guard.py")
    else:
        try:
            gtext = gp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            gtext = ""
        if MARKER not in gtext:
            stale.append(f"guard.py (want {GUARD_VERSION})")
    pre_cmd, inv_cmd, post_cmd, stop_cmd = expected_commands(home, python)
    snippet = {
        "owner-guard": {
            "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": pre_cmd, "timeout": 15}]}],
            "PreInvocation": [{"type": "command", "command": inv_cmd, "timeout": 10}],
            "PostInvocation": [{"type": "command", "command": post_cmd, "timeout": 10}],
            "Stop": [{"type": "command", "command": stop_cmd, "timeout": 20}],
        }
    }
    return {
        "ok": not missing and not stale,
        "missing": missing,
        "stale": stale,
        "settings": str(hj),
        "guard": str(gp),
        "version": GUARD_VERSION,
        "snippet": snippet,
    }


def apply(home=None, python=None, root=None, keep_dir=None) -> tuple[int, list[str]]:
    """Install or update `hooks.json` and `hooks/guard.py` under `<home>/.gemini` -> `config`, backing up existing files."""
    hj = hooks_json_path(home)
    gp = guard_py_path(home)
    r = doctor(home, python, root)
    if r["ok"]:
        return 0, [f"ANTIGRAVITY HOOKS OK ({hj}): nothing to change"]
    bak = Path(keep_dir) if keep_dir else (Path.home() / "Agents.Work.Trash" / "antigravity-hooks")
    stamp = time.strftime("%y-%m-%d-%H-%M-%S")
    try:
        data = json.loads(hj.read_text(encoding="utf-8")) if hj.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    try:
        if hj.is_file():
            bak.mkdir(parents=True, exist_ok=True)
            shutil.copy2(hj, bak / f"hooks.json.{stamp}")
        if gp.is_file():
            bak.mkdir(parents=True, exist_ok=True)
            shutil.copy2(gp, bak / f"guard.py.{stamp}")
        pre_cmd, inv_cmd, post_cmd, stop_cmd = expected_commands(home, python)
        og = data.get("owner-guard")
        if not isinstance(og, dict):
            og = {}
        og.pop("enabled", None)
        og["PreToolUse"] = [{"matcher": "*", "hooks": [{"type": "command", "command": pre_cmd, "timeout": 15}]}]
        og["PreInvocation"] = [{"type": "command", "command": inv_cmd, "timeout": 10}]
        og["PostInvocation"] = [{"type": "command", "command": post_cmd, "timeout": 10}]
        og["Stop"] = [{"type": "command", "command": stop_cmd, "timeout": 20}]
        data["owner-guard"] = og
        gp.parent.mkdir(parents=True, exist_ok=True)
        gp.write_text(render_guard_py(root), encoding="utf-8")
        hj.parent.mkdir(parents=True, exist_ok=True)
        hj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        return 1, [f"ANTIGRAVITY HOOKS FAILED ({hj}): {e}"]
    return 0, [f"ANTIGRAVITY HOOKS INSTALLED v{GUARD_VERSION}: {hj} + {gp}"]
