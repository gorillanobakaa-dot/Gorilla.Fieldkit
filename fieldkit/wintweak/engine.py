"""The registry engine of fieldkit wintweak: preview, apply, undo and verify from the values in tweaks.yaml.

A backup is written, read back and compared BEFORE the first value is changed; undo writes only values the data names,
so an edited backup cannot steer it anywhere else. Applying what is already applied writes no backup, so a second run
cannot replace the memory of the original state. The registry is passed in (tests use one in memory).
"""
import json
import time
from pathlib import Path

from ..core import settings

BS = "\\"


class WindowsRegistry:
    """The real registry, 64-bit view. Only made on Windows (winreg exists nowhere else)."""

    def __init__(self):
        import winreg
        self.w = winreg
        self.hives = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
        self.kinds = {"dword": winreg.REG_DWORD, "string": winreg.REG_SZ}

    def _open(self, key, access):
        hive, sub = key.split(BS, 1)
        return self.w.OpenKey(self.hives[hive], sub, 0, access | self.w.KEY_WOW64_64KEY)

    def key_exists(self, key):
        try:
            self._open(key, self.w.KEY_READ).Close()
            return True
        except FileNotFoundError:
            return False

    def read(self, key, name):
        """-> (kind, data), or None when the key or the value is not there."""
        try:
            with self._open(key, self.w.KEY_READ) as k:
                data, kind = self.w.QueryValueEx(k, name)
        except FileNotFoundError:
            return None
        names = {v: n for n, v in self.kinds.items()}
        if isinstance(data, bytes):
            data = {"hex": data.hex()}
        return names.get(kind, kind), data

    def write(self, key, name, kind, data):
        hive, sub = key.split(BS, 1)
        if isinstance(data, dict):
            data = bytes.fromhex(data["hex"])
        access = self.w.KEY_SET_VALUE | self.w.KEY_WOW64_64KEY
        with self.w.CreateKeyEx(self.hives[hive], sub, 0, access) as k:
            self.w.SetValueEx(k, name, 0, self.kinds.get(kind, kind), data)

    def delete(self, key, name):
        try:
            with self._open(key, self.w.KEY_SET_VALUE) as k:
                self.w.DeleteValue(k, name)
        except FileNotFoundError:
            pass

    def delete_key_if_empty(self, key):
        try:
            with self._open(key, self.w.KEY_READ) as k:
                subkeys, values, _ = self.w.QueryInfoKey(k)
            if not subkeys and not values:
                parent, leaf = key.rsplit(BS, 1)
                with self._open(parent, self.w.KEY_ALL_ACCESS) as p:
                    self.w.DeleteKeyEx(p, leaf, self.w.KEY_WOW64_64KEY, 0)
        except FileNotFoundError:
            pass


def backup_root():
    return Path(settings.state_root()) / "state" / "wintweak"


def wanted(tweak, params, registry):
    """The values this tweak sets with these parameters, placeholders filled. ValueError when it cannot be told."""
    params = params or {}
    out = []
    for v in tweak.get("values") or []:
        if v.get("when") and not params.get(v["when"]):
            continue
        data = v["data"]
        if data == "${days}":
            days = {str(k): d for k, d in (tweak.get("days") or {}).items()}
            if str(params.get("months")) not in days:
                raise ValueError(f"--months is required for {tweak['id']}: {', '.join(days)}")
            data = days[str(params["months"])]
        elif data == "${DisplayVersion}":
            got = registry and registry.read(BS.join(["HKLM", "SOFTWARE", "Microsoft", "Windows NT",
                                                      "CurrentVersion"]), "DisplayVersion")
            if registry and not (got and str(got[1]).strip()):
                raise ValueError("cannot read this computer's DisplayVersion: refusing to guess a release to pin to")
            data = got[1] if got else "(this computer's release)"
        out.append(dict(v, data=data))
    return out


def plan(tweak, params, registry):
    """-> rows: each wanted value with what is there now and whether it would change."""
    rows = []
    for v in wanted(tweak, params, registry):
        now = registry.read(v["key"], v["name"]) if registry else None
        rows.append({"key": v["key"], "name": v["name"], "type": v["type"], "data": v["data"],
                     "admin_only": bool(v.get("admin_only")),
                     "current": list(now) if now else None,
                     "change": not now or list(now) != [v["type"], v["data"]]})
    return rows


def _missing_keys(registry, key):
    """The keys that writing under `key` would create, deepest first."""
    out = []
    while BS in key and not registry.key_exists(key):
        out.append(key)
        key = key.rsplit(BS, 1)[0]
    return out


def apply(tweak, params, registry, admin=True, root=None):
    """-> {"changed": [...], "skipped": [...], "backup": path or None}. Backup first, then write."""
    rows = [r for r in plan(tweak, params, registry) if r["change"]]
    skipped = [r for r in rows if r["admin_only"] and not admin]
    rows = [r for r in rows if r not in skipped]
    if not rows:
        return {"changed": [], "skipped": skipped, "backup": None}
    saved = {"tweak": tweak["id"], "values": [
        {"key": r["key"], "name": r["name"], "before": r["current"],
         "created_keys": _missing_keys(registry, r["key"])} for r in rows]}
    folder = Path(root or backup_root()) / tweak["id"]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{time.time_ns():020d}.json"
    with open(path, "x", encoding="utf-8") as f:
        json.dump(saved, f, indent=1)
    if json.loads(path.read_text(encoding="utf-8")) != saved:
        raise OSError(f"the backup {path} does not read back as written: nothing was changed")
    for r in rows:
        registry.write(r["key"], r["name"], r["type"], r["data"])
    return {"changed": rows, "skipped": skipped, "backup": str(path)}


def backups(tweak_id, root=None):
    """Backups not yet undone, oldest first."""
    return sorted((Path(root or backup_root()) / tweak_id).glob("*.json"))


def undo(tweak, registry, original=False, root=None):
    """Put back the newest backup (original: every backup, newest first). -> {"restored": [...], "refused": [...]}."""
    found = backups(tweak["id"], root)
    todo = list(reversed(found)) if original else found[-1:]
    allowed = {(v["key"], v["name"]) for v in tweak.get("values") or []}
    restored, refused = [], []
    for path in todo:
        for e in json.loads(path.read_text(encoding="utf-8"))["values"]:
            if (e["key"], e["name"]) not in allowed:
                refused.append(e)
                continue
            if e["before"] is None:
                registry.delete(e["key"], e["name"])
                for key in e.get("created_keys") or []:
                    if (e["key"] + BS).startswith(key + BS):
                        registry.delete_key_if_empty(key)
            else:
                registry.write(e["key"], e["name"], *e["before"])
            restored.append(e)
        path.rename(path.with_suffix(".undone"))
    return {"restored": restored, "refused": refused, "backups": len(todo)}


def verify(tweak, params, registry):
    """-> the wanted values that are NOT in place."""
    return [r for r in plan(tweak, params, registry) if r["change"]]
