"""Reversible actions: Backup (Markdown + files/hooks/scripts), Disable, Pause, Recycle-Bin Remove, Undo."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fieldkit import proc as fkproc
from typing import Any

from .desktop_launcher import resolve_desktop_dir
from .discovery import DiscoveredItem, resolve_user_home
from .managed_plugins import uninstall

_MAX_INLINE_BYTES = 128_000
_SECRET_KEY_RE = re.compile(r"(key|token|secret|password|auth|credential|bearer)", re.I)


def _app_root() -> Path:
    """Where PSUA keeps its own journal, preferences and practice folder (never the install folder)."""
    base = os.environ.get("FIELDKIT_HOME") or str(Path.home() / ".fieldkit")
    return Path(base) / "psua"


def _journal_path(state_dir: Path | None = None) -> Path:
    base = state_dir or _app_root()
    return base / "undo_journal.json"


def _load_journal(state_dir: Path | None = None) -> list[dict[str, Any]]:
    jp = _journal_path(state_dir)
    if jp.exists():
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_journal(entries: list[dict[str, Any]], state_dir: Path | None = None) -> None:
    jp = _journal_path(state_dir)
    jp.parent.mkdir(parents=True, exist_ok=True)
    jp.write_text(json.dumps(entries, indent=2), encoding="utf-8")


def _redact_obj(obj: Any) -> Any:
    """Redact secret-looking keys when writing human-readable Markdown backups."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _SECRET_KEY_RE.search(str(k)):
                out[k] = "<REDACTED_FOR_SAFETY>"
            else:
                out[k] = _redact_obj(v)
        return out
    if isinstance(obj, list):
        return [_redact_obj(x) for x in obj]
    return obj


def _windows_shell_trash(p: Path) -> bool:
    """Ask the Windows shell to recycle the path (its own Undo works); False when it could not."""
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_uint16),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            ]

        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x0040
        FOF_NOCONFIRMATION = 0x0010
        FOF_SILENT = 0x0004
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = str(p) + "\0\0"
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted
    except Exception:
        return False


def _windows_trash(p: Path) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "The Windows Recycle Bin is only on Windows."
    if _windows_shell_trash(p):
        return True, f"Sent to Windows Recycle Bin: {p}"
    ps_cmd = (
        "Add-Type -AssemblyName Microsoft.VisualBasic; "
        f"$p = '{str(p).replace(chr(39), chr(39)*2)}'; "
        "if (Test-Path -LiteralPath $p -PathType Container) { "
        "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($p, 'OnlyErrorDialogs', 'SendToRecycleBin') } "
        "else { [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($p, 'OnlyErrorDialogs', 'SendToRecycleBin') }"
    )
    proc = fkproc.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
    if proc.returncode == 0:
        return True, f"Sent to Windows Recycle Bin: {p}"
    return False, f"Recycle Bin failed: {proc.stderr.strip()}"


def _macos_trash(p: Path) -> tuple[bool, str]:
    proc = fkproc.run(
        ["osascript", "-e", f'tell application "Finder" to delete POSIX file "{p}"'],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0:
        return True, f"Sent to macOS Trash: {p}"
    # Fallback to ~/.Trash
    trash = resolve_user_home() / ".Trash"
    trash.mkdir(parents=True, exist_ok=True)
    dest = trash / f"{p.name}.{uuid.uuid4().hex[:6]}"
    shutil.move(str(p), str(dest))
    return True, f"Moved to macOS Trash: {dest}"


def _linux_trash(p: Path) -> tuple[bool, str]:
    if shutil.which("gio"):
        proc = fkproc.run(["gio", "trash", str(p)], capture_output=True, text=True)
        if proc.returncode == 0:
            return True, f"Sent to Linux Trash: {p}"
    trash_files = resolve_user_home() / ".local" / "share" / "Trash" / "files"
    trash_info = resolve_user_home() / ".local" / "share" / "Trash" / "info"
    trash_files.mkdir(parents=True, exist_ok=True)
    trash_info.mkdir(parents=True, exist_ok=True)
    dest = trash_files / f"{p.name}.{uuid.uuid4().hex[:6]}"
    shutil.move(str(p), str(dest))
    info_file = trash_info / f"{dest.name}.trashinfo"
    info_file.write_text(
        f"[Trash Info]\nPath={p}\nDeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n",
        encoding="utf-8",
    )
    return True, f"Moved to Linux Trash: {dest}"


def send_to_recycle_bin(target: Path) -> tuple[bool, str]:
    """Send a file or folder to the OS Recycle Bin / Trash. Never permanently deletes."""
    p = target.resolve()
    if not p.exists():
        return False, f"Path does not exist: {p}"
    if sys.platform == "win32":
        return _windows_trash(p)
    if sys.platform == "darwin":
        return _macos_trash(p)
    return _linux_trash(p)


_TEXT_SUFFIXES = (".md", ".json", ".yaml", ".yml", ".py", ".sh", ".ps1", ".toml", ".txt", ".js")
_MCP_BUCKETS = ("mcpServers", "_psua_disabled_mcpServers", "_psua_paused_mcpServers")


def _mcp_entry_data(cfg_p: Path, srv_key: str) -> Any:
    """The saved settings of one MCP server, wherever PSUA last left them ({} when not found)."""
    if not cfg_p.exists():
        return {}
    raw_cfg = json.loads(cfg_p.read_text(encoding="utf-8", errors="ignore"))
    for bk in _MCP_BUCKETS:
        if isinstance(raw_cfg.get(bk), dict) and srv_key in raw_cfg[bk]:
            return raw_cfg[bk][srv_key]
    return {}


def _backup_mcp_entry(it: DiscoveredItem, dest: Path) -> tuple[dict[str, str], list[str]]:
    cfg_p = Path(it.config_path)
    srv_key = it.name.split("mcp:", 1)[-1]
    entry_data = _mcp_entry_data(cfg_p, srv_key)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "mcp_entry.json").write_text(json.dumps({srv_key: entry_data}, indent=2), encoding="utf-8")
    row = {"id": it.id, "original_path": it.path, "backup_path": str(dest), "item_type": "mcp_entry"}
    md = [
        f"## {it.name} (`{it.agent}` / `MCP Server`)",
        f"- **Config File:** `{cfg_p}`",
        "```json",
        json.dumps({srv_key: _redact_obj(entry_data)}, indent=2),
        "```",
        "",
    ]
    return row, md


def _inline_file_lines(dest: Path) -> list[str]:
    """Small text files of one backed-up folder, as fenced blocks for the Markdown bundle."""
    md: list[str] = []
    for fpath in sorted(dest.rglob("*")):
        if not fpath.is_file() or fpath.stat().st_size > _MAX_INLINE_BYTES:
            continue
        if fpath.suffix.lower() not in _TEXT_SUFFIXES:
            continue
        txt = fpath.read_text(encoding="utf-8", errors="ignore")
        if fpath.suffix.lower() == ".json":
            try:
                txt = json.dumps(_redact_obj(json.loads(txt)), indent=2)
            except Exception:
                pass
        md += [f"### `{fpath.relative_to(dest)}`", f"```{fpath.suffix.lstrip('.') or 'text'}", txt.rstrip(), "```", ""]
    return md


def _backup_folder_item(it: DiscoveredItem, src: Path, dest: Path) -> tuple[dict[str, str], list[str]]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest / src.name)
    row = {"id": it.id, "original_path": str(src), "backup_path": str(dest), "item_type": "folder"}
    md = [
        f"## {it.name} (`{it.agent}` / `{it.kind}`)",
        f"- **Original Path:** `{src}`",
        f"- **Status at Backup:** `{it.status}`",
        f"- **Hooks:** {', '.join(it.hooks) if it.hooks else 'none'}",
        f"- **Scripts:** {', '.join(it.scripts) if it.scripts else 'none'}",
        "",
    ]
    return row, md + _inline_file_lines(dest)


def backup_items(
    items: list[DiscoveredItem],
    backup_root: Path | None = None,
    user_home: Path | None = None,
) -> dict[str, Any]:
    """Back up items (full files + hooks + scripts) and generate BACKUP_BUNDLE.md."""
    if backup_root is None:
        backup_root = resolve_desktop_dir(user_home) / "PSUA_Backups"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    batch_dir = backup_root / f"backup_{stamp}_{uuid.uuid4().hex[:6]}"
    batch_dir.mkdir(parents=True, exist_ok=True)

    md_lines = [
        "# PSUA Backup Bundle",
        "",
        f"- **Created:** {datetime.now(timezone.utc).isoformat()}",
        f"- **Items Count:** {len(items)}",
        "",
    ]
    manifest: list[dict[str, str]] = []

    for it in items:
        safe_name = f"{it.agent}__{it.kind}__{it.name}".replace(":", "_")
        dest = batch_dir / "files" / safe_name
        if it.item_type == "mcp_entry":
            row, md = _backup_mcp_entry(it, dest)
        elif Path(it.path).exists():
            row, md = _backup_folder_item(it, Path(it.path), dest)
        else:
            continue
        manifest.append(row)
        md_lines += md

    md_file = batch_dir / "BACKUP_BUNDLE.md"
    md_file.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    (batch_dir / "restore_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {"ok": True, "backup_dir": str(batch_dir), "markdown_bundle": str(md_file), "count": len(manifest)}


def _mcp_action(item: DiscoveredItem, action: str, backup_path: str = "") -> dict[str, Any]:
    cfg_p = Path(item.config_path)
    srv_key = item.name.split("mcp:", 1)[-1]
    if not cfg_p.exists():
        return {"id": item.id, "name": item.name, "ok": False, "message": f"Missing config: {cfg_p}"}
    data = json.loads(cfg_p.read_text(encoding="utf-8", errors="ignore"))
    entry = None
    from_bucket = ""
    for bk in ("mcpServers", "_psua_disabled_mcpServers", "_psua_paused_mcpServers"):
        if isinstance(data.get(bk), dict) and srv_key in data[bk]:
            entry = data[bk].pop(srv_key)
            from_bucket = bk
            break
    if entry is None:
        return {"id": item.id, "name": item.name, "ok": False, "message": f"MCP key {srv_key} not found"}

    if action == "disable":
        data.setdefault("_psua_disabled_mcpServers", {})[srv_key] = entry
    elif action == "pause":
        data.setdefault("_psua_paused_mcpServers", {})[srv_key] = entry
    elif action == "remove":
        pass  # Removed from JSON; saved in backup_path for Undo

    cfg_p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {
        "id": item.id,
        "name": item.name,
        "item_type": "mcp_entry",
        "ok": True,
        "config_path": str(cfg_p),
        "srv_key": srv_key,
        "from_bucket": from_bucket or "mcpServers",
        "backup_path": backup_path,
        "action": action,
    }


def _quarantine_move(item: DiscoveredItem, mode: str) -> dict[str, Any]:
    """Move folder item into .psua_disabled or .psua_paused sibling folder."""
    if not item.removable:
        return {"id": item.id, "name": item.name, "ok": False, "message": "Built-in item cannot be modified."}
    src = Path(item.path)
    if not src.exists():
        return {"id": item.id, "name": item.name, "ok": False, "message": f"Missing path: {src}"}
    folder_tag = ".psua_disabled" if mode == "disable" else ".psua_paused"
    base = src.parent.parent
    if base.name in (".psua_disabled", ".psua_paused"):
        base = base.parent
    dest = base / folder_tag / f"{item.kind}s" / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.resolve() != src.resolve():
        if dest.exists() or dest.is_symlink():
            return {"id": item.id, "name": item.name, "ok": False, "message": "A saved copy with this name already exists."}
        shutil.move(str(src), str(dest))
    for old_m in (".psua_disabled", ".psua_paused"):
        mf = dest / old_m
        if mf.exists():
            mf.unlink()
    (dest / folder_tag).write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    return {"id": item.id, "name": item.name, "item_type": "folder", "ok": True, "from": str(src), "to": str(dest), "action": mode}


def _remove_folder(it: DiscoveredItem, backup_path: str) -> dict[str, Any]:
    src = Path(it.path)
    ok, msg = send_to_recycle_bin(src)
    if ok and (src.exists() or src.is_symlink()):
        ok, msg = False, "The item is still present in its original location."
    return {
        "id": it.id,
        "name": it.name,
        "item_type": "folder",
        "ok": ok,
        "from": str(src),
        "backup_path": backup_path,
        "message": msg,
        "action": "remove",
    }


def _native_record(it: DiscoveredItem, action: str, state_dir: Path | None, user_home: Path | None) -> dict[str, Any]:
    if action != "remove":
        return {"id": it.id, "name": it.name, "ok": False, "message": "Use provider uninstall for this managed plugin."}
    home = state_dir.resolve() if state_dir else resolve_user_home(user_home)
    return uninstall(it, home, isolated=state_dir is not None)


def _item_record(
    it: DiscoveredItem,
    action: str,
    backup_info: dict[str, Any] | None,
    state_dir: Path | None,
    user_home: Path | None,
) -> dict[str, Any] | None:
    """What one action did to one item, or None when the action is not one PSUA knows."""
    if not it.removable:
        return {"id": it.id, "name": it.name, "ok": False,
                "message": f"Protected or provider-managed item. Manage it in {it.agent_label}."}
    if it.item_type == "native_plugin":
        return _native_record(it, action, state_dir, user_home)
    b_path = ""
    if backup_info:
        safe_name = f"{it.agent}__{it.kind}__{it.name}".replace(":", "_")
        b_path = str(Path(backup_info["backup_dir"]) / "files" / safe_name)
    if it.item_type == "mcp_entry":
        return _mcp_action(it, action, backup_path=b_path)
    if action in ("disable", "pause"):
        return _quarantine_move(it, action)
    if action == "remove":
        return _remove_folder(it, b_path)
    return None


def _journal_changes(records: list[dict[str, Any]], action: str, op_id: str, state_dir: Path | None) -> bool:
    """Write the changes that can be undone to the journal; True when there was something to write."""
    undoable = [record for record in records if record["ok"] and record.get("undo_available", True)]
    if not undoable:
        return False
    journal = _load_journal(state_dir)
    journal.append({
        "op_id": op_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "item_names": [record["name"] for record in undoable],
        "records": undoable,
    })
    _save_journal(journal, state_dir)
    return True


def _backup_before_remove(
    items: list[DiscoveredItem], action: str, backup_root: Path | None, user_home: Path | None
) -> dict[str, Any] | None:
    """A remove first backs up every local item it will touch; None when there is nothing to back up."""
    if action != "remove":
        return None
    local_items = [item for item in items if item.removable and item.item_type != "native_plugin"]
    if not local_items:
        return None
    return backup_items(local_items, backup_root=backup_root, user_home=user_home)


def apply_action(
    items: list[DiscoveredItem],
    action: str,
    backup_root: Path | None = None,
    state_dir: Path | None = None,
    user_home: Path | None = None,
) -> dict[str, Any]:
    """Apply 'backup', 'disable', 'pause', or 'remove' to selected items with undo journaling."""
    action = action.lower().strip()
    if not items:
        return {"ok": False, "action": action, "results": [], "message": "No items selected."}

    if action == "backup":
        res = backup_items(items, backup_root=backup_root, user_home=user_home)
        return {"ok": True, "action": "backup", **res}

    op_id = f"op_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}"
    records: list[dict[str, Any]] = []
    backup_info = _backup_before_remove(items, action, backup_root, user_home)

    for it in items:
        record = _item_record(it, action, backup_info, state_dir, user_home)
        if record is None:
            return {"ok": False, "action": action, "message": f"Unknown action: {action}"}
        records.append(record)

    journaled = _journal_changes(records, action, op_id, state_dir)
    changed = [record for record in records if record["ok"]]
    return {"ok": len(changed) == len(items), "op_id": op_id if journaled else None,
            "action": action, "backup": backup_info, "results": records}


def list_undo(state_dir: Path | None = None) -> list[dict[str, Any]]:
    return list(reversed(_load_journal(state_dir)))


def _pull_mcp_value(data: dict[str, Any], srv_key: str) -> Any:
    """Take the saved MCP entry out of the paused or disabled bucket (None when it is not there)."""
    for bk in ("_psua_disabled_mcpServers", "_psua_paused_mcpServers"):
        if isinstance(data.get(bk), dict) and srv_key in data[bk]:
            val = data[bk].pop(srv_key)
            if not data[bk]:
                data.pop(bk, None)
            return val
    return None


def _undo_mcp(rec: dict[str, Any]) -> dict[str, Any] | None:
    """Put one MCP entry back; the restored record, or None when it could not be."""
    cfg_p = Path(rec["config_path"])
    srv_key = rec["srv_key"]
    if not cfg_p.exists():
        return None
    data = json.loads(cfg_p.read_text(encoding="utf-8", errors="ignore"))
    if srv_key in data.get("mcpServers", {}):
        return None
    val = _pull_mcp_value(data, srv_key)
    bp = Path(rec["backup_path"]) / "mcp_entry.json" if rec.get("backup_path") else None
    if val is None and bp is not None and bp.exists():
        val = json.loads(bp.read_text(encoding="utf-8")).get(srv_key)
    if val is None:
        return None
    data.setdefault("mcpServers", {})[srv_key] = val
    cfg_p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"id": rec["id"], "name": rec.get("name", srv_key), "restored_to": str(cfg_p), "ok": True}


def _restore_target(rec: dict[str, Any]) -> Path:
    orig = Path(rec["from"])
    if orig.parent.parent.name in (".psua_disabled", ".psua_paused"):
        orig = orig.parent.parent.parent / orig.parent.name / orig.name
    return orig


def _restore_from_quarantine(rec: dict[str, Any], orig: Path) -> bool:
    quarantined = Path(rec["to"])
    if not quarantined.exists():
        return False
    for m in (".psua_disabled", ".psua_paused"):
        mf = quarantined / m
        if mf.exists():
            mf.unlink()
    orig.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(quarantined), str(orig))
    return True


def _restore_from_backup(rec: dict[str, Any], orig: Path) -> bool:
    backup_path = rec.get("backup_path")
    if not (backup_path and Path(backup_path).is_dir()):
        return False
    orig.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backup_path, orig)
    return True


def _undo_folder(rec: dict[str, Any], action: str) -> dict[str, Any] | None:
    """Put one folder back; the restored record, or None when it could not be."""
    orig = _restore_target(rec)
    if orig.exists() or orig.is_symlink():
        return None
    if action in ("disable", "pause"):
        done = _restore_from_quarantine(rec, orig)
    else:
        done = action == "remove" and _restore_from_backup(rec, orig)
    if not done:
        return None
    return {"id": rec["id"], "name": rec.get("name", orig.name), "restored_to": str(orig), "ok": True}


def _journal_index(journal: list[dict[str, Any]], op_id: str | None) -> tuple[int | None, str]:
    """Which journal entry an undo takes (the latest, or the one named); None and the reason when there is none."""
    if not journal:
        return None, "Nothing to undo."
    if not op_id:
        return len(journal) - 1, ""
    matches = [i for i, e in enumerate(journal) if e.get("op_id") == op_id]
    if not matches:
        return None, f"Undo ID not found: {op_id}"
    return matches[-1], ""


def undo_operation(op_id: str | None = None, state_dir: Path | None = None) -> dict[str, Any]:
    """Restore items from the latest (or specified) undo journal entry."""
    journal = _load_journal(state_dir)
    idx, why = _journal_index(journal, op_id)
    if idx is None:
        return {"ok": False, "message": why}

    entry = journal.pop(idx)
    restored: list[dict[str, Any]] = []
    pending: list[dict[str, Any]] = []
    for rec in entry.get("records", []):
        if not rec.get("ok"):
            continue
        back = _undo_mcp(rec) if rec.get("item_type") == "mcp_entry" else _undo_folder(rec, entry["action"])
        if back is None:
            pending.append(rec)
        else:
            restored.append(back)

    if pending:
        journal.insert(idx, {**entry, "records": pending, "item_names": [rec["name"] for rec in pending]})
    _save_journal(journal, state_dir)
    return {
        "ok": not pending,
        "undone_op_id": entry["op_id"],
        "restored": restored,
        "pending": [rec["name"] for rec in pending],
        "message": "Some items could not be restored. Their Undo entries were kept." if pending else "",
    }
