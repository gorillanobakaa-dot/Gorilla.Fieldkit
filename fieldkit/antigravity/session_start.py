"""Spawn a fresh, visible Economy-mode Antigravity successor session (IDE Language Server or `agy` CLI).

    fieldkit antigravity start-session --title TITLE --done DONE --next NEXT [--not-verified V]
                                       [--plan-file MD] [--job-id ID] [--brief PATH]
                                       [--model gemini-4-neon-medium|gemini-4-carbon-medium]
                                       [--session-mode 1] [--surface auto|ide|cli]
                                       [--project-id ID] [--no-pin] [--json]

Security (THREAT MODEL):
- Strictly loopback-only (`127.0.0.1` / `::1`) for `ANTIGRAVITY_LS_ADDRESS`; non-loopback addresses are refused
  fail-closed with `ValueError`.
- `ANTIGRAVITY_CSRF_TOKEN` is sent only in the loopback HTTP header and is never logged or written to disk.
- Pre-registers `state/mode/<new_id>.json` (default mode `"1"`, Economy `cap = 0`: zero agents, zero subagents,
  zero swarms) and `state/rotate/rotated/<old_id>.json` so `PostInvocation` terminates the old session at 0 extra
  tokens.
"""
from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import bridge, reads

from fieldkit import proc as fkproc

ALLOWED_MODELS = ("gemini-4-hydrogen", "gemini-4-neon-medium", "gemini-4-carbon-medium")
DEFAULT_MODEL = "gemini-4-hydrogen"
ALLOWED_EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_EFFORT = "medium"
CLI_MODEL_RE = re.compile(r"^(?:gemini|claude|gpt-oss)-[a-z0-9._-]+$")
MODEL_ALIASES = {
    "hydrogen": "gemini-4-hydrogen",
    "hydrogen-low": "gemini-4-hydrogen",
    "hydrogen-medium": "gemini-4-hydrogen",
    "hydrogen-high": "gemini-4-hydrogen",
    "gemini-4-hydrogen": "gemini-4-hydrogen",
    "gemini-4-hydrogen-low": "gemini-4-hydrogen",
    "gemini-4-hydrogen-medium": "gemini-4-hydrogen",
    "gemini-4-hydrogen-high": "gemini-4-hydrogen",
    "neon": "gemini-4-neon-medium",
    "neon-medium": "gemini-4-neon-medium",
    "gemini-4-neon": "gemini-4-neon-medium",
    "gemini-4-neon-medium": "gemini-4-neon-medium",
    "carbon": "gemini-4-carbon-medium",
    "carbon-medium": "gemini-4-carbon-medium",
    "gemini-4-carbon": "gemini-4-carbon-medium",
    "gemini-4-carbon-medium": "gemini-4-carbon-medium",
}
START_GRACE = 2.0
LIVE_ENOUGH = 1.0  # seconds a launched process must live before the launch counts as started


def validate_ls_address(address: str) -> tuple[str, int]:
    """Validate `ANTIGRAVITY_LS_ADDRESS` (`host:port`): strictly loopback (`127.0.0.1`, `localhost`, `::1`)."""
    raw = str(address or "").strip()
    if not raw:
        raise ValueError("ANTIGRAVITY_LS_ADDRESS is empty")
    if "://" in raw:
        raise ValueError(f"ANTIGRAVITY_LS_ADDRESS must be host:port, not a URL: {raw!r}")
    if raw.startswith("["):
        m = re.fullmatch(r"\[([^\]]+)\]:(\d+)", raw)
        if not m:
            raise ValueError(f"invalid IPv6 ANTIGRAVITY_LS_ADDRESS: {raw!r}")
        host, port_s = m.group(1), m.group(2)
    else:
        if raw.count(":") != 1:
            raise ValueError(f"invalid ANTIGRAVITY_LS_ADDRESS: {raw!r}")
        host, port_s = raw.split(":", 1)
    port = int(port_s)
    if not (1 <= port <= 65535):
        raise ValueError(f"invalid port in ANTIGRAVITY_LS_ADDRESS: {port}")
    norm_host = "127.0.0.1" if host.lower() == "localhost" else host
    # First pass through bridge.check_bind, then require strict loopback (no cable/LAN/wildcard)
    addr = bridge.check_bind(norm_host)
    if not addr.is_loopback:
        raise ValueError(f"{raw}: ConversationService must bind loopback (127.0.0.1 / ::1) only")
    return (f"[{addr}]" if addr.version == 6 else str(addr)), port


def _detect_session_model(
    session_id: str | None,
    transcript_path: str | None = None,
    env: dict | None = None,
) -> str:
    """Inspect current session choice, env, transcript, or agy settings to detect the parent model."""
    e = os.environ if env is None else env
    for var in ("ANTIGRAVITY_MODEL", "AGY_MODEL"):
        val = str(e.get(var) or "").strip()
        if val:
            return val
    try:
        from ..lifecycle import session_choice
        if session_id:
            rec = session_choice.current(session_id)
            if rec and rec.get("model"):
                return str(rec["model"])
    except Exception:  # noqa: BLE001
        pass
    cands = []
    if transcript_path:
        cands.append(Path(transcript_path))
    if session_id:
        h = bridge.home()
        for prod in ("antigravity", "antigravity-cli", "antigravity-ide"):
            cands.append(h / ".gemini" / prod / "brain" / session_id / ".system_generated" / "logs" / "transcript.jsonl")
    for tp in cands:
        if not tp.is_file():
            continue
        try:
            size = tp.stat().st_size
            with open(tp, "rb") as fh:
                if size > 131_072:
                    fh.seek(size - 131_072)
                raw = fh.read()
            for line in reversed(raw.splitlines()):
                if b"model" not in line:
                    continue
                d = json.loads(line.decode("utf-8", "replace"))
                if isinstance(d, dict):
                    m = d.get("model") or (d.get("metadata") or {}).get("model")
                    if isinstance(m, str) and m.strip():
                        return m.strip()
        except (OSError, ValueError):
            continue
    try:
        settings_path = bridge.home() / ".gemini" / "antigravity-cli" / "settings.json"
        if settings_path.is_file():
            data = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("model"), str) and data["model"].strip():
                return data["model"].strip()
    except (OSError, ValueError):
        pass
    return ""


def resolve_effort(effort: str | None = None) -> str:
    """Resolve `agy` CLI reasoning effort (low|medium|high|xhigh|max); defaults to medium."""
    raw = str(effort or "").strip().lower()
    if not raw:
        return DEFAULT_EFFORT
    if raw == "lowest":
        raw = "low"
    if raw not in ALLOWED_EFFORTS:
        raise ValueError(f"unsupported effort {effort!r}; allowed: {', '.join(ALLOWED_EFFORTS)}")
    return raw


def owner_model(remembered=None) -> str:
    """The model the owner chose for Antigravity (`fieldkit models menu` / remembered choices), or "".

    The owner's choice wins over the parent session's model (G14.46: a side session started on carbon
    although the owner had set Hydrogen Low). Job type "side" wins, then the newest Antigravity choice.
    """
    try:
        if remembered is None:
            from ..lifecycle import choice
            remembered = choice.remembered() or {}
    except Exception:  # noqa: BLE001
        return ""
    rows = [(k, v) for k, v in (remembered or {}).items()
            if isinstance(v, dict) and str(v.get("agent") or "").lower() in ("agy", "antigravity") and v.get("model")]
    if not rows:
        return ""
    for key in ("side", "session", "worker"):
        for k, v in rows:
            if k == key:
                return _valid_or_empty(v["model"])
    rows.sort(key=lambda kv: str(kv[1].get("at") or ""))
    return _valid_or_empty(rows[-1][1]["model"])


def _valid_or_empty(model) -> str:
    raw = str(model or "").strip().lower()
    return raw if raw in MODEL_ALIASES or CLI_MODEL_RE.fullmatch(raw) else ""


def resolve_model(
    model: str | None = None,
    session_id: str | None = None,
    transcript_path: str | None = None,
    env: dict | None = None,
    rotation: bool = False,
) -> str:
    """Resolve target model.

    - `rotation=True` (a successor at the ROTATE line): surfaces.yaml `successor_model` (owner approved
      gemini-4-carbon-medium, G14.37) wins over every remembered or inherited model; an explicit `--model` still wins.

    - Explicit `--model`: resolved via MODEL_ALIASES (or explicit `agy` CLI model id such as `gemini-4-neon-high`).
    - Otherwise: the owner's remembered Antigravity model (owner_model), else inherit parent model (`hydrogen` or `carbon`); never auto-select Neon.
    - Fallback when parent model cannot be found: `gemini-4-hydrogen`.
    """
    raw = str(model or "").strip().lower()
    if raw:
        if raw in MODEL_ALIASES:
            return MODEL_ALIASES[raw]
        if CLI_MODEL_RE.fullmatch(raw):
            return raw
        raise ValueError(f"unsupported rotation model {model!r}; allowed: {', '.join(ALLOWED_MODELS)}")
    if rotation:
        from ..tokens import rotate
        succ = str(rotate.agent_rule("antigravity", "successor_model") or "").strip()
        if succ:
            return resolve_model(succ)
    owner = owner_model()
    if owner:
        return resolve_model(owner)
    detected = _detect_session_model(session_id, transcript_path, env=env).lower()
    if "hydrogen" in detected:
        return "gemini-4-hydrogen"
    if "carbon" in detected:
        return "gemini-4-carbon-medium"
    return DEFAULT_MODEL


def _numbered_title(title: str, now: float | None = None) -> str:
    from ..peers import machine
    from ..tokens import rotate

    t = machine.prefix(str(title or "Antigravity job").strip())
    if re.search(r"#\d{2}\s+\d{2}:\d{2}\b", t):
        return t
    seq_file = rotate.state_dir() / "antigravity-seq.txt"
    try:
        n = int(seq_file.read_text(encoding="utf-8").strip() or 0) + 1
    except (OSError, ValueError):
        n = 1
    try:
        seq_file.parent.mkdir(parents=True, exist_ok=True)
        seq_file.write_text(str(n), encoding="utf-8")
    except OSError:
        pass
    hhmm = time.strftime("%H:%M", time.localtime(now or time.time()))
    m = re.match(r"^(\[[^\]]+\])\s*(.*)$", t)
    if m:
        return f"{m.group(1)} #{n:02d} {hhmm} {m.group(2)}"
    return f"#{n:02d} {hhmm} {t}"


def _rotate_line() -> str:
    from ..tokens import rotate
    from . import hooks

    if rotate.can_compact({"source": "antigravity"}):
        return "Antigravity compacts this conversation itself: never start a new session for context size."
    return (f"At {round(hooks._thresholds()[1] / 1000)}k tokens, commit cleanly and call "
            "`antigravity_start_session` (or `fieldkit antigravity start-session`) to auto-rotate without asking the user.")


def _build_goal_prompt(brief: str, *, job_id: str | None = None, note: str | None = None,
                       scope_plan: str | None = None, session_mode: str = "1",
                       platform_name: str | None = None) -> str:
    body = str(brief or "").strip()
    plat = platform_name or sys.platform
    env_ref = "$env:ANTIGRAVITY_CONVERSATION_ID" if plat == "win32" else "$ANTIGRAVITY_CONVERSATION_ID"
    extra = []
    if job_id and note and "fieldkit rotate takeover" not in body:
        extra.append(
            f'First step: run `fieldkit rotate takeover --job-id "{job_id}" --note "{note}" '
            f'--as-session {env_ref}` and continue only after it confirms your claim.'
        )
    if scope_plan and str(scope_plan) not in body:
        extra.append(f"Original Approved Plan (SHA-256 snapshot): {scope_plan}")
    from fieldkit.lifecycle import sessionmode as _sm
    from fieldkit.tokens import rotate
    try:
        mode_rec = _sm.record(session_mode)
    except ValueError:
        mode_rec = _sm.default_record()
    if mode_rec.get("speed") == "economy":
        mode_line = (
            f"EXECUTION MODE: Session Mode {mode_rec['mode']} (Economy: no general subagents or swarms; "
            f"up to {_sm.ECONOMY_SEARCHES} read-only research subagents via "
            'invoke_subagent(TypeName="research", Model="flash_lite") ARE allowed to offload broad file/log reads '
            "and protect main context)."
        )
    else:
        mode_line = (
            f"EXECUTION MODE: Session Mode {mode_rec['mode']} ({mode_rec['speed']}, cap = {mode_rec['cap']})."
        )
    extra.append(
        f"{mode_line} "
        "One command per tool call, never use ; or &&. Never discard or reset files. "
        "If a guard blocks a command, use the command it names. "
        "Use `fieldkit size find` for all searches and bounded reads. "
        + _rotate_line()
    )
    full = body + ("\n\n" + "\n".join(extra) if extra else "")
    if not full.startswith("/goal"):
        full = "/goal\n\n" + full
    return full


def _ide_model(model: str) -> str:
    """Map Fieldkit rotation model names to ConversationService tier aliases."""
    low = str(model or "").strip().lower()
    if not low or low == "flash" or "hydrogen" in low:
        return "flash"
    if low in ("flash_lite", "flash-lite") or "carbon" in low:
        return "flash_lite"
    if low == "pro" or "neon" in low:
        return "pro"
    return str(model).strip()


def _http_post_json(url: str, body: dict, csrf_token: str, timeout: float = 15.0) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf_token,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - strictly loopback validated above
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = err.read().decode("utf-8", "replace").strip()
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(f"HTTP {err.code} {err.reason}: {detail}" if detail else f"HTTP {err.code} {err.reason}") from err
    return json.loads(raw) if raw.strip() else {}


def _write_successor_mode(
    new_id: str,
    session_mode: str,
    chosen_model: str,
    effort: str = DEFAULT_EFFORT,
) -> None:
    from ..lifecycle import session_choice, sessionmode

    sessionmode.write(new_id, session_mode)
    ap = session_choice._path(new_id)
    ap.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "agent": "antigravity",
        "provider": "google",
        "model": chosen_model,
        "thinking": effort,
        "inherited": True,
        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    ap.write_text(json.dumps(rec), encoding="utf-8")


def _mark_rotated(old_id: str, record: dict) -> Path | None:
    from ..tokens import rotate

    oid = str(old_id or "").strip()
    if not oid or oid == "?":
        return None
    clean = re.sub(r"[^A-Za-z0-9._-]", "_", oid)[:80]
    p = rotate.state_dir() / "rotated" / f"{clean}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return p


def _read_rotated_record(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("successor") else None
    except (OSError, ValueError):
        return None


def _id_prefix_match(a: str, b: str) -> bool:
    al, bl = a.lower(), b.lower()
    return min(len(al), len(bl)) >= 8 and (al.startswith(bl) or bl.startswith(al))


def is_rotated(conversation_id: str) -> dict | None:
    """Return the rotation record if `conversation_id` has already spawned a verified successor, else None."""
    from ..tokens import rotate

    oid = str(conversation_id or "").strip()
    if not oid or oid == "?":
        return None
    clean = re.sub(r"[^A-Za-z0-9._-]", "_", oid)[:80]
    rdir = rotate.state_dir() / "rotated"
    exact = _read_rotated_record(rdir / f"{clean}.json")
    if exact is not None:
        return exact
    if len(clean) < 8 or not rdir.is_dir():
        return None
    short = _read_rotated_record(rdir / f"{clean[:8]}.json")
    if short is not None:
        rec_old = str(short.get("old_session") or "").strip()
        if not rec_old or _id_prefix_match(clean, rec_old):
            return short
    for cand in sorted(rdir.glob("*.json")):
        if not _id_prefix_match(clean, cand.stem):
            continue
        rec = _read_rotated_record(cand)
        if rec is None:
            continue
        rec_old = str(rec.get("old_session") or "").strip()
        if not rec_old or _id_prefix_match(clean, rec_old):
            return rec
    return None


def _runs_in_terminal(old_id: str, transcript_path: str | None = None) -> bool:
    """True when the session to rotate is an `agy` terminal session. `agy` may give its commands a language server
    address too, and a successor made there would be a conversation in the IDE that nobody in the terminal sees."""
    if transcript_path:
        return "antigravity-cli" in str(transcript_path).lower()
    brains = {p: (bridge.home() / ".gemini" / p / "brain" / old_id).is_dir() for p in ("antigravity", "antigravity-cli")}
    return bool(old_id) and brains["antigravity-cli"] and not brains["antigravity"]


def _resolve_full_old_id(
    old_id: str,
    *,
    transcript_path: str | None = None,
    row_session: str | None = None,
    env: dict | None = None,
) -> str:
    """Upgrade a missing or short-prefix conversation ID to its full UUID when available."""
    cur = str(old_id or "").strip()
    candidates: list[str] = []
    if env:
        candidates.append(str(env.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip())
    if row_session:
        candidates.append(str(row_session).strip())
    if transcript_path:
        tp = Path(transcript_path)
        if tp.name == "transcript.jsonl" and len(tp.parents) >= 3 and tp.parents[1].name == ".system_generated":
            candidates.append(tp.parents[2].name)
        elif tp.suffix == ".db":
            candidates.append(tp.stem)
    for cand in candidates:
        if not cand or cand == "?":
            continue
        if not cur:
            cur = cand
        elif cand.lower().startswith(cur.lower()) and len(cand) > len(cur):
            cur = cand
    return cur


def _supports_effort(model: str) -> bool:
    """Return False for models that reject --effort (e.g. gemini-4-hydrogen)."""
    return "hydrogen" not in str(model or "").lower()


def sanitize_cli_prompt(prompt: str) -> str:
    """Keep CLI prompt free of inner double quotes (PowerShell 5.1 splits args on inner quotes)."""
    return str(prompt or "").replace('"', "'")


def cli_argv(
    prompt: str,
    model: str,
    project: str | None = None,
    agy: str | None = None,
    effort: str | None = None,
) -> list[str]:
    """Build exact `agy` CLI argv for visible fresh session spawn (no --continue)."""
    exe = agy or bridge.find_agy() or "agy"
    argv = [exe]
    if project:
        argv += ["--project", str(project)]
    argv += [
        "--mode", "auto",
        "--dangerously-skip-permissions",
        "--model", model,
    ]
    chosen_effort = resolve_effort(effort)
    if _supports_effort(model) or effort is not None:
        argv += ["--effort", chosen_effort]
    if str(prompt or "").strip():
        argv += ["-i", sanitize_cli_prompt(prompt)]
    return argv


def _ps_quote(s: str) -> str:
    """Quote a string for PowerShell without literal newlines on the command line."""
    text = str(s).replace("\r\n", "\n").replace("\r", "\n")
    parts = ["'" + part.replace("'", "''") + "'" for part in text.split("\n")]
    joined = ' + "`n" + '.join(parts)
    # comma binds tighter than + in a PowerShell array: parenthesize so a multi-line arg stays ONE element
    return f"({joined})" if len(parts) > 1 else joined


def _window_title(title: str) -> str:
    t = str(title or "Antigravity job").strip()
    return t if t.lower().startswith(("agy:", "claude:")) else f"agy: {t}"


def launch_visible_argv(
    argv: list[str],
    title: str,
    *,
    cwd: str | None = None,
    over_ssh: bool = False,
    platform_name: str | None = None,
    which=shutil.which,
) -> tuple[list[str], dict]:
    """Build (launch_argv, popen_kwargs) for a visible terminal across Windows, Linux, macOS, and SSH/tmux."""
    import shlex

    plat = platform_name or sys.platform
    kw: dict = {}
    if cwd:
        kw["cwd"] = str(cwd)

    in_ssh = over_ssh or bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"))
    if in_ssh or (plat != "win32" and os.environ.get("TMUX")):
        tmux = which("tmux")
        if tmux:
            if os.environ.get("TMUX") and not in_ssh:
                return [tmux, "new-window", "-n", title[:30], *argv], kw
            sname = re.sub(r"[^A-Za-z0-9_-]+", "-", title)[:24] or "fk-agent"
            cmd_str = shlex.join(argv)
            if cwd:
                cmd_str = f"cd {shlex.quote(str(cwd))} && {cmd_str}"
            return [tmux, "new-session", "-d", "-s", sname, cmd_str], kw

    if plat == "win32":
        ps_exe = (
            which("pwsh.exe")
            or which("pwsh")
            or which("powershell.exe")
            or which("powershell")
            or "powershell.exe"
        )
        win_title = _window_title(title)
        inner_args = ", ".join(_ps_quote(a) for a in argv[1:])
        inner_cmd = f"$Host.UI.RawUI.WindowTitle = {_ps_quote(win_title)}; & {_ps_quote(argv[0])} @({inner_args})"
        encoded = base64.b64encode(inner_cmd.encode("utf-16-le")).decode("ascii")
        wd_part = f" -WorkingDirectory {_ps_quote(str(cwd))}" if cwd else ""
        outer_cmd = (
            f"$title = {_ps_quote(win_title)}; "
            f"$p = Start-Process -FilePath {_ps_quote(ps_exe)} "
            f"-ArgumentList @('-NoProfile', '-NoExit', '-EncodedCommand', {_ps_quote(encoded)}){wd_part} "
            "-WindowStyle Normal -PassThru; "
            "Start-Sleep -Milliseconds 300; "
            "try { (New-Object -ComObject WScript.Shell).AppActivate($p.Id) | Out-Null } catch {}"
        )
        return [ps_exe, "-NoProfile", "-Command", outer_cmd], kw

    if plat == "darwin":
        win_title = _window_title(title)
        cmd_str = shlex.join(argv)
        if cwd:
            cmd_str = f"cd {shlex.quote(str(cwd))} && {cmd_str}"
        escaped = cmd_str.replace("\\", "\\\\").replace('"', '\\"')
        escaped_title = win_title.replace("\\", "\\\\").replace('"', '\\"')
        script = (
            'tell application "Terminal"\n'
            "  activate\n"
            f'  set w to do script "{escaped}"\n'
            f'  set custom title of w to "{escaped_title}"\n'
            "end tell"
        )
        return ["osascript", "-e", script], kw

    # Linux / BSD visible terminal (titled agy: <title>)
    win_title = _window_title(title)
    for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"):
        tpath = which(term)
        if not tpath:
            continue
        if term == "gnome-terminal":
            return [tpath, "--title", win_title, "--", *argv], kw
        if term == "konsole":
            return [tpath, "-p", f"tabtitle={win_title}", "-e", *argv], kw
        if term == "xfce4-terminal":
            return [tpath, "--title", win_title, "-x", *argv], kw
        return [tpath, "-T", win_title, "-e", *argv], kw
    return argv, kw


def _compact_successor_label(successor_title: str, successor_id: str) -> str:
    """Build a short sidebar-friendly label for the successor session (e.g. `#22 17:08`)."""
    t = str(successor_title or "").strip()
    m = re.search(r"(#\d+\s+\d{2}:\d{2})\b", t)
    if m:
        return m.group(1)
    # Strip leading [MACHINE] tag if present
    t = re.sub(r"^\[[^\]]+\]\s*", "", t).strip()
    if t:
        if len(t) <= 32:
            return t
        cut = t[:32].rsplit(" ", 1)[0].strip()
        return cut or t[:32].strip()
    sid = str(successor_id or "").strip()
    return sid[:12] if sid else "successor"


def _superseded_title(old_title: str, successor_title: str, successor_id: str) -> str:
    """Prefix a rotated session's sidebar title so it is visibly marked obsolete/superseded."""
    clean_old = re.sub(
        r"^\[(?:SUPERSEDED|ROTATED|OBSOLETE)(?:\s*->\s*(?:\[[^\]]*\]|[^\]])*)?\]\s*",
        "",
        str(old_title or "").strip(),
        flags=re.I,
    )
    if not clean_old:
        clean_old = "Rotated session"
    label = _compact_successor_label(successor_title, successor_id)
    out = f"[SUPERSEDED -> {label}] {clean_old}"
    return out[:140].rstrip()


def _mark_old_conversation_superseded(
    base_url: str,
    csrf: str,
    post,
    old_id: str,
    old_info: dict | None,
    successor_title: str,
    successor_id: str,
    fallback_title: str = "",
) -> dict:
    """Rename and unpin the rotated predecessor in the IDE sidebar; return old and superseded sidebar titles."""
    if not old_id:
        return {}
    conv_data = (old_info or {}).get("conversation") or (old_info or {})
    ann = conv_data.get("annotations") or {}
    st = conv_data.get("state") or {}
    old_title = str(ann.get("title") or st.get("summary") or fallback_title or old_id[:8]).strip()
    new_title = _superseded_title(old_title, successor_title, successor_id)
    try:
        user_tags = list(ann.get("tags") or [])
        if "superseded" not in user_tags:
            user_tags.append("superseded")
        post(
            f"{base_url}/UpdateConversation",
            {
                "conversationId": old_id,
                "annotations": {"title": new_title, "pinned": False, "tags": user_tags},
            },
            csrf,
        )
    except Exception:  # noqa: BLE001
        pass
    return {"old_title": old_title, "superseded_title": new_title}


def start_session(
    title: str,
    *,
    brief_path: str | None = None,
    session_id: str | None = None,
    transcript_path: str | None = None,
    done: str = "",
    next_: str = "",
    not_verified: str = "-",
    learned: str = "",
    job_id: str | None = None,
    plan_file: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    session_mode: str = "1",
    surface: str = "auto",
    project_id: str | None = None,
    pin: bool = True,
    cwd: str | None = None,
    env: dict | None = None,
    http_post=None,
    popen=None,
    grace: float = START_GRACE,
    now: float | None = None,
) -> dict:
    """Atomically hand over and spawn a fresh visible Antigravity Economy-mode successor session."""
    from ..tokens import rotate, session_cost as sc

    e = os.environ if env is None else env
    old_id = _resolve_full_old_id(
        str(session_id or e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip(),
        transcript_path=transcript_path,
        env=e,
    )
    numbered = _numbered_title(title, now=now)
    chosen_model = resolve_model(model, session_id=old_id, transcript_path=transcript_path, env=e, rotation=True)
    chosen_effort = resolve_effort(effort)

    # Step B: Handover + Original Plan snapshot + idempotent reserve_launch
    note_path = None
    scope_plan = None
    brief_text = ""
    reserved = False
    ho_old_title = ""
    if brief_path:
        bp = Path(brief_path)
        if not bp.is_file():
            raise FileNotFoundError(f"brief file not found: {brief_path}")
        brief_text = bp.read_text(encoding="utf-8")
        for line in brief_text.splitlines():
            if line.startswith("Work ID: ") and not job_id:
                job_id = line.removeprefix("Work ID: ").strip()
            elif line.startswith("Handoff note: ") and not note_path:
                note_path = line.removeprefix("Handoff note: ").strip()
            elif line.startswith("Approved plan (governance reference): ") and not scope_plan:
                scope_plan = line.removeprefix("Approved plan (governance reference): ").split(" (SHA-256")[0].strip()
            elif line.startswith("Before taking action read the complete approved plan at ") and not scope_plan:
                scope_plan = line.removeprefix("Before taking action read the complete approved plan at ").split(". ")[0].strip()
        if job_id and note_path:
            if not rotate.reserve_launch(job_id, note_path):
                return {
                    "ok": True,
                    "already_launched": True,
                    "old_session": old_id,
                    "job_id": job_id,
                    "note": note_path,
                    "message": f"Launch already reserved for work {job_id} ({note_path}).",
                }
            reserved = True
    else:
        if not str(done or "").strip() or not str(next_ or "").strip():
            raise ValueError("start_session requires either --brief or both --done and --next")
        target = transcript_path or old_id
        ho = None
        if target:
            try:
                ho = rotate.handover(
                    target, numbered, next_, done=done, not_verified=not_verified or "-",
                    now=now, job_id=job_id, plan_file=plan_file, cwd=cwd, learned=learned,
                )
            except FileNotFoundError:
                ho = None
        if ho is not None:
            brief_text = ho["brief"]
            note_path = ho["note"]
            job_id = ho.get("job_id") or job_id
            scope_plan = ho.get("scope_plan") or plan_file
            ho_old_title = str((ho.get("row") or {}).get("title") or "").strip()
            old_id = _resolve_full_old_id(
                old_id,
                transcript_path=transcript_path,
                row_session=(ho.get("row") or {}).get("session"),
                env=e,
            )
            if job_id and note_path:
                if not rotate.reserve_launch(job_id, note_path):
                    return {
                        "ok": True,
                        "already_launched": True,
                        "old_session": old_id,
                        "job_id": job_id,
                        "note": note_path,
                        "message": f"Launch already reserved for work {job_id} ({note_path}).",
                    }
                reserved = True
        else:
            brief_text = (
                f'You are continuing "{numbered}". Do NOT start over.\n'
                f"Working folder: {cwd or os.getcwd()}\n"
                f"Done: {done}\nNext: {next_}\nNOT verified: {not_verified or '-'}\n"
                f"SESSION TITLE: {numbered}\n"
            ) + reads.brief_section(None, learned)
            if plan_file:
                scope_plan = plan_file

    full_prompt = _build_goal_prompt(
        brief_text, job_id=job_id, note=note_path, scope_plan=scope_plan, session_mode=session_mode
    )

    # Determine surface
    ls_addr = str(e.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = str(e.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    surf = str(surface or "auto").strip().lower()
    if surf not in ("auto", "ide", "cli"):
        raise ValueError(f"surface must be auto, ide, or cli; got {surface!r}")
    if surf == "auto":
        surf = "ide" if (ls_addr and csrf and not _runs_in_terminal(old_id, transcript_path)) else "cli"

    if surf == "ide":
        if not ls_addr or not csrf:
            raise ValueError("IDE surface requires ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN")
        host, port = validate_ls_address(ls_addr)
        base_url = f"http://{host}:{port}/product.v1.ConversationService"
        post = http_post or _http_post_json

        proj = str(project_id or e.get("ANTIGRAVITY_PROJECT_ID") or "").strip()
        env_id = str(e.get("ANTIGRAVITY_ENVIRONMENT_ID") or "").strip()
        old_info: dict = {}
        if old_id:
            try:
                old_info = post(f"{base_url}/GetConversation", {"conversationId": old_id}, csrf) or {}
                md = (old_info.get("conversation") or old_info).get("metadata") or {}
                if not proj:
                    proj = str(md.get("projectId") or "").strip()
                if not env_id:
                    env_id = str(md.get("environmentId") or "").strip()
            except Exception:  # noqa: BLE001
                pass

        tags = ["fieldkit-rotate", "economy", "goal"]
        if job_id:
            tags.append(f"job:{job_id}")
        create_body = {
            "title": numbered,
            "model": _ide_model(chosen_model),
            "tags": tags,
            "prompt": [{"text": full_prompt}],
        }
        if proj:
            create_body["projectId"] = proj
            if env_id:
                create_body["environmentId"] = env_id
        try:
            created = post(f"{base_url}/CreateConversation", create_body, csrf)
        except Exception:
            if reserved and job_id and note_path:
                rotate.release_launch(job_id, note_path)
            raise
        conv_obj = created.get("conversation") or created
        new_id = str(conv_obj.get("id") or conv_obj.get("conversationId") or "").strip()
        if not new_id:
            if reserved and job_id and note_path:
                rotate.release_launch(job_id, note_path)
            raise RuntimeError(f"CreateConversation returned no conversation id: {created}")

        # Pin at top of left sidebar (explicitly unarchived so it is always visible)
        post(
            f"{base_url}/UpdateConversation",
            {"conversationId": new_id, "annotations": {"title": numbered, "pinned": bool(pin), "archived": False}},
            csrf,
        )

        # Verify alive and visible in the workspace sidebar list
        check = post(f"{base_url}/GetConversation", {"conversationId": new_id}, csrf)
        check_conv = check.get("conversation") or check
        check_md = check_conv.get("metadata") or {}
        actual_proj = str(check_md.get("projectId") or proj).strip()
        actual_env = str(check_md.get("environmentId") or env_id).strip()
        state_obj = check_conv.get("state") or check.get("state") or {}
        run_state = str(state_obj.get("runState") or "RUN_STATE_RUNNING")
        if run_state not in ("RUN_STATE_RUNNING", "RUN_STATE_IDLE"):
            raise RuntimeError(f"successor conversation {new_id} is not running (runState={run_state})")

        visible_in_sidebar = None
        try:
            list_req: dict = {"pageSize": 50, "includeArchived": False}
            if actual_proj:
                list_req["projectId"] = actual_proj
            listed = post(f"{base_url}/ListConversations", list_req, csrf) or {}
            if isinstance(listed, dict) and "conversations" in listed:
                visible_in_sidebar = any(
                    str((c or {}).get("id") or (c or {}).get("conversationId") or "") == new_id
                    for c in (listed.get("conversations") or [])
                )
        except Exception:  # noqa: BLE001
            visible_in_sidebar = None

        # Mark rotated predecessor clearly as [SUPERSEDED -> ...] and unpin in sidebar
        sup = _mark_old_conversation_superseded(
            base_url, csrf, post, old_id, old_info, numbered, new_id, fallback_title=ho_old_title
        )
        old_title = str(sup.get("old_title") or ho_old_title or "").strip()
        superseded_title = str(sup.get("superseded_title") or "").strip()
        close_label = superseded_title or old_title or (old_id[:8] if old_id else "current tab")
        close_tab_hint = (
            f"Close tab: {close_label} ({old_id[:8]})" if old_id else f"Close tab: {close_label}"
        )

        _write_successor_mode(new_id, session_mode, chosen_model, effort=chosen_effort)
        rot_rec = {
            "old_session": old_id,
            "old_title": old_title,
            "superseded_title": superseded_title,
            "close_tab_hint": close_tab_hint,
            "successor": new_id,
            "pid": None,
            "model": chosen_model,
            "effort": chosen_effort,
            "title": numbered,
            "where": f"IDE conversation {numbered}",
            "open_hint": f"open Antigravity > Agent panel > conversation {numbered}",
            "note": str(note_path or ""),
            "job_id": job_id or "",
            "scope_plan": str(scope_plan or ""),
            "surface": "ide",
            "project_id": actual_proj,
            "environment_id": actual_env,
            "visible_in_sidebar": visible_in_sidebar,
            "pinned": bool(pin),
            "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now or time.time())),
        }
        _mark_rotated(old_id, rot_rec)
        return {"ok": True, "session_mode": session_mode, "run_state": run_state, **rot_rec}

    # CLI surface (`agy` visible tab/window)
    briefs_dir = rotate.state_dir() / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(title or "rotate")).strip("-._")[:40] or "rotate"
    bfile = briefs_dir / f"agy-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now or time.time()))}-{slug}.md"
    bfile.write_text(full_prompt, encoding="utf-8")

    from ..tokens import rotate_window
    proj_arg = project_id or cwd or os.getcwd()
    launch_id = f"fk-launch-{uuid.uuid4().hex}"
    argv = cli_argv(f"{full_prompt}\n\nLaunch ID: {launch_id}", chosen_model, project=proj_arg, effort=effort)
    started = time.time()
    try:
        proc = _spawn_cli_process(argv, numbered, proj_arg, popen=popen, grace=grace)
        new_id = rotate_window.wait_for(lambda: rotate_window.agy_session(bridge.home(), launch_id, started))
        if not new_id:
            raise RuntimeError(f"the new agy session wrote no record in {rotate_window.CONFIRM_S} s. This session is not "
                               f"locked: go on here, and close the window \"{_window_title(numbered)}\" if it is open")
    except Exception:
        if reserved and job_id and note_path:
            rotate.release_launch(job_id, note_path)
        raise
    sup: dict = {}
    if old_id and ls_addr and csrf:
        try:
            host, port = validate_ls_address(ls_addr)
            base_url = f"http://{host}:{port}/product.v1.ConversationService"
            post = http_post or _http_post_json
            cli_old_info = post(f"{base_url}/GetConversation", {"conversationId": old_id}, csrf) or {}
            sup = _mark_old_conversation_superseded(
                base_url, csrf, post, old_id, cli_old_info, numbered, new_id, fallback_title=ho_old_title
            )
        except Exception:  # noqa: BLE001
            pass
    old_title = str(sup.get("old_title") or ho_old_title or "").strip()
    superseded_title = str(sup.get("superseded_title") or (_superseded_title(old_title, numbered, new_id) if old_title else "")).strip()
    close_label = superseded_title or old_title or (old_id[:8] if old_id else "current tab")
    close_tab_hint = (
        f"Close tab: {close_label} ({old_id[:8]})" if old_id else f"Close tab: {close_label}"
    )
    _write_successor_mode(new_id, session_mode, chosen_model, effort=chosen_effort)
    rot_rec = {
        "old_session": old_id,
        "old_title": old_title,
        "superseded_title": superseded_title,
        "close_tab_hint": close_tab_hint,
        "successor": new_id,
        "pid": getattr(proc, "pid", None),
        "model": chosen_model,
        "effort": chosen_effort,
        "title": numbered,
        "where": f"window {_window_title(numbered)}",
        "note": str(note_path or ""),
        "brief_file": str(bfile),
        "job_id": job_id or "",
        "scope_plan": str(scope_plan or ""),
        "surface": "cli",
        "pinned": False,
        "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now or time.time())),
    }
    _mark_rotated(old_id, rot_rec)
    return {"ok": True, "session_mode": session_mode, "argv": argv, **rot_rec}


def _spawn_cli_process(argv: list[str], title: str, cwd: str, *, popen=None, grace: float = START_GRACE,
                       sleep=time.sleep, clock=time.monotonic):
    """Launch a visible `agy` CLI process and verify it survives the startup grace window."""
    if popen is not None:
        proc = popen(argv)
    else:
        launch_argv, kw = launch_visible_argv(argv, title, cwd=cwd)
        proc = fkproc.Popen(launch_argv, **kw)
    # G19.308: poll for the fact (the process is alive) instead of sleeping the whole grace window: a queue of
    # launches waited START_GRACE once per job. A process that lived LIVE_ENOUGH seconds has started; one that
    # exits sooner is read below.
    end = clock() + min(grace, LIVE_ENOUGH)
    while grace > 0 and proc.poll() is None and clock() < end:
        sleep(0.05)
    if proc.poll() not in (None, 0):
        raise RuntimeError(f"agy CLI exited immediately with code {proc.returncode}")
    return proc


def open_side_sessions(
    titles: list[str],
    *,
    prompt: str = "",
    exact_title: bool = False,
    model: str | None = None,
    effort: str | None = None,
    session_mode: str = "1",
    surface: str = "auto",
    project_id: str | None = None,
    cwd: str | None = None,
    pin: bool = True,
    replace_ids: list[str] | None = None,
    delete_old: bool = False,
    goal: bool = True,
    tags: list[str] | None = None,
    env: dict | None = None,
    http_post=None,
    popen=None,
    grace: float = START_GRACE,
    now: float | None = None,
) -> dict:
    """Open one or more fresh, visible Antigravity IDE or `agy` CLI sessions without rotating or replacing the caller.

    Optionally retires inactive/full-context IDE sessions via `--replace` (archives and unpins by default,
    or deletes via `DeleteConversation` when `delete_old=True`), replacing them with fresh 0-context sessions.
    """
    e = os.environ if env is None else env
    ls_addr = str(e.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = str(e.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    surf = str(surface or "auto").strip().lower()
    if surf not in ("auto", "ide", "cli"):
        raise ValueError(f"surface must be auto, ide, or cli; got {surface!r}")
    if surf == "auto":
        surf = "ide" if (ls_addr and csrf) else "cli"

    clean_titles = [str(t or "").strip() for t in (titles or []) if str(t or "").strip()]
    if not clean_titles:
        raise ValueError("open_side_sessions requires at least one non-empty --title")

    chosen_model = resolve_model(model, env=e)
    chosen_effort = resolve_effort(effort)
    prompt_text = str(prompt or "").strip()

    if surf == "cli":
        if replace_ids:
            raise ValueError("--replace is only supported on IDE surface")
        final_prompt = ""
        if prompt_text:
            final_prompt = _build_goal_prompt(prompt_text, session_mode=session_mode) if goal else prompt_text
        proj_arg = project_id or cwd or os.getcwd()
        opened: list[dict] = []
        briefs_dir = None
        if final_prompt:
            from ..tokens import rotate
            briefs_dir = rotate.state_dir() / "briefs"
            briefs_dir.mkdir(parents=True, exist_ok=True)
        for raw_title in clean_titles:
            final_title = raw_title if exact_title else _numbered_title(raw_title, now=now)
            if briefs_dir is not None:
                slug = re.sub(r"[^A-Za-z0-9._-]+", "-", final_title).strip("-._")[:40] or "side"
                bfile = briefs_dir / f"agy-side-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now or time.time()))}-{slug}.md"
                bfile.write_text(final_prompt, encoding="utf-8")
            argv = cli_argv(final_prompt, chosen_model, project=proj_arg, effort=effort)
            proc = _spawn_cli_process(argv, final_title, proj_arg, popen=popen, grace=grace)
            new_id = f"agy-cli-{getattr(proc, 'pid', int(time.time()))}"
            _write_successor_mode(new_id, session_mode, chosen_model, effort=chosen_effort)
            opened.append(
                {
                    "id": new_id,
                    "pid": getattr(proc, "pid", None),
                    "title": final_title,
                    "model": chosen_model,
                    "effort": chosen_effort,
                    "pinned": False,
                    "idle": not bool(final_prompt),
                    "cwd": proj_arg,
                    "where": f"window {_window_title(final_title)}",
                    "argv": argv,
                }
            )
        return {
            "ok": True,
            "surface": "cli",
            "mode": "side",
            "model": chosen_model,
            "effort": chosen_effort,
            "session_mode": session_mode,
            "sessions": opened,
            "retired": [],
        }

    if not ls_addr or not csrf:
        raise ValueError("IDE side sessions require ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN")
    host, port = validate_ls_address(ls_addr)
    base_url = f"http://{host}:{port}/product.v1.ConversationService"
    post = http_post or _http_post_json

    caller_id = str(e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
    clean_replace = [str(r or "").strip() for r in (replace_ids or []) if str(r or "").strip()]
    for rid in clean_replace:
        if caller_id and rid == caller_id:
            raise ValueError(f"refusing to replace the active caller conversation {rid!r}")

    proj = str(project_id or e.get("ANTIGRAVITY_PROJECT_ID") or "").strip()
    env_id = str(e.get("ANTIGRAVITY_ENVIRONMENT_ID") or "").strip()
    probe_id = clean_replace[0] if clean_replace else caller_id
    if (not proj or not env_id) and probe_id:
        try:
            info = post(f"{base_url}/GetConversation", {"conversationId": probe_id}, csrf)
            md = (info.get("conversation") or info).get("metadata") or {}
            if not proj:
                proj = str(md.get("projectId") or "").strip()
            if not env_id:
                env_id = str(md.get("environmentId") or "").strip()
        except Exception:  # noqa: BLE001
            pass

    session_tags = list(tags) if tags else ["fieldkit-side", "economy"]
    ide_prompt = ""
    if prompt_text:
        ide_prompt = _build_goal_prompt(prompt_text, session_mode=session_mode) if goal else prompt_text
    opened = []
    for raw_title in clean_titles:
        final_title = raw_title if exact_title else _numbered_title(raw_title, now=now)
        create_body: dict = {
            "title": final_title,
            "model": _ide_model(chosen_model),
            "tags": session_tags,
        }
        if proj:
            create_body["projectId"] = proj
            if env_id:
                create_body["environmentId"] = env_id
        if ide_prompt:
            create_body["prompt"] = [{"text": ide_prompt}]
        created = post(f"{base_url}/CreateConversation", create_body, csrf)
        conv_obj = created.get("conversation") or created
        new_id = str(conv_obj.get("id") or conv_obj.get("conversationId") or "").strip()
        if not new_id:
            raise RuntimeError(f"CreateConversation returned no conversation id: {created}")
        post(
            f"{base_url}/UpdateConversation",
            {"conversationId": new_id, "annotations": {"title": final_title, "pinned": bool(pin), "archived": False}},
            csrf,
        )
        _write_successor_mode(new_id, session_mode, chosen_model, effort=chosen_effort)
        opened.append(
            {
                "id": new_id,
                "title": final_title,
                "model": chosen_model,
                "effort": chosen_effort,
                "pinned": bool(pin),
                "idle": not bool(ide_prompt),
                "project_id": proj,
            }
        )

    retired: list[dict] = []
    for rid in clean_replace:
        if delete_old:
            post(f"{base_url}/DeleteConversation", {"conversationId": rid}, csrf)
            retired.append({"id": rid, "action": "deleted"})
        else:
            post(
                f"{base_url}/UpdateConversation",
                {"conversationId": rid, "annotations": {"archived": True, "pinned": False}},
                csrf,
            )
            retired.append({"id": rid, "action": "archived"})

    return {
        "ok": True,
        "surface": "ide",
        "mode": "side",
        "model": chosen_model,
        "effort": chosen_effort,
        "session_mode": session_mode,
        "sessions": opened,
        "retired": retired,
    }


def format_started_line(res: dict) -> str:
    """Format the mandatory final STARTED status line."""
    surface = res.get("surface") or "cli"
    model = res.get("model") or "-"
    pid_val = res.get("pid")
    pid = str(pid_val) if pid_val is not None else "-"
    title = res.get("title") or "-"
    where = res.get("where") or ("IDE conversation" if surface == "ide" else "window")
    return f"STARTED: surface={surface} model={model} pid={pid} title={title} where={where}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fieldkit antigravity start-session")
    ap.add_argument("--title", action="append", required=True)
    ap.add_argument("--side", action="store_true", help="Open fresh visible IDE sidebar session(s) without rotating caller")
    ap.add_argument("--exact-title", action="store_true", help="Keep --title verbatim in --side mode (no machine/seq prefix)")
    ap.add_argument("--prompt", default="", help="Optional initial prompt for --side mode (omit for idle 0-context session)")
    ap.add_argument("--replace", action="append", dest="replace_ids", default=[], help="Retire old IDE conversation ID(s) when opening fresh 0-context --side session(s)")
    ap.add_argument("--delete-old", action="store_true", help="With --replace, permanently delete old conversation instead of archiving it")
    ap.add_argument("--brief", dest="brief_path")
    ap.add_argument("--session", dest="session_id")
    ap.add_argument("--transcript", dest="transcript_path")
    ap.add_argument("--done", default="")
    ap.add_argument("--next", dest="next_", default="")
    ap.add_argument("--not-verified", default="-")
    ap.add_argument("--learned", default="", help="what the files read taught: file, lines, finding")
    ap.add_argument("--job-id")
    ap.add_argument("--plan-file")
    ap.add_argument("--model")
    ap.add_argument("--effort", "--thinking", dest="effort", help="agy CLI reasoning effort (low|medium|high|xhigh|max)")
    ap.add_argument("--session-mode", default="1")
    ap.add_argument("--surface", default="auto", choices=("auto", "ide", "cli"))
    ap.add_argument("--project-id")
    ap.add_argument("--cwd")
    ap.add_argument("--no-pin", action="store_true")
    ap.add_argument("--json", action="store_true", dest="as_json")
    a = ap.parse_args(argv)
    try:
        use_side = bool(a.side or (a.prompt and not a.done and not a.next_ and not a.brief_path))
        if use_side:
            side_prompt = a.prompt
            if not side_prompt and a.brief_path:
                bp = Path(a.brief_path)
                if not bp.is_file():
                    raise FileNotFoundError(f"brief file not found: {a.brief_path}")
                side_prompt = bp.read_text(encoding="utf-8")
            res = open_side_sessions(
                a.title,
                prompt=side_prompt,
                exact_title=a.exact_title,
                model=a.model,
                effort=a.effort,
                session_mode=a.session_mode,
                surface=a.surface,
                project_id=a.project_id,
                cwd=a.cwd,
                pin=not a.no_pin,
                replace_ids=a.replace_ids,
                delete_old=a.delete_old,
            )
        else:
            res = start_session(
                a.title[0],
                brief_path=a.brief_path,
                session_id=a.session_id,
                transcript_path=a.transcript_path,
                done=a.done,
                next_=a.next_,
                not_verified=a.not_verified,
                learned=a.learned,
                job_id=a.job_id,
                plan_file=a.plan_file,
                model=a.model,
                effort=a.effort,
                session_mode=a.session_mode,
                surface=a.surface,
                project_id=a.project_id,
                cwd=a.cwd,
                pin=not a.no_pin,
            )
    except Exception as e:  # noqa: BLE001
        if a.as_json:
            print(json.dumps({"ok": False, "error": str(e)}))
        else:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1
    if a.as_json:
        print(json.dumps(res, ensure_ascii=False))
    elif res.get("mode") == "side":
        surf = res.get("surface", "ide")
        for s in res.get("sessions") or []:
            state_lbl = "idle" if s.get("idle") else "running"
            print(
                f"ANTIGRAVITY SIDE SESSION OPENED ({surf}): id={s['id']} "
                f"model={s['model']} effort={s.get('effort', '-')} "
                f"pinned={s['pinned']} state={state_lbl} title={s['title']}"
            )
        for r in res.get("retired") or []:
            print(f"RETIRED OLD SESSION: id={r['id']} action={r['action']}")
    elif res.get("already_launched"):
        print(f"ALREADY LAUNCHED: {res.get('message') or 'successor already reserved'}")
        if res.get("note"):
            print(f"NOTE: {res['note']}")
        print("NEXT: check `fieldkit rotate takeover` for the running successor.")
    else:
        print(
            f"ANTIGRAVITY SESSION STARTED ({res.get('surface')}): successor={res.get('successor')} "
            f"model={res.get('model')} mode={res.get('session_mode')} pinned={res.get('pinned')} "
            f"title={res.get('title')}"
        )
        if res.get("surface") == "ide":
            print(f"IDE conversation id: {res.get('successor')}")
            print(f"open Antigravity > Agent panel > conversation {res.get('title')}")
        if res.get("close_tab_hint"):
            print(res["close_tab_hint"])
        if res.get("note"):
            print(f"NOTE: {res['note']}")
        print("NEXT: stop this rotated session immediately; the successor is running.")
        print(format_started_line(res))
    return 0
