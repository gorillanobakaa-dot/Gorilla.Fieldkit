# -*- coding: utf-8 -*-
"""
What can happen after a clean, without leaving the cleaner:

  UNDO      put back everything this run moved, straight from the Recycle Bin / Trash, to the exact place it
            came from (also pieces that went through a short path because they were nested too deep).
  STARTUP   AI tools that start by themselves (Windows: Run keys, Startup folders, Store app startup tasks,
            scheduled tasks; Linux: autostart entries, systemd user services; macOS: LaunchAgents). Switching one
            off is what Task Manager > Startup > Disable does: nothing is deleted, it can be switched on again.

Standard library only. Nothing here deletes a file.
"""

import os
import re
import struct
import subprocess
import time
import urllib.parse

from fieldkit import proc as fkproc

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TRASHED = []          # one dict per place this run handed to the bin: given, true, size, dest, t


def note(given, true=None, size=0, dest=None):
    """Remember what went to the bin, and where it really belongs (a lifted piece came from deeper down)."""
    TRASHED.append({"given": given, "true": true or given, "size": size or 0, "dest": dest, "t": time.time()})


def fix_true(given, true):
    """via_short: the bin saw the short path; the place really belongs at TRUE."""
    for rec in reversed(TRASHED):
        if rec["given"] == given:
            rec["true"] = true
            return


def set_size(given, size):
    for rec in reversed(TRASHED):
        if rec["given"] == given:
            rec["size"] = size
            return


# ================================================================= undo
def _read_i(path):
    """A Windows Recycle Bin record ($I file) -> (original path, deletion time) or None."""
    try:
        with open(path, "rb") as fh:
            b = fh.read()
        ver = struct.unpack_from("<q", b, 0)[0]
        when = struct.unpack_from("<q", b, 16)[0] / 1e7 - 11644473600
        if ver == 2:
            n = struct.unpack_from("<i", b, 24)[0]
            orig = b[28:28 + 2 * n].decode("utf-16-le").rstrip("\0")
        else:
            orig = b[24:24 + 520].decode("utf-16-le").split("\0")[0]
        return orig, when
    except (OSError, struct.error, UnicodeDecodeError):
        return None


def bin_records_windows(drives, since):
    """[(original path, $I record, $R content)] for every item put in the bin on DRIVES since SINCE."""
    out = []
    for drv in sorted(drives):
        root = drv + "\\$Recycle.Bin"
        try:
            sids = os.listdir(root)
        except OSError:
            continue
        for sid in sids:
            d = os.path.join(root, sid)
            try:
                names = os.listdir(d)
            except OSError:
                continue
            for n in names:
                if not n.upper().startswith("$I"):
                    continue
                rec = _read_i(os.path.join(d, n))
                if rec and rec[1] >= since - 5:
                    out.append((rec[0], rec[1], os.path.join(d, n), os.path.join(d, "$R" + n[2:])))
    return out


def trash_records_xdg(trash_dir, since):
    """Linux: [(original path, time, .trashinfo, file in Trash)] since SINCE."""
    out = []
    info = os.path.join(trash_dir, "info")
    try:
        names = os.listdir(info)
    except OSError:
        return out
    for n in names:
        if not n.endswith(".trashinfo"):
            continue
        p = os.path.join(info, n)
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        m = re.search(r"^Path=(.+)$", txt, re.M)
        if not m:
            continue
        try:
            when = os.path.getmtime(p)
        except OSError:
            continue
        if when >= since - 5:
            out.append((urllib.parse.unquote(m.group(1).strip()), when, p, os.path.join(trash_dir, "files", n[:-10])))
    return out


def undo(ext, records, since):
    """Put back what this run moved. -> (put back [(true, size)], clashes [true], missing [true]).
    A place where something NEW sits now is never overwritten: that one stays in the bin and is named."""
    norm = lambda p: os.path.normcase(os.path.abspath(p))
    newest = {}
    for orig, when, rec, content in records:
        k = norm(orig)
        if k not in newest or when > newest[k][0]:
            newest[k] = (when, rec, content)
    put, clash, missing = [], [], []
    for item in sorted((r for r in TRASHED if r["t"] >= since - 5), key=lambda r: len(r["true"])):
        true = item["true"]
        content = item["dest"]
        rec = None
        if not content:
            hit = newest.get(norm(item["given"]))
            if hit:
                _w, rec, content = hit
        if not content or not os.path.lexists(ext(content)):
            missing.append(true)
            continue
        if os.path.lexists(ext(true)):
            clash.append(true)
            continue
        try:
            os.makedirs(ext(os.path.dirname(true)), exist_ok=True)
            os.rename(ext(content), ext(true))
        except OSError:
            missing.append(true)
            continue
        for small in (rec, item.get("info")):
            if small:
                try:
                    os.remove(ext(small))      # the bin's own small record of it; the content is back home
                except OSError:
                    pass
        put.append((true, item["size"]))
        TRASHED.remove(item)
    return put, clash, missing


# ================================================================= startup entries
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
APPDATA_TASKS = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"


def _exe_of(command):
    """'"C:\\x\\Claude.exe" --startup' -> 'Claude'."""
    s = (command or "").strip()
    m = re.match(r'^"([^"]+)"', s) or re.match(r"^(\S+)", s)
    return re.sub(r"(?i)\.(exe|lnk|cmd|bat)$", "", os.path.basename(m.group(1))) if m else ""


def _approved_on(winreg, root, sub, name):
    """Task Manager's own switch: first byte even = on, odd = off. No value = on."""
    try:
        with winreg.OpenKey(root, APPROVED + "\\" + sub) as k:
            v = winreg.QueryValueEx(k, name)[0]
            return not (bytes(v)[:1] and bytes(v)[0] & 1)
    except OSError:
        return True


def startup_windows(D, ids_for):
    """Every enabled startup entry that belongs to an AI tool: [dict(pid, kind, name, where, command, how)]."""
    import winreg
    out = []
    hkcu = winreg.HKEY_CURRENT_USER
    hkcu_name = "HKCU"
    if D.USER_SID:
        try:
            hkcu = winreg.OpenKey(winreg.HKEY_USERS, D.USER_SID)
            hkcu_name = "HKU\\" + D.USER_SID
        except OSError:
            pass
    roots = [(hkcu, hkcu_name, RUN, "Run"), (winreg.HKEY_LOCAL_MACHINE, "HKLM", RUN, "Run"),
             (winreg.HKEY_LOCAL_MACHINE, "HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32")]
    for root, rname, sub, approved in roots:
        try:
            k = winreg.OpenKey(root, sub)
        except OSError:
            continue
        with k:
            i = 0
            while True:
                try:
                    name, cmd, _t = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                pids = ids_for(name) or ids_for(_exe_of(str(cmd)))
                if pids and _approved_on(winreg, root, approved, name):
                    out.append(dict(pid=pids[0], kind="run", name=name, where="%s\\%s" % (rname, sub),
                                    command=str(cmd), how=(rname, approved, name)))
    folders = [(os.path.join(D.TOK.get("APPDATA") or "", r"Microsoft\Windows\Start Menu\Programs\Startup"), hkcu, hkcu_name),
               (os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                             r"Microsoft\Windows\Start Menu\Programs\StartUp"), winreg.HKEY_LOCAL_MACHINE, "HKLM")]
    for folder, root, rname in folders:
        for e in D.safe_scandir(folder):
            if e.name.lower() == "desktop.ini":
                continue
            stem = re.sub(r"(?i)\.(lnk|url|exe|cmd|bat)$", "", e.name)
            pids = ids_for(stem)
            if pids and _approved_on(winreg, root, "StartupFolder", e.name):
                out.append(dict(pid=pids[0], kind="folder", name=stem, where=e.path, command=e.path,
                                how=(rname, "StartupFolder", e.name)))
    try:
        base = winreg.OpenKey(hkcu, APPDATA_TASKS)
    except OSError:
        base = None
    if base:
        with base:
            i = 0
            while True:
                try:
                    pfn = winreg.EnumKey(base, i)
                except OSError:
                    break
                i += 1
                pids = ids_for(pfn.split("_")[0])
                if not pids:
                    continue
                try:
                    pk = winreg.OpenKey(base, pfn)
                except OSError:
                    continue
                with pk:
                    j = 0
                    while True:
                        try:
                            task = winreg.EnumKey(pk, j)
                        except OSError:
                            break
                        j += 1
                        try:
                            with winreg.OpenKey(pk, task) as tk:
                                state = winreg.QueryValueEx(tk, "State")[0]
                        except OSError:
                            continue
                        if state in (2, 4):
                            out.append(dict(pid=pids[0], kind="msix", name="%s (%s)" % (pfn.split("_")[0], task),
                                            where="%s\\%s\\%s" % (hkcu_name, APPDATA_TASKS, pfn + "\\" + task),
                                            command=pfn, how=(hkcu_name, APPDATA_TASKS + "\\" + pfn + "\\" + task)))
    tasks = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "Tasks")
    stack = [tasks]
    while stack:
        d = stack.pop()
        for e in D.safe_scandir(d):
            if e.is_dir(follow_symlinks=False):
                stack.append(e.path)
                continue
            try:
                raw = open(e.path, "rb").read(65536)
            except OSError:
                continue
            txt = raw.decode("utf-16", "replace") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
            settings = re.search(r"<Settings>(.*?)</Settings>", txt, re.S)
            if settings and re.search(r"<Enabled>\s*false\s*</Enabled>", settings.group(1), re.I):
                continue                       # the whole task is already switched off
            cmd = re.search(r"<Command>\s*(.*?)\s*</Command>", txt, re.S)
            if not cmd:
                continue
            pids = ids_for(e.name) or ids_for(_exe_of(cmd.group(1)))
            if pids:
                tn = "\\" + os.path.relpath(e.path, tasks)
                out.append(dict(pid=pids[0], kind="task", name=tn, where=e.path, command=cmd.group(1), how=tn))
    return out


def _root(winreg, name):
    if name == "HKLM":
        return winreg.HKEY_LOCAL_MACHINE
    if name.startswith("HKU\\"):
        return winreg.OpenKey(winreg.HKEY_USERS, name[4:])
    return winreg.HKEY_CURRENT_USER


def switch_off_windows(entry, on=False):
    """Switch one entry off (or back ON) the way Windows itself does it. Raises OSError when Windows refuses."""
    import winreg
    kind = entry["kind"]
    if kind in ("run", "folder"):
        rname, sub, name = entry["how"]
        stamp = int((time.time() + 11644473600) * 1e7)
        with winreg.CreateKeyEx(_root(winreg, rname), APPROVED + "\\" + sub, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_BINARY,
                              (b"\x02" if on else b"\x03") + b"\x00\x00\x00" + struct.pack("<q", 0 if on else stamp))
    elif kind == "msix":
        rname, sub = entry["how"]
        with winreg.OpenKey(_root(winreg, rname), sub, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "State", 0, winreg.REG_DWORD, 2 if on else 1)   # 1 = off by you, 2 = on
    elif kind == "task":
        sysdir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        r = fkproc.run([os.path.join(sysdir, "schtasks.exe"), "/change", "/tn", entry["how"],
                            "/enable" if on else "/disable"],
                           capture_output=True, text=True, timeout=60, moving=True, creationflags=NOWIN, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise OSError((r.stderr or r.stdout or "schtasks refused").strip())


def startup_posix(D, ids_for):
    out = []
    home = D.HOME
    if D.OSK == "l":
        user_dir = os.path.join(D.TOK.get("XCFG") or os.path.join(home, ".config"), "autostart")
        seen = set()
        for folder in (user_dir, "/etc/xdg/autostart"):
            for e in D.safe_scandir(folder):
                if not e.name.endswith(".desktop") or e.name in seen:
                    continue
                seen.add(e.name)
                try:
                    txt = open(e.path, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                if re.search(r"^Hidden\s*=\s*true", txt, re.M | re.I) or \
                        re.search(r"^X-GNOME-Autostart-enabled\s*=\s*false", txt, re.M | re.I):
                    continue
                cmd = (re.search(r"^Exec\s*=\s*(.+)$", txt, re.M) or re.search(r"(.*)", "")).group(1)
                pids = ids_for(e.name[:-8]) or ids_for(_exe_of(cmd))
                if pids:
                    out.append(dict(pid=pids[0], kind="autostart", name=e.name[:-8], where=e.path, command=cmd,
                                    how=(e.path, os.path.join(user_dir, e.name))))
        units = os.path.join(D.TOK.get("XCFG") or os.path.join(home, ".config"), "systemd", "user")
        for d in (units,):
            for e in D.safe_scandir(d):
                if e.name.endswith(".wants"):
                    for u in D.safe_scandir(e.path):
                        pids = ids_for(u.name.rsplit(".", 1)[0])
                        if pids:
                            out.append(dict(pid=pids[0], kind="systemd", name=u.name, where=u.path, command=u.name,
                                            how=u.name))
    if D.OSK == "m":
        for e in D.safe_scandir(os.path.join(home, "Library", "LaunchAgents")):
            if e.name.endswith(".plist"):
                pids = ids_for(e.name[:-6])
                if pids:
                    out.append(dict(pid=pids[0], kind="launchd", name=e.name[:-6], where=e.path, command=e.path,
                                    how=e.name[:-6]))
    return out


def switch_off_posix(entry, on=False):
    kind = entry["kind"]
    if kind == "autostart":
        src, mine = entry["how"]
        txt = open(mine if on else src, encoding="utf-8", errors="replace").read()
        if on:
            txt = re.sub(r"(?m)^Hidden=true\n?", "", txt)
        else:
            txt = txt.rstrip("\n") + "\nHidden=true\n"
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        with open(mine, "w", encoding="utf-8") as fh:       # your own copy says Hidden=true; deleting the line undoes it
            fh.write(txt)
    elif kind == "systemd":
        r = fkproc.run(["systemctl", "--user", "enable" if on else "disable", entry["how"]],
                           capture_output=True, text=True, timeout=60, moving=True)
        if r.returncode != 0:
            raise OSError((r.stderr or "systemctl refused").strip())
    elif kind == "launchd":
        r = fkproc.run(["launchctl", "enable" if on else "disable", "gui/%d/%s" % (os.getuid(), entry["how"])],
                           capture_output=True, text=True, timeout=60, moving=True)
        if r.returncode != 0:
            raise OSError((r.stderr or "launchctl refused").strip())


def startup_entries(D, ids_for):
    try:
        return startup_windows(D, ids_for) if D.OSK == "w" else startup_posix(D, ids_for)
    except Exception:
        return []


def switch_off(D, entry, on=False):
    return switch_off_windows(entry, on) if D.OSK == "w" else switch_off_posix(entry, on)


# what this cleaner switched off, kept next to the map, so it can be switched back on in any later run
def _memo(out_dir):
    return os.path.join(out_dir, "startup-switched-off.json")


def remember_off(out_dir, entries):
    import json
    got = load_off(out_dir)
    keys = {(e["kind"], json.dumps(e["how"])) for e in got}
    for e in entries:
        if (e["kind"], json.dumps(e["how"])) not in keys:
            got.append({k: e[k] for k in ("pid", "kind", "name", "where", "command", "how")})
    with open(_memo(out_dir), "w", encoding="utf-8") as fh:
        json.dump(got, fh, indent=1)


def load_off(out_dir):
    import json
    try:
        with open(_memo(out_dir), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


def forget_off(out_dir, entries):
    import json
    gone = {(e["kind"], json.dumps(e["how"])) for e in entries}
    keep = [e for e in load_off(out_dir) if (e["kind"], json.dumps(e["how"])) not in gone]
    with open(_memo(out_dir), "w", encoding="utf-8") as fh:
        json.dump(keep, fh, indent=1)
