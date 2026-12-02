"""Antigravity Harness: unified deterministic IDE + agy CLI administration.

    fieldkit antigravity list [--include-archived] [--limit N] [--json]
    fieldkit antigravity archive ID [ID ...] [--unarchive] [--json]
    fieldkit antigravity delete ID [ID ...] --confirm [--json]
    fieldkit antigravity pin ID [ID ...] [--unpin] [--json]
    fieldkit antigravity audit [--workspace PATH] [--economy] [--json]
    fieldkit antigravity skills list|park|unpark [--name NAME ...] [--root PATH] [--json]
    fieldkit antigravity export [ARGS...]   (delegates to fieldkit session-review, defaulting --source antigravity)

Security (THREAT MODEL):
- Strictly loopback-only (`127.0.0.1` / `::1`) via `session_start.validate_ls_address`; non-loopback is refused.
- Never mutates Antigravity settings or built-in directories; plugin toggles are emitted as direct
  `[<name>](customization://<dir>)` links for live UI toggling.
- `archive` and `delete` refuse to act on the active caller conversation (`ANTIGRAVITY_CONVERSATION_ID`).
- `delete` requires explicit `--confirm` because `DeleteConversation` is permanent.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

from ..antigravity import bridge, session_start

HARNESS_VERBS = ("list", "archive", "delete", "pin", "audit", "skills", "export")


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
) -> dict:
    """List Antigravity IDE sidebar conversations via ConversationService/ListConversations."""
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
        rows.append(
            {
                "id": str(c.get("id") or ""),
                "title": title,
                "run_state": str(st.get("runState") or ""),
                "pinned": bool(ann.get("pinned")),
                "archived": bool(ann.get("archived")),
                "update_time": str(st.get("updateTime") or ""),
                "project_id": str(md.get("projectId") or ""),
            }
        )
    return {"ok": True, "count": len(rows), "conversations": rows}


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


def delete_conversations(
    ids: list[str],
    *,
    confirm: bool = False,
    env: dict | None = None,
    http_post=None,
) -> dict:
    """Permanently delete Antigravity IDE sidebar conversations (requires confirm=True)."""
    if not confirm:
        raise ValueError("permanent deletion requires --confirm (use `fieldkit antigravity archive` for reversible hiding)")
    clean = _check_not_caller(ids, env=env)
    base, csrf = _ls_endpoint(env)
    post = http_post or session_start._http_post_json
    results = []
    for cid in clean:
        post(f"{base}/product.v1.ConversationService/DeleteConversation", {"conversationId": cid}, csrf)
        results.append({"id": cid, "action": "deleted"})
    return {"ok": True, "results": results}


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


def run_export(argv: list[str]) -> int:
    """Delegate `fieldkit antigravity export ...` to `fieldkit session-review` (default --source antigravity)."""
    from .. import session_review

    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        return session_review.main(["--help"])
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
                print(f"{r['id']} | {r['run_state']:<17} | {pin_s:<6}{arch_s} | {r['title']}")
            print("NEXT: fieldkit antigravity archive ID  or  fieldkit antigravity delete ID --confirm")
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
        ap.add_argument("--json", action="store_true", dest="as_json")
        a = ap.parse_args(rest)
        res = delete_conversations(a.ids, confirm=a.confirm)
        if a.as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for r in res["results"]:
                print(f"DELETED: {r['id']}")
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

    raise ValueError(f"unknown antigravity harness command: {cmd}")
