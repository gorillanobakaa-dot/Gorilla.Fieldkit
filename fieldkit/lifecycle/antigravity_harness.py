"""Antigravity Harness: unified deterministic IDE + agy CLI administration.

    fieldkit antigravity list [--include-archived] [--limit N] [--json]
    fieldkit antigravity archive ID [ID ...] [--unarchive] [--json]
    fieldkit antigravity delete ID [ID ...] --confirm [--backup] [--backup-dir DIR] [--json]
    fieldkit antigravity pin ID [ID ...] [--unpin] [--json]
    fieldkit antigravity audit [--workspace PATH] [--economy] [--json]
    fieldkit antigravity skills list|park|unpark [--name NAME ...] [--root PATH] [--json]
    fieldkit antigravity export [ARGS...]   (delegates to fieldkit session-review, defaulting --source antigravity)
    fieldkit antigravity dispatch [BRIEF] [--agent A] [--model M] [--thinking L] [--on PEER] [--dry-run] [--json]
    fieldkit antigravity sweep [ID ...] [--mark-superseded] [--archive-done] [--include-finished] [--check-gh] [--idle-minutes N] [--dry-run] [--revive ID] [--hours N] [--stale-hours N] [--json]
    fieldkit antigravity mark-superseded [--dry-run] [--limit N] [--json]
    fieldkit antigravity watchdog [--minutes N] [--json]

Security (THREAT MODEL):
- Strictly loopback-only (`127.0.0.1` / `::1`) via `session_start.validate_ls_address`; non-loopback is refused.
- Never mutates Antigravity settings or built-in directories; plugin toggles are emitted as direct
  `[<name>](customization://<dir>)` links for live UI toggling.
- `archive`, `delete`, and `sweep --revive/--archive-done` refuse to act on the active caller conversation
  (`ANTIGRAVITY_CONVERSATION_ID`).
- `delete` requires explicit `--confirm` because `DeleteConversation` is permanent; `--backup` exports private
  Markdown before deletion and aborts if export fails.
- `dispatch` checks `fieldkit models` quota/spend guards and hard lines before launching; fail-closed if blocked.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..antigravity import bridge, session_start

HARNESS_VERBS = (
    "list",
    "archive",
    "delete",
    "pin",
    "audit",
    "skills",
    "export",
    "dispatch",
    "sweep",
    "mark-superseded",
    "watchdog",
)
DISPATCH_AGENTS = ("claude", "codex", "kiro", "gorilla-opencode", "agy", "antigravity")


def _ls_endpoint(env: dict | None = None) -> tuple[str, str]:
    e = os.environ if env is None else env
    ls_addr = str(e.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = str(e.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    if not ls_addr or not csrf:
        raise ValueError("Antigravity IDE Language Server requires ANTIGRAVITY_LS_ADDRESS and ANTIGRAVITY_CSRF_TOKEN")
    host, port = session_start.validate_ls_address(ls_addr)
    return f"http://{host}:{port}", csrf


def _post_ls(url: str, body: dict, csrf: str, *, header_name: str = "x-antigravity-csrf-token", timeout: float = 15.0) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            header_name: csrf,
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


def list_conversations(
    *,
    include_archived: bool = False,
    limit: int = 50,
    env: dict | None = None,
    http_post=None,
    rotation: bool = True,
) -> dict:
    """List Antigravity IDE sidebar conversations via ConversationService/ListConversations. `rotation=False` skips the
    local rotation records (the archive guard needs only the server's facts)."""
    base, csrf = _ls_endpoint(env)
    post = http_post or session_start._http_post_json
    body = {"pageSize": max(1, min(int(limit), 100)), "includeArchived": bool(include_archived)}
    raw = post(f"{base}/product.v1.ConversationService/ListConversations", body, csrf)
    rows = []
    for c in raw.get("conversations") or []:
        ann = c.get("annotations") or {}
        st = c.get("state") or {}
        md = c.get("metadata") or {}
        title = str(ann.get("title") or st.get("summary") or "").strip()
        cid = str(c.get("id") or "")
        rot = session_start.is_rotated(cid) if cid and rotation else None
        rows.append(
            {
                "id": cid,
                "title": title,
                "run_state": str(st.get("runState") or ""),
                "pinned": bool(ann.get("pinned")),
                "archived": bool(ann.get("archived")),
                "update_time": str(st.get("updateTime") or ""),
                "project_id": str(md.get("projectId") or ""),
                "tags": list(ann.get("tags") or []),
                "rotated": bool(rot),
                "successor": str((rot or {}).get("successor") or ""),
                "successor_title": str((rot or {}).get("title") or ""),
            }
        )
    return {"ok": True, "count": len(rows), "conversations": rows}


def mark_superseded_conversations(
    *,
    limit: int = 50,
    dry_run: bool = False,
    env: dict | None = None,
    http_post=None,
) -> dict:
    """Mark rotated IDE sidebar conversations as `[SUPERSEDED -> ...]` and unpin them (never auto-archives)."""
    e = os.environ if env is None else env
    base, csrf = _ls_endpoint(e)
    post = http_post or session_start._http_post_json
    listed = list_conversations(include_archived=False, limit=limit, env=e, http_post=post)
    marked: list[dict] = []
    skipped: list[dict] = []
    for c in listed["conversations"]:
        if not c.get("rotated"):
            continue
        cid = c["id"]
        old_title = c["title"] or cid[:8]
        succ_id = c.get("successor") or ""
        succ_title = c.get("successor_title") or ""
        new_title = session_start._superseded_title(old_title, succ_title, succ_id)
        tags = list(c.get("tags") or [])
        needs_tag = "superseded" not in tags
        needs_rename = old_title != new_title
        needs_unpin = bool(c.get("pinned"))
        if not (needs_rename or needs_unpin or needs_tag):
            skipped.append({"id": cid, "title": old_title, "reason": "already-marked"})
            continue
        if needs_tag:
            tags.append("superseded")
        if not dry_run:
            post(
                f"{base}/product.v1.ConversationService/UpdateConversation",
                {
                    "conversationId": cid,
                    "annotations": {"title": new_title, "pinned": False, "tags": tags},
                },
                csrf,
            )
        marked.append(
            {
                "id": cid,
                "old_title": old_title,
                "new_title": new_title,
                "successor": succ_id,
                "successor_title": succ_title,
                "dry_run": bool(dry_run),
            }
        )
    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "checked": listed["count"],
        "marked_count": len(marked),
        "marked": marked,
        "skipped": skipped,
    }


def _check_not_caller(ids: list[str], env: dict | None = None) -> list[str]:
    e = os.environ if env is None else env
    caller = str(e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()
    clean = [str(i or "").strip() for i in ids if str(i or "").strip()]
    if not clean:
        raise ValueError("at least one conversation ID is required")
    for cid in clean:
        if caller and cid == caller:
            raise ValueError(f"refusing to modify the active caller conversation {cid!r}")
    return clean


def _check_archive_guard(ids, env=None, http_post=None):
    """The archive guard for Antigravity (G14.10): the Zero seat and a running conversation are never archived."""
    from . import nested
    from .archive_override import tail
    try:
        rows = {r["id"]: r for r in list_conversations(limit=100, env=env, http_post=http_post,
                                                         rotation=False)["conversations"]}
    except Exception as e:  # noqa: BLE001  no list, no facts: refuse (fail closed, G15.15: it once let Zero through)
        raise ValueError(tail("ARCHIVE REFUSED (fieldkit sessions-nested): the conversation list could not be read "
                              f"({type(e).__name__}: {str(e)[:160]}); without it the Zero seat and a running "
                              "conversation cannot be told apart")) from e
    caller = str((env if env is not None else os.environ).get("ANTIGRAVITY_CONVERSATION_ID") or "")
    for cid in ids:
        r = rows.get(cid)
        if r:
            why = nested.agent_verdict("antigravity", cid, caller, r.get("run_state", ""), r.get("update_time", ""),
                                       r.get("title", ""))
            if why:
                text = "ARCHIVE REFUSED (fieldkit sessions-nested): " + " | ".join(why)
                if not _override_passes("archive-nested", text, caller):    # G15.46: the override the line advertises
                    raise ValueError(tail(text))


def _override_passes(gate, text, caller):
    """True when a `fieldkit override` pass for `gate` (or the archive-gate group) lets this refused archive through.
    Logged and one use, like the tool router's gates. Any error: the refusal stands."""
    try:
        from ..autopilot import override
        return bool(override.allows(gate, text, {"tool_name": "archive_conversations", "session_id": caller}))
    except Exception:  # noqa: BLE001
        return False


def archive_conversations(
    ids: list[str],
    *,
    unarchive: bool = False,
    env: dict | None = None,
    http_post=None,
) -> dict:
    """Archive (and unpin) or unarchive Antigravity IDE sidebar conversations."""
    clean = _check_not_caller(ids, env=env)
    base, csrf = _ls_endpoint(env)
    post = http_post or session_start._http_post_json
    if not unarchive:
        _check_archive_guard(clean, env=env, http_post=http_post)
    results = []
    for cid in clean:
        annotations = {"archived": False} if unarchive else {"archived": True, "pinned": False}
        post(
            f"{base}/product.v1.ConversationService/UpdateConversation",
            {"conversationId": cid, "annotations": annotations},
            csrf,
        )
        results.append({"id": cid, "action": "unarchived" if unarchive else "archived"})
    return {"ok": True, "results": results}


def _default_backup_dir(home_dir: Path | None = None) -> Path:
    h = home_dir or bridge.home()
    return h / ".gemini" / "antigravity-backups"


def _export_conversation_markdown(cid: str, out_path: Path) -> int:
    return run_export([cid, "--out", str(out_path)])


def delete_conversations(
    ids: list[str],
    *,
    confirm: bool = False,
    backup: bool = False,
    backup_dir: str | Path | None = None,
    env: dict | None = None,
    http_post=None,
    exporter=None,
    home_dir: Path | None = None,
    now: float | None = None,
) -> dict:
    """Permanently delete Antigravity IDE sidebar conversations (requires confirm=True).

    When backup=True, exports every target conversation to private Markdown via
    `fieldkit antigravity export` before calling `DeleteConversation` (fail-closed on export error).
    """
    if not confirm:
        raise ValueError("permanent deletion requires --confirm (use `fieldkit antigravity archive` for reversible hiding)")
    clean = _check_not_caller(ids, env=env)
    base, csrf = _ls_endpoint(env)

    backups: dict[str, str] = {}
    if backup:
        bdir = Path(backup_dir) if backup_dir else _default_backup_dir(home_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now or time.time()))
        exp = exporter or _export_conversation_markdown
        for idx, cid in enumerate(clean):
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", cid).strip("._-")[:80] or "conv"
            out_path = bdir / f"antigravity-{safe}-{stamp}.md"
            if out_path.exists():
                out_path = bdir / f"antigravity-{safe}-{stamp}-{idx}.md"
            rc = exp(cid, out_path)
            if rc != 0 or (exporter is None and not out_path.is_file()):
                raise RuntimeError(f"backup export failed for {cid} (exit {rc}); aborting permanent deletion")
            backups[cid] = str(out_path)

    post = http_post or session_start._http_post_json
    results = []
    for cid in clean:
        post(f"{base}/product.v1.ConversationService/DeleteConversation", {"conversationId": cid}, csrf)
        item = {"id": cid, "action": "deleted"}
        if cid in backups:
            item["backup"] = backups[cid]
        results.append(item)
    out = {"ok": True, "results": results}
    if backups:
        out["backups"] = backups
    return out


def pin_conversations(
    ids: list[str],
    *,
    unpin: bool = False,
    env: dict | None = None,
    http_post=None,
) -> dict:
    """Pin or unpin Antigravity IDE sidebar conversations."""
    clean = [str(i or "").strip() for i in ids if str(i or "").strip()]
    if not clean:
        raise ValueError("at least one conversation ID is required")
    base, csrf = _ls_endpoint(env)
    post = http_post or session_start._http_post_json
    results = []
    for cid in clean:
        post(
            f"{base}/product.v1.ConversationService/UpdateConversation",
            {"conversationId": cid, "annotations": {"pinned": not unpin}},
            csrf,
        )
        results.append({"id": cid, "pinned": not unpin})
    return {"ok": True, "results": results}


def _skill_roots(root: str | None = None, home_dir: Path | None = None) -> list[Path]:
    h = home_dir or bridge.home()
    roots = [h / ".gemini" / "skills"]
    if root:
        roots.append(Path(root))
    return roots


def audit_bloat(
    *,
    workspace: str | None = None,
    economy: bool = False,
    env: dict | None = None,
    home_dir: Path | None = None,
    ls_post=None,
) -> dict:
    """Audit Antigravity IDE plugins, MCP servers, and user skills for context bloat.

    Never reads GetAllPlugins unfiltered into logs; summarizes counts and emits clickable
    `[<name>](customization://<dir>)` links for any enabled plugins.
    """
    h = home_dir or bridge.home()
    plugins_enabled: list[dict] = []
    plugins_disabled = 0
    ls_checked = False
    ls_error = ""

    e = os.environ if env is None else env
    ls_addr = str(e.get("ANTIGRAVITY_LS_ADDRESS") or "").strip()
    csrf = str(e.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip()
    if ls_addr and csrf:
        try:
            host, port = session_start.validate_ls_address(ls_addr)
            url = f"http://{host}:{port}/exa.language_server_pb.LanguageServerService/GetAllPlugins"
            payload: dict = {}
            if workspace:
                ws_uri = Path(workspace).resolve().as_uri()
                payload["workspaceUris"] = [ws_uri]
            post_fn = ls_post or (lambda u, b, c: _post_ls(u, b, c, header_name="x-codeium-csrf-token"))
            raw = post_fn(url, payload, csrf)
            ls_checked = True
            for p in raw.get("plugins") or []:
                disabled = bool(p.get("disabled"))
                if disabled:
                    plugins_disabled += 1
                    continue
                path_str = str(p.get("path") or "")
                parts = [seg for seg in path_str.replace("\\", "/").split("/") if seg]
                dir_id = parts[-1] if parts else str(p.get("name") or "")
                plugins_enabled.append(
                    {
                        "name": str(p.get("name") or dir_id),
                        "dir": dir_id,
                        "global": bool(p.get("isGlobal")),
                        "skills": len(p.get("skills") or []),
                        "mcp": len(p.get("mcpServers") or []),
                        "agents": len(p.get("agents") or []),
                        "rules": len(p.get("rules") or []),
                        "toggle_link": f"[{p.get('name') or dir_id}](customization://{dir_id})",
                    }
                )
        except Exception as err:  # noqa: BLE001
            ls_error = str(err)

    mcp_servers: list[str] = []
    mcp_path = h / ".gemini" / "config" / "mcp_config.json"
    if mcp_path.is_file():
        try:
            data = json.loads(mcp_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("mcpServers"), dict):
                mcp_servers = sorted(str(k) for k in data["mcpServers"].keys())
        except (OSError, ValueError):
            pass

    user_skills: list[dict] = []
    parked_skills: list[dict] = []
    for sroot in _skill_roots(None, home_dir=h):
        if sroot.is_dir():
            for child in sorted(sroot.iterdir()):
                if child.is_dir() and (child / "SKILL.md").is_file():
                    user_skills.append({"name": child.name, "path": str(child)})
        proot = sroot.parent / ".parked-skills"
        if proot.is_dir():
            for child in sorted(proot.iterdir()):
                if child.is_dir() and (child / "SKILL.md").is_file():
                    parked_skills.append({"name": child.name, "path": str(child)})

    findings: list[str] = []
    if economy:
        for p in plugins_enabled:
            findings.append(
                f"enabled plugin {p['name']} (skills={p['skills']} mcp={p['mcp']} agents={p['agents']}): "
                f"disable in UI via {p['toggle_link']}"
            )
        if mcp_servers:
            findings.append(f"global MCP servers active in mcp_config.json: {', '.join(mcp_servers)}")

    return {
        "ok": True,
        "ls_checked": ls_checked,
        "ls_error": ls_error,
        "plugins_enabled": plugins_enabled,
        "plugins_disabled_count": plugins_disabled,
        "mcp_servers": mcp_servers,
        "user_skills": user_skills,
        "parked_skills": parked_skills,
        "economy": bool(economy),
        "findings": findings,
    }


def manage_user_skills(
    action: str,
    *,
    names: list[str] | None = None,
    root: str | None = None,
    home_dir: Path | None = None,
) -> dict:
    """List, park, or unpark user-owned skills under ~/.gemini/skills or an explicit --root folder.

    Never touches Antigravity built-in or plugin directories.
    """
    if action not in ("list", "park", "unpark"):
        raise ValueError(f"skills action must be list, park, or unpark; got {action!r}")
    h = home_dir or bridge.home()
    sroot = Path(root) if root else (h / ".gemini" / "skills")
    proot = sroot.parent / ".parked-skills"

    if action == "list":
        active = sorted(c.name for c in sroot.iterdir() if c.is_dir() and (c / "SKILL.md").is_file()) if sroot.is_dir() else []
        parked = sorted(c.name for c in proot.iterdir() if c.is_dir() and (c / "SKILL.md").is_file()) if proot.is_dir() else []
        return {"ok": True, "root": str(sroot), "active": active, "parked": parked}

    want = [str(n or "").strip() for n in (names or []) if str(n or "").strip()]
    moved: list[dict] = []
    if action == "park":
        if not sroot.is_dir():
            return {"ok": True, "action": "park", "moved": []}
        targets = want or sorted(c.name for c in sroot.iterdir() if c.is_dir() and (c / "SKILL.md").is_file())
        proot.mkdir(parents=True, exist_ok=True)
        for name in targets:
            src = sroot / name
            dst = proot / name
            if not src.is_dir() or not (src / "SKILL.md").is_file():
                continue
            if dst.exists():
                raise FileExistsError(f"parked destination already exists: {dst}")
            shutil.move(str(src), str(dst))
            moved.append({"name": name, "from": str(src), "to": str(dst)})
        return {"ok": True, "action": "park", "moved": moved}

    if not proot.is_dir():
        return {"ok": True, "action": "unpark", "moved": []}
    targets = want or sorted(c.name for c in proot.iterdir() if c.is_dir() and (c / "SKILL.md").is_file())
    sroot.mkdir(parents=True, exist_ok=True)
    for name in targets:
        src = proot / name
        dst = sroot / name
        if not src.is_dir() or not (src / "SKILL.md").is_file():
            continue
        if dst.exists():
            raise FileExistsError(f"active skill destination already exists: {dst}")
        shutil.move(str(src), str(dst))
        moved.append({"name": name, "from": str(src), "to": str(dst)})
    return {"ok": True, "action": "unpark", "moved": moved}


def _parse_iso_ts(value: object) -> float | None:
    """Parse an ISO-8601 timestamp or numeric epoch into UTC epoch seconds, else None."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    raw = str(value).strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _resolve_dispatch_choice(
    agent: str | None,
    model: str | None,
    thinking: str | None,
    brief_text: str,
    *,
    on: str | None = None,
    models_mod=None,
    choice_mod=None,
) -> dict:
    """Validate coding agent, model, and reasoning via `fieldkit models`; fail closed if quota-blocked."""
    from . import choice as _choice, counsel, models as _models

    mmod = models_mod or _models
    cmod = choice_mod or _choice
    origin = "antigravity dispatch" + (f" --on {on}" if on else "")

    ag = str(agent).strip().lower() if agent else None
    if ag:
        if ag not in DISPATCH_AGENTS:
            raise ValueError(f"unsupported dispatch agent {agent!r}; allowed: {', '.join(DISPATCH_AGENTS)}")
        avail_ok, avail_why = mmod.agent_availability(ag, probe=True)
        if not avail_ok:
            raise ValueError(f"REFUSED: {avail_why}")

    vchk = mmod.validate_agent_choice(
        agent=ag,
        model=model,
        thinking=thinking,
        require_explicit=True,
        role="worker",
        origin=origin,
    )
    if not vchk.get("ok") and vchk.get("needs_choice"):
        kind = (counsel.work_kind(brief_text) or {}).get("kind") or "task"
        vchk = cmod.resolve(kind, origin=origin)
    if not vchk.get("ok"):
        raise ValueError(vchk.get("why") or "agent/model choice refused")
    return vchk


def dispatch_task(
    brief_path: str | None = None,
    *,
    agent: str | None = None,
    model: str | None = None,
    thinking: str | None = None,
    on: str | None = None,
    cwd: str | None = None,
    title: str | None = None,
    plan: str | None = None,
    wall: int = 0,
    accept: str | None = None,
    pin: bool = False,
    allow_expensive: bool = False,
    again: bool = False,
    surface: str = "auto",
    from_session: str | None = None,
    approve: bool = False,
    dry_run: bool = False,
    env: dict | None = None,
    models_mod=None,
    choice_mod=None,
    task_starter=None,
    side_opener=None,
    handoff_runner=None,
) -> dict:
    """I-50: Dispatch a brief/plan (or session handoff) to another coding agent locally or on a peer.

    Checks `fieldkit models` quota/spend guards and autopilot STOP hard lines; never bypasses owner model choice.
    """
    from ..autopilot import hardlines
    from . import brieflint, tasks

    if hardlines.STOP_FILE.exists():
        raise RuntimeError("autopilot STOP file is active; dispatch refused until `fieldkit autopilot resume`")

    e = os.environ if env is None else env
    if from_session and not brief_path:
        vchk = _resolve_dispatch_choice(
            agent, model, thinking, str(from_session), on=on, models_mod=models_mod, choice_mod=choice_mod
        )
        chosen_agent = vchk["agent"]
        chosen_model = vchk["model"]
        chosen_thinking = vchk["thinking"]
        provider = "opencode" if chosen_agent == "gorilla-opencode" else ("antigravity" if chosen_agent == "agy" else chosen_agent)
        argv = [str(from_session), "--provider", provider, "--model", chosen_model, "--thinking", chosen_thinking, "--json"]
        if dry_run or not approve:
            argv.append("--dry-run")
        else:
            argv.append("--approve")
        from .. import handoff
        rc = (handoff_runner or handoff.main)(argv)
        return {
            "ok": rc == 0,
            "how": "handoff",
            "dry_run": bool(dry_run or not approve),
            "rc": rc,
            "agent": chosen_agent,
            "model": chosen_model,
            "thinking": chosen_thinking,
            "from_session": str(from_session),
            "on": on or "here",
        }

    if not brief_path:
        raise ValueError("dispatch requires a brief/plan path (or --from-session ID)")
    bp = Path(brief_path)
    brief_text = bp.read_text(encoding="utf-8").strip() if bp.is_file() else ""
    if not brief_text:
        raise ValueError(f"no brief in {brief_path}")

    vchk = _resolve_dispatch_choice(
        agent, model, thinking, brief_text, on=on, models_mod=models_mod, choice_mod=choice_mod
    )
    chosen_agent = vchk["agent"]
    chosen_model = vchk["model"]
    chosen_thinking = vchk["thinking"]

    findings = brieflint.lint(brief_text, cwd or os.getcwd(), plan)
    refusals = [m for sev, m in findings if sev == "refuse"]
    if refusals:
        raise ValueError("; ".join(refusals))

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "agent": chosen_agent,
            "model": chosen_model,
            "thinking": chosen_thinking,
            "on": on or "here",
            "brief": str(bp),
            "verdict": vchk.get("why", ""),
            "warnings": [m for sev, m in findings if sev == "warn"],
        }

    surf = str(surface or "auto").strip().lower()
    if surf not in ("auto", "ide", "cli"):
        raise ValueError(f"surface must be auto, ide, or cli; got {surface!r}")
    has_ls = bool(str(e.get("ANTIGRAVITY_LS_ADDRESS") or "").strip() and str(e.get("ANTIGRAVITY_CSRF_TOKEN") or "").strip())
    can_ide_model = chosen_model.lower() in session_start.MODEL_ALIASES
    if chosen_agent in ("antigravity", "agy") and not on:
        target_surf = None
        if (surf == "ide" or (surf == "auto" and chosen_agent == "antigravity" and has_ls)) and can_ide_model:
            target_surf = "ide"
        elif surf == "cli" or (surf == "auto" and chosen_agent == "agy"):
            target_surf = "cli"
        if target_surf:
            job_title = title or brief_text.splitlines()[0][:100]
            res = (side_opener or session_start.open_side_sessions)(
                [job_title],
                prompt=brief_text,
                model=chosen_model,
                effort=chosen_thinking,
                surface=target_surf,
                cwd=cwd,
                env=e,
                tags=["fieldkit-dispatch", "economy"],
            )
            return {
                "ok": True,
                "how": f"antigravity {target_surf} side-session",
                "agent": chosen_agent,
                "model": chosen_model,
                "thinking": chosen_thinking,
                "on": "here",
                "brief": str(bp),
                **res,
            }

    rec = (task_starter or tasks.start)(
        str(bp),
        on=on,
        cwd=cwd,
        wall=wall,
        title=title,
        again=again,
        plan=plan,
        model=chosen_model,
        accept=accept,
        allow_expensive=allow_expensive,
        pin=True if pin or chosen_model else False,
        agent=chosen_agent,
        thinking=chosen_thinking,
        require_choice=False,
    )
    return {
        "ok": rec.get("status") == "started",
        "agent": chosen_agent,
        "model": chosen_model,
        "thinking": chosen_thinking,
        **rec,
    }


def _rotate_rows_by_id(ids: list[str], hours: float, rotate_checker=None) -> dict[str, dict]:
    if rotate_checker is not None:
        rows = rotate_checker(hours=hours) or []
        return {str(r.get("session") or ""): r for r in rows if r.get("session")}
    from ..tokens import rotate, session_cost as sc

    out: dict[str, dict] = {}
    try:
        for r in rotate.check(hours=hours, source="antigravity", archived=set()):
            if r.get("session"):
                out[str(r["session"])] = r
    except Exception:  # noqa: BLE001
        pass
    cfg = rotate.config()
    adapters = [sc.Antigravity()]
    for cid in ids:
        if cid in out:
            continue
        try:
            a, p = sc.resolve(cid, adapters)
            if a is not None:
                out[cid] = rotate.judged(rotate.measure(a, p), cfg)
        except Exception:  # noqa: BLE001
            continue
    return out


_PR_URL_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")


def _session_pr_urls(cid: str, home_dir: Path | None = None, max_bytes: int = 524_288) -> list[str]:
    """Return unique GitHub PR URLs mentioned in an Antigravity session's transcript tail (read-only, bounded)."""
    h = home_dir or bridge.home()
    found: list[str] = []
    seen: set[str] = set()
    for prod in ("antigravity", "antigravity-cli", "antigravity-ide"):
        tp = h.joinpath(".gemini", prod, "brain", cid, ".system_generated", "logs", "transcript.jsonl")
        if not tp.is_file():
            continue
        try:
            size = tp.stat().st_size
            with tp.open("rb") as fh:
                if size > max_bytes:
                    fh.seek(size - max_bytes)
                raw = fh.read().decode("utf-8", "replace")
        except OSError:
            continue
        for url in _PR_URL_RE.findall(raw):
            if url not in seen:
                seen.add(url)
                found.append(url)
    return found


def _merged_path():
    from ..core import settings
    return Path(settings.state_root()) / "state" / "antigravity" / "pr-merged.json"


def _merged_known() -> set:
    try:
        d = json.loads(_merged_path().read_text(encoding="utf-8"))
        return set(d) if isinstance(d, list) else set()
    except (OSError, ValueError):
        return set()


def _remember_merged(url: str) -> None:
    """A merged PR never becomes anything else: GitHub is not asked about it again on the next sweep."""
    try:
        known = _merged_known()
        known.add(url)
        p = _merged_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(sorted(known)[-5000:]), encoding="utf-8")
        from ..core import heldfile
        heldfile.replace(tmp, p, reopen=False)
    except OSError:
        pass


def _gh_pr_state(url: str) -> str | None:
    """Return uppercase GitHub PR state ('OPEN', 'MERGED', 'CLOSED') or None on error (fail-closed)."""
    from .. import proc as fkproc

    if url in _merged_known():
        return "MERGED"
    try:
        r = fkproc.run(["gh", "pr", "view", url, "--json", "state", "-q", ".state"], capture_output=True, text=True, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    if r.returncode != 0:
        return None
    val = (r.stdout or "").strip().upper()
    if val == "MERGED":
        _remember_merged(url)
    return val if val in ("OPEN", "MERGED", "CLOSED") else None


def sweep_sessions(
    ids: list[str] | None = None,
    *,
    include_archived: bool = False,
    limit: int = 50,
    hours: float = 168.0,
    stale_hours: float = 24.0,
    idle_minutes: float = 10.0,
    mark_superseded: bool = False,
    archive_done: bool = False,
    include_finished: bool = False,
    check_gh: bool = False,
    dry_run: bool = False,
    revive_id: str | None = None,
    title: str | None = None,
    model: str | None = None,
    env: dict | None = None,
    home_dir: Path | None = None,
    http_post=None,
    rotate_checker=None,
    side_opener=None,
    pr_urls_fn=None,
    pr_state_fn=None,
    now: float | None = None,
) -> dict:
    """Combine `ListConversations` + `rotate check` to classify idle ROTATE / stale / finished IDE sessions.

    Supports `--archive-done` (archives specified or actionable idle sessions), `--include-finished` + `--check-gh`
    (also classifies recent idle sessions >= `--idle-minutes` with 0 open GitHub PRs as `finished-idle`, fail-closed),
    `--dry-run` (previews `would_archive` without mutating), and `--revive ID` (retires old session and opens a fresh
    0-context sidebar successor).
    """
    e = os.environ if env is None else env
    now_ts = time.time() if now is None else float(now)
    caller_id = str(e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()

    listed = list_conversations(include_archived=include_archived, limit=limit, env=e, http_post=http_post)
    convs = listed["conversations"]
    rot_map = _rotate_rows_by_id([c["id"] for c in convs], hours=hours, rotate_checker=rotate_checker)
    pr_cache: dict[str, str | None] = {}
    state_reader = pr_state_fn or _gh_pr_state
    url_reader = pr_urls_fn or (lambda cid: _session_pr_urls(cid, home_dir=home_dir))

    rows: list[dict] = []
    by_id: dict[str, dict] = {}
    for c in convs:
        cid = c["id"]
        rr = rot_map.get(cid) or {}
        level = str(rr.get("level") or "UNKNOWN")
        ctx_last = int(rr.get("context_last") or 0)
        upd_ts = _parse_iso_ts(c.get("update_time"))
        idle_hours = round((now_ts - upd_ts) / 3600.0, 2) if upd_ts is not None and now_ts >= upd_ts else None
        idle_mins = ((now_ts - upd_ts) / 60.0) if upd_ts is not None and now_ts >= upd_ts else None
        is_caller = bool(caller_id and cid == caller_id)
        is_idle = c["run_state"] == "RUN_STATE_IDLE"
        is_rotate = level == "ROTATE"
        is_stale = idle_hours is not None and idle_hours >= float(stale_hours)
        open_prs: list[str] = []
        unverified_prs: list[str] = []

        if is_caller:
            status = "caller"
        elif c["archived"]:
            status = "archived"
        elif c.get("rotated"):
            status = "superseded"
        elif not is_idle:
            status = "running"
        elif is_rotate:
            status = "rotate-idle"
        elif is_stale:
            status = "stale-idle"
        elif include_finished and idle_mins is not None and idle_mins >= float(idle_minutes):
            urls = list(url_reader(cid) or [])
            if check_gh and urls:
                for u in urls:
                    if u not in pr_cache:
                        try:
                            pr_cache[u] = state_reader(u)
                        except Exception:  # noqa: BLE001
                            pr_cache[u] = None
                    st = pr_cache[u]
                    if st == "OPEN":
                        open_prs.append(u)
                    elif st not in ("MERGED", "CLOSED"):
                        unverified_prs.append(u)
                if open_prs:
                    status = "open-pr"
                elif unverified_prs:
                    status = "idle"
                else:
                    status = "finished-idle"
            elif urls and not check_gh:
                status = "idle"
            else:
                status = "idle"          # G14.47: no PR to read and no proof of an end: quiet time alone archives nothing
        elif level == "WARN":
            status = "warn-idle"
        else:
            status = "idle"

        actionable = (
            (not is_caller)
            and (not c["archived"])
            and status in ("superseded", "rotate-idle", "finished-idle")   # stale-idle is reported, never archived by the clock
        )
        row = {
            **c,
            "level": level,
            "context_last": ctx_last,
            "idle_hours": idle_hours,
            "sweep_status": status,
            "actionable": actionable,
            "is_caller": is_caller,
            "open_prs": open_prs,
            "unverified_prs": unverified_prs,
        }
        rows.append(row)
        by_id[cid] = row

    revived = None
    if revive_id and not dry_run:
        rid = _check_not_caller([revive_id], env=e)[0]
        old_row = by_id.get(rid) or {}
        revive_title = str(title or old_row.get("title") or f"Revived {rid[:8]}").strip()
        revived = (side_opener or session_start.open_side_sessions)(
            [revive_title],
            exact_title=bool(title),
            model=model,
            project_id=old_row.get("project_id") or None,
            replace_ids=[rid],
            delete_old=False,
            env=e,
            http_post=http_post,
            now=now_ts,
        )

    marked_superseded: list[dict] = []
    if mark_superseded and not dry_run:
        marked_superseded = mark_superseded_conversations(limit=limit, env=e, http_post=http_post)["marked"]

    archived: list[dict] = []
    would_archive: list[dict] = []
    if archive_done:
        targets = _check_not_caller(ids, env=e) if ids else [r["id"] for r in rows if r["actionable"]]
        if dry_run:
            would_archive = [
                {"id": tid, "sweep_status": (by_id.get(tid) or {}).get("sweep_status", "explicit"), "title": (by_id.get(tid) or {}).get("title", "")}
                for tid in targets
            ]
        elif targets:
            archived = archive_conversations(targets, env=e, http_post=http_post)["results"]

    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "count": len(rows),
        "candidates": sum(1 for r in rows if r["actionable"]),
        "sessions": rows,
        "marked_superseded": marked_superseded,
        "archived": archived,
        "would_archive": would_archive,
        "revived": revived,
    }


def watchdog_sessions(
    *,
    minutes: float = 15.0,
    limit: int = 50,
    env: dict | None = None,
    http_post=None,
    now: float | None = None,
) -> dict:
    """Detect pinned Antigravity IDE sessions that have been RUN_STATE_IDLE for >= `minutes`."""
    threshold = float(minutes)
    if threshold < 0:
        raise ValueError("--minutes must be >= 0")
    e = os.environ if env is None else env
    now_ts = time.time() if now is None else float(now)
    caller_id = str(e.get("ANTIGRAVITY_CONVERSATION_ID") or "").strip()

    listed = list_conversations(include_archived=False, limit=limit, env=e, http_post=http_post)
    silent: list[dict] = []
    for c in listed["conversations"]:
        cid = c["id"]
        if not c["pinned"] or c["archived"] or c["run_state"] != "RUN_STATE_IDLE":
            continue
        if caller_id and cid == caller_id:
            continue
        upd_ts = _parse_iso_ts(c.get("update_time"))
        if upd_ts is None:
            continue
        idle_min = max(0.0, (now_ts - upd_ts) / 60.0)
        if idle_min >= threshold:
            silent.append(
                {
                    **c,
                    "idle_minutes": round(idle_min, 1),
                    "follow_up": [
                        f'fieldkit antigravity send --conversation {cid} --prompt "Status check: report progress or finish."',
                        f"fieldkit antigravity sweep --revive {cid}",
                        f"fieldkit antigravity archive {cid}",
                        f"fieldkit antigravity pin {cid} --unpin",
                    ],
                }
            )
    return {
        "ok": len(silent) == 0,
        "threshold_minutes": threshold,
        "checked": listed["count"],
        "silent_count": len(silent),
        "silent": silent,
    }


def latest_conversation_id(home: Path | None = None) -> str:
    """The conversation ID whose transcript changed last (any Antigravity product folder), or ''."""
    h = home or Path.home()
    best, best_t = "", -1.0
    for tp in h.glob(".gemini/*/brain/*/.system_generated/logs/transcript*.jsonl"):
        try:
            t = tp.stat().st_mtime
        except OSError:
            continue
        if t > best_t:
            best, best_t = tp.parents[2].name, t
    return best


def run_export(argv: list[str]) -> int:
    """Delegate `fieldkit antigravity export ...` to `fieldkit session-review` (default --source antigravity)."""
    from .. import session_review

    args = list(argv)
    if args and args[0] in ("-h", "--help"):
        return session_review.main(["--help"])
    if not args or args[0] == "--latest" or args[0] == "--out" or args[0].startswith("--out="):
        # G14.29: no ID = the newest session, to the Desktop (a person has no export button in the GUI)
        args = [a for a in args if a != "--latest"]
        cid = latest_conversation_id()
        if not cid:
            print("no Antigravity session found under ~/.gemini/*/brain")
            return 1
        if not any(a == "--out" or a.startswith("--out=") for a in args):
            args += ["--out", str(Path.home() / "Desktop" / "exported.session.md")]
        args = ["export", cid, *args]
    if args[0] not in ("find", "export", "select", "guide"):
        args = ["export", *args]
    has_source = any(a == "--source" or a.startswith("--source=") for a in args)
    if not has_source and args[0] in ("find", "export", "select"):
        args = [*args, "--source", "antigravity"]
    return session_review.main(args)


def main(cmd: str, rest: list[str]) -> int:
    if cmd == "export":
        return run_export(rest)

    if cmd == "list":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity list")
        ap.add_argument("--include-archived", action="store_true")
        ap.add_argument("--limit", type=int, default=50)
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = list_conversations(include_archived=a.include_archived, limit=a.limit)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["conversations"]:
                pin_s = "pinned" if r["pinned"] else "-"
                arch_s = " archived" if r["archived"] else ""
                rot_s = f" -> {r['successor'][:8]}" if r.get("rotated") and r.get("successor") else (" rotated" if r.get("rotated") else "")
                print(f"{r['id']} | {r['run_state']:<17} | {pin_s:<6}{arch_s}{rot_s} | {r['title']}")
            print("NEXT: fieldkit antigravity mark-superseded  or  fieldkit antigravity archive ID")
        return 0

    if cmd == "mark-superseded":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity mark-superseded")
        ap.add_argument("--limit", type=int, default=50)
        ap.add_argument("--dry-run", action="store_true", help="Preview sidebar renames without calling UpdateConversation")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = mark_superseded_conversations(limit=a.limit, dry_run=a.dry_run)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            verb = "WOULD MARK" if a.dry_run else "MARKED"
            for m in res["marked"]:
                print(f"{verb}: {m['id']} -> {m['new_title']}")
            if not res["marked"]:
                print(f"ANTIGRAVITY SIDEBAR OK: 0 unmarked rotated session(s) (checked {res['checked']}, skipped {len(res['skipped'])})")
        return 0

    if cmd == "archive":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity archive")
        ap.add_argument("ids", nargs="+")
        ap.add_argument("--unarchive", action="store_true")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = archive_conversations(a.ids, unarchive=a.unarchive)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["results"]:
                print(f"{r['action'].upper()}: {r['id']}")
        return 0

    if cmd == "delete":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity delete")
        ap.add_argument("ids", nargs="+")
        ap.add_argument("--confirm", action="store_true")
        ap.add_argument("--backup", action="store_true", help="Export private Markdown backup before permanent deletion")
        ap.add_argument("--backup-dir", help="Destination folder for --backup Markdown exports")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = delete_conversations(a.ids, confirm=a.confirm, backup=a.backup, backup_dir=a.backup_dir)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["results"]:
                extra = f" (backup: {r['backup']})" if r.get("backup") else ""
                print(f"DELETED: {r['id']}{extra}")
        return 0

    if cmd == "pin":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity pin")
        ap.add_argument("ids", nargs="+")
        ap.add_argument("--unpin", action="store_true")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = pin_conversations(a.ids, unpin=a.unpin)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["results"]:
                print(f"{'PINNED' if r['pinned'] else 'UNPINNED'}: {r['id']}")
        return 0

    if cmd == "audit":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity audit")
        ap.add_argument("--workspace")
        ap.add_argument("--economy", action="store_true")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = audit_bloat(workspace=a.workspace, economy=a.economy)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(
                f"ANTIGRAVITY AUDIT: enabled_plugins={len(res['plugins_enabled'])} "
                f"disabled_plugins={res['plugins_disabled_count']} "
                f"mcp_servers={len(res['mcp_servers'])} "
                f"user_skills={len(res['user_skills'])} parked_skills={len(res['parked_skills'])}"
            )
            for p in res["plugins_enabled"]:
                print(
                    f"  ENABLED PLUGIN: {p['name']} (skills={p['skills']} mcp={p['mcp']} agents={p['agents']}) "
                    f"-> {p['toggle_link']}"
                )
            for s in res["mcp_servers"]:
                print(f"  MCP SERVER: {s}")
            if res["findings"]:
                print("NEXT: toggle unused plugins off via the customization:// links above, or park user skills with `fieldkit antigravity skills park`")
            else:
                print("NEXT: nothing to do")
        return 3 if res["findings"] else 0

    if cmd == "skills":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity skills")
        ap.add_argument("action", choices=("list", "park", "unpark"))
        ap.add_argument("--name", action="append", dest="names", default=[])
        ap.add_argument("--root")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = manage_user_skills(a.action, names=a.names, root=a.root)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            if a.action == "list":
                print(f"ACTIVE ({len(res['active'])}): {', '.join(res['active']) or '-'}")
                print(f"PARKED ({len(res['parked'])}): {', '.join(res['parked']) or '-'}")
            else:
                print(f"{a.action.upper()}: {len(res['moved'])} skill(s) moved")
                for m in res["moved"]:
                    print(f"  {m['name']}: {m['from']} -> {m['to']}")
        return 0

    if cmd == "dispatch":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity dispatch")
        ap.add_argument("brief", nargs="?", help="Path to brief or plan Markdown file")
        ap.add_argument("--agent", choices=DISPATCH_AGENTS, help="Target coding agent")
        ap.add_argument("--model", help="Target model (checked by fieldkit models)")
        ap.add_argument("--thinking", help="Reasoning/thinking level")
        ap.add_argument("--on", help="Peer device name over household cable link")
        ap.add_argument("--cwd", help="Working directory for the dispatched job")
        ap.add_argument("--title", help="Job title")
        ap.add_argument("--plan", help="Plan item ID (e.g. I50)")
        ap.add_argument("--wall", type=int, default=0, help="Minutes after which the job is stopped; 0 = never while it works")
        ap.add_argument("--accept", help="Acceptance command for reviewer gate")
        ap.add_argument("--pin", action="store_true")
        ap.add_argument("--allow-expensive", action="store_true")
        ap.add_argument("--again", action="store_true")
        ap.add_argument("--surface", default="auto", choices=("auto", "ide", "cli"))
        ap.add_argument("--from-session", help="Session ID to hand off via `fieldkit handoff`")
        ap.add_argument("--approve", action="store_true", help="Approve remote handoff launch when using --from-session")
        ap.add_argument("--dry-run", action="store_true", help="Validate quota/models and preview without launching")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        try:
            res = dispatch_task(
                a.brief,
                agent=a.agent,
                model=a.model,
                thinking=a.thinking,
                on=a.on,
                cwd=a.cwd,
                title=a.title,
                plan=a.plan,
                wall=a.wall,
                accept=a.accept,
                pin=a.pin,
                allow_expensive=a.allow_expensive,
                again=a.again,
                surface=a.surface,
                from_session=a.from_session,
                approve=a.approve,
                dry_run=a.dry_run,
            )
        except Exception as exc:  # noqa: BLE001
            if a.as_json:
                print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            else:
                print(f"DISPATCH REFUSED: {exc}")
            return 2
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        elif res.get("dry_run"):
            print(
                f"DRY RUN OK: agent={res['agent']} model={res['model']} thinking={res['thinking']} "
                f"on={res['on']} ({res.get('verdict') or 'validated'})"
            )
        else:
            print(
                f"DISPATCHED ({res.get('how', 'task')}): agent={res['agent']} model={res['model']} "
                f"on={res.get('on', 'here')} id={res.get('id') or (res.get('sessions') or [{}])[0].get('id', '-')}"
            )
        return 0 if res.get("ok") else 3

    if cmd == "sweep":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity sweep")
        ap.add_argument("ids", nargs="*", help="Optional conversation IDs to archive when --archive-done is set")
        ap.add_argument("--include-archived", action="store_true")
        ap.add_argument("--limit", type=int, default=50)
        ap.add_argument("--hours", type=float, default=168.0)
        ap.add_argument("--stale-hours", type=float, default=24.0)
        ap.add_argument("--idle-minutes", type=float, default=10.0, help="Min idle minutes before --include-finished marks a session finished-idle (default: 10)")
        ap.add_argument("--mark-superseded", action="store_true", help="Rename rotated sessions to [SUPERSEDED -> ...] and unpin without archiving")
        ap.add_argument("--archive-done", action="store_true", help="Archive finished/ROTATE/stale idle sessions")
        ap.add_argument("--include-finished", action="store_true", help="Also classify recent idle sessions (>= --idle-minutes) with 0 open PRs as finished-idle")
        ap.add_argument("--check-gh", action="store_true", help="Verify PRs mentioned in session transcripts against GitHub (fail-closed)")
        ap.add_argument("--dry-run", action="store_true", help="Preview would_archive without archiving or reviving")
        ap.add_argument("--revive", dest="revive_id", help="Retire ID and open a fresh 0-context sidebar successor")
        ap.add_argument("--title", help="Optional title override when using --revive")
        ap.add_argument("--model", help="Optional model when using --revive")
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = sweep_sessions(
            a.ids or None,
            include_archived=a.include_archived,
            limit=a.limit,
            hours=a.hours,
            stale_hours=a.stale_hours,
            idle_minutes=a.idle_minutes,
            mark_superseded=a.mark_superseded,
            archive_done=a.archive_done,
            include_finished=a.include_finished,
            check_gh=a.check_gh,
            dry_run=a.dry_run,
            revive_id=a.revive_id,
            title=a.title,
            model=a.model,
        )
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["sessions"]:
                ctx_k = f"{round(r['context_last'] / 1000)}k" if r["context_last"] else "-"
                age_s = f"{r['idle_hours']}h" if r["idle_hours"] is not None else "-"
                pr_note = f" [OPEN PRs: {len(r['open_prs'])}]" if r.get("open_prs") else ""
                print(
                    f"{r['id']} | {r['sweep_status']:<13} | {r['level']:<7} | ctx={ctx_k:<5} | idle={age_s:<7} | {r['title']}{pr_note}"
                )
            for item in res.get("would_archive") or []:
                print(f"WOULD ARCHIVE: {item['id']} ({item['sweep_status']}) | {item['title']}")
            for item in res["archived"]:
                print(f"ARCHIVED: {item['id']}")
            if res["revived"]:
                for s in res["revived"].get("sessions") or []:
                    print(f"REVIVED: old={a.revive_id} -> new={s['id']} ({s['title']})")
            if res["candidates"] and not a.archive_done and not a.revive_id:
                print(
                    f"NEXT: {res['candidates']} actionable session(s): "
                    "fieldkit antigravity sweep --archive-done --include-finished --check-gh --dry-run"
                )
            elif not res["candidates"]:
                print("NEXT: no actionable Antigravity IDE sessions")
        return 0

    if cmd == "watchdog":
        ap = argparse.ArgumentParser(prog="fieldkit antigravity watchdog")
        ap.add_argument("--minutes", type=float, default=15.0, help="Idle minutes threshold for pinned sessions (default: 15)")
        ap.add_argument("--limit", type=int, default=50)
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = watchdog_sessions(minutes=a.minutes, limit=a.limit)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            if not res["silent"]:
                print(f"ANTIGRAVITY WATCHDOG OK: 0 silent pinned session(s) >= {res['threshold_minutes']:g} min (checked {res['checked']})")
            else:
                print(f"ANTIGRAVITY WATCHDOG: {res['silent_count']} silent pinned session(s) idle >= {res['threshold_minutes']:g} min:")
                for s in res["silent"]:
                    print(f"  SILENT PINNED: {s['id']} | idle={s['idle_minutes']} min | {s['title']}")
                    for cmd_line in s["follow_up"]:
                        print(f"    NEXT: {cmd_line}")
        return 3 if res["silent"] else 0

    raise ValueError(f"unknown antigravity harness command: {cmd}")
