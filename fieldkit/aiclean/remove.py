# -*- coding: utf-8 -*-
"""
Levels 6 and 7 of AI.providers.Cleaner.

6  REMOVE AI TOOLS  - you pick the AI tools you no longer want. Each one is uninstalled with its own
                      uninstaller or package system, then every trace it left goes to the Recycle Bin / Trash:
                      program folder, settings, logins, extensions, conversations, databases, caches, models,
                      registry keys (backed up first). A folder shared with a tool you KEEP is never taken whole.
7  PACKAGE LEFTOVERS - what package systems leave behind for ALL programs: unused packages (apt, dnf, pacman,
                      zypper, deborphan), removed packages' config files, old snap versions, snap/flatpak data of
                      apps that are gone, unused flatpak runtimes, broken AppImage menu entries, old Homebrew and
                      Scoop versions, and the download caches of npm, pnpm, yarn, bun, pip and uv.

Packages are only uninstalled on PROOF: the package system itself must say that it owns the tool's program
files (dpkg -S, rpm -qf, pacman -Qo), or the tool's program folder sits inside that package system's folder.
A package that only has a similar name (bolt, sigrok-cli ...) is never touched.

Package-system commands remove for good (that is how package systems work); you get them back by installing
again. Everything else goes to the Recycle Bin / Trash.
"""

import os
import re
import shutil
import subprocess
import sys

from fieldkit import proc as fkproc
from fieldkit.core import nowindow

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd, idle=120):
    """Run a read-only query; return its output, or "" if the command is missing or fails."""
    try:
        r = fkproc.run(cmd, capture_output=True, text=True, timeout=idle, moving=True, creationflags=NOWIN)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def _sudo(D, cmd):
    if D.OSK == "w" or os.geteuid() == 0:
        return cmd
    # without a terminal there is nobody to type the password: fail cleanly instead of hanging
    return ["sudo"] + ([] if sys.stdin and sys.stdin.isatty() else ["-n"]) + cmd


def _size(D, path):
    m = D.measure(path, budget_s=4)
    return (m or {}).get("bytes") or 0


def _act(D, what, cmd, bytes_=0, shell=False, sudo=False, then=None):
    return {"what": what, "cmd": _sudo(D, cmd) if sudo and not shell else cmd, "shell": shell,
            "bytes": bytes_, "then": then or []}


# ================================================================= level 6: uninstall one tool
def _reg_value(D, key, name):
    """Read one value of a registry key given as HKCU\\... or HKLM\\... (HKCU of the real user when elevated)."""
    if D.OSK != "w":
        return None
    import winreg
    hive, _, sub = key.partition("\\")
    if hive == "HKCU" and D.USER_SID:
        root, sub = winreg.HKEY_USERS, D.USER_SID + "\\" + sub
    else:
        root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}.get(hive)
    if root is None:
        return None
    for view in (0, winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | view) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            continue
    return None


def _silent(cmdline):
    """Turn a plain uninstall command into an unattended one where the installer type is known."""
    s = cmdline.strip()
    m = re.match(r'(?i)^"?msiexec(\.exe)?"?\s+/[ix]\s*(\{[0-9a-f-]+\})', s)
    if m:
        return "msiexec.exe /x %s /qb /norestart" % m.group(2)
    if re.search(r"(?i)unins\d{3}\.exe", s) and "/verysilent" not in s.lower():
        return s + " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
    if re.search(r"(?i)uninstall[^\\/]*\.exe\"?\s*$", s) and " /S" not in s:
        return s + " /S"                      # NSIS (most Electron apps: Antigravity, LM Studio, Cursor ...)
    return s


def _pkg_owner_linux(path):
    """The OS package that owns PATH, asked of the package system itself (proof, not a name guess)."""
    if shutil.which("dpkg-query"):
        out = _run(["dpkg-query", "-S", path], 30)
        for line in out.splitlines():
            pk, _, p = line.partition(": ")
            if p.strip() == path and pk and "," not in pk and not pk.startswith("diversion"):
                return "apt", pk.split(":")[0]
    if shutil.which("rpm"):
        out = _run(["rpm", "-qf", "--qf", "%{NAME}\\n", path], 30).strip()
        if out and "not owned" not in out and "\n" not in out:
            return "dnf" if shutil.which("dnf") else ("zypper" if shutil.which("zypper") else "rpm"), out
    if shutil.which("pacman"):
        out = _run(["pacman", "-Qqo", path], 30).strip()
        if out and "\n" not in out:
            return "pacman", out
    return None


def _snap_installed():
    out = _run(["snap", "list"], 60) if shutil.which("snap") else ""
    return {l.split()[0] for l in out.splitlines()[1:] if l.split()}


def _flatpak_installed():
    out = _run(["flatpak", "list", "--columns=application,installation"], 60) if shutil.which("flatpak") else ""
    return {l.split()[0]: (l.split() + ["system"])[1] for l in out.splitlines() if l.split()}


def msix_remove(D, name):
    """Windows' own way to remove a Store / MSIX app. As administrator it also removes the copy kept for other
    accounts and for new accounts (the folder in C:\\Program Files\\WindowsApps that nobody may touch)."""
    name = re.sub(r"[^A-Za-z0-9._*-]", "", name)
    if D.is_admin():
        script = ("Get-AppxPackage -AllUsers -Name '{n}' | Remove-AppxPackage -AllUsers; "
                  "Get-AppxProvisionedPackage -Online | Where-Object {{ $_.DisplayName -like '{n}' }} | "
                  "Remove-AppxProvisionedPackage -Online -AllUsers").format(n=name)
    else:
        script = "Get-AppxPackage -Name '%s' | Remove-AppxPackage" % name
    return ["powershell", "-NoProfile", "-Command", script] if sys.platform == "win32" else []


def uninstall_actions(D, p, cache):
    """Commands that uninstall tool P. Each one is backed by proof found in the map."""
    acts, seen = [], set()

    def add(key, a):
        if key not in seen:
            seen.add(key)
            acts.append(a)

    if D.OSK == "w":
        for r in p["registry"]:
            if r["kind"] == "uninstall-entry":
                q = _reg_value(D, r["where"], "QuietUninstallString")
                s = q or _reg_value(D, r["where"], "UninstallString")
                if s:
                    add(("reg", r["where"]), _act(D, "its own uninstaller: " + r["detail"], q or _silent(s), shell=True))
            elif r["kind"] == "msix":
                full = r["where"].rsplit("\\", 1)[-1]
                name = full.split("_")[0]
                add(("msix", name.lower()), _act(D, "Microsoft Store package " + name, msix_remove(D, name)))
    for f in p["found"]:
        path = f["path"].rstrip("/\\")
        low = path.replace("\\", "/").lower()
        # a Store / MSIX package folder left in WindowsApps (removed for this account, still there for another
        # account or for new accounts): Windows' own command removes it, as administrator for every account
        m = re.match(r"^[a-z]:/program files/windowsapps/([A-Za-z0-9.-]+)_[^/]*$", low)
        if D.OSK == "w" and m:
            if not D.is_admin():
                continue                  # only an administrator reaches other accounts; the screen says so
            name = os.path.basename(path).split("_")[0]
            add(("msix", name.lower()), _act(D, "Microsoft Store package " + name, msix_remove(D, name)))
            continue
        # npm / pnpm / bun global packages: <prefix>/[lib/]node_modules/[@scope/]name
        m = re.search(r"^(.*)/node_modules/((?:@[^/]+/)?[^/]+)$", path.replace("\\", "/"))
        if m and f["role"] in "B?":
            names = [m.group(2)]
            if m.group(2).startswith("@") and "/" not in m.group(2):      # a whole scope folder
                names = [m.group(2) + "/" + e.name for e in D.safe_scandir(path) if e.is_dir()]
            mod = m.group(1)
            prefix = mod if D.OSK == "w" else os.path.dirname(mod)        # .../npm  or  .../<node>  (lib/..)
            npm = os.path.join(prefix, "bin", "npm") if D.OSK != "w" else None
            npm = npm if npm and os.path.exists(npm) else shutil.which("npm")
            if npm and "/.bun/" not in low and "/pnpm/" not in low:
                for n in names:
                    add(("npm", n, prefix), _act(D, "npm global package " + n,
                                                 [npm, "uninstall", "-g", "--prefix", prefix.replace("/", os.sep), n],
                                                 then=[path]))
            continue
        m = re.search(r"/pipx/venvs/([^/]+)$", low)
        if m and shutil.which("pipx"):
            add(("pipx", m.group(1)), _act(D, "pipx package " + m.group(1), ["pipx", "uninstall", m.group(1)], then=[path]))
            continue
        m = re.search(r"/uv/tools/([^/]+)$", low)
        if m and shutil.which("uv"):
            add(("uv", m.group(1)), _act(D, "uv tool " + m.group(1), ["uv", "tool", "uninstall", m.group(1)], then=[path]))
            continue
        m = re.search(r"/scoop/apps/([^/]+)$", low)
        if m and shutil.which("scoop"):
            add(("scoop", m.group(1)), _act(D, "Scoop app " + m.group(1), "scoop uninstall --purge " + m.group(1), shell=True))
            continue
        m = re.search(r"/chocolatey/lib/([^/]+)$", low)
        if m and shutil.which("choco"):
            add(("choco", m.group(1)), _act(D, "Chocolatey package " + m.group(1), ["choco", "uninstall", m.group(1), "-y"]))
            continue
        m = re.search(r"/(cellar|caskroom)/([^/]+)$", low)
        if m and shutil.which("brew"):
            cask = ["--cask"] if m.group(1) == "caskroom" else []
            add(("brew", m.group(2)), _act(D, "Homebrew " + ("app " if cask else "package ") + m.group(2),
                                           ["brew", "uninstall", "--zap"] + cask + [m.group(2)]))
            continue
        if D.OSK != "l":
            continue
        m = re.search(r"^(?:/snap|" + re.escape(D.HOME.lower()) + "/snap)/([^/]+)$", low)
        if m:
            if "snaps" not in cache:
                cache["snaps"] = _snap_installed()
            if m.group(1) in cache["snaps"]:
                add(("snap", m.group(1)), _act(D, "snap " + m.group(1) + " (with its saved data)",
                                               ["snap", "remove", "--purge", m.group(1)], sudo=True))
            continue
        m = re.search(r"/(?:flatpak/app|\.var/app)/([^/]+)$", low)
        if m:
            if "flat" not in cache:
                cache["flat"] = _flatpak_installed()
            appid = path.rsplit("/", 1)[-1]
            inst = cache["flat"].get(appid)
            if inst:
                add(("flatpak", appid), _act(D, "flatpak " + appid + " (with its saved data)",
                                             ["flatpak", "uninstall", "--" + ("user" if inst == "user" else "system"),
                                              "--delete-data", "-y", appid], sudo=inst != "user"))
            continue
        if f["role"] == "B" and not D._under(path, D.HOME):
            own = _pkg_owner_linux(path)
            if own:
                mgr, pk = own
                cmd = {"apt": ["apt-get", "purge", "-y", pk], "dnf": ["dnf", "remove", "-y", pk],
                       "zypper": ["zypper", "--non-interactive", "remove", pk], "rpm": ["rpm", "-e", pk],
                       "pacman": ["pacman", "-Rns", "--noconfirm", pk]}[mgr]
                add(("os", pk), _act(D, "system package %s (%s owns %s)" % (pk, mgr, path), cmd, sudo=True))
    return acts


def appimage_menu_entries(D, paths):
    """Menu entries (.desktop) that start one of these AppImages, so the menu has no dead icons left."""
    out = []
    apps = os.path.join(D.TOK.get("XDATA") or "", "applications")
    want = [p for p in paths if p.lower().endswith(".appimage")]
    if not want or not os.path.isdir(apps):
        return out
    for e in D.safe_scandir(apps):
        if e.name.endswith(".desktop"):
            try:
                txt = open(e.path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if any(w in txt for w in want):
                out.append(e.path)
    return out


# ================================================================= level 7: package-system leftovers
def _dir_bytes(D, *paths):
    return sum(_size(D, p) for p in paths if p and os.path.isdir(p))


def orphan_actions(D):
    """(commands, folders_to_trash) for leftovers of package systems, for every program on the computer."""
    acts, trash = [], []
    H, X = D.HOME, D.TOK.get("XCACHE") or os.path.join(D.HOME, ".cache")
    L = D.TOK.get("LOCAL") or ""
    if D.OSK == "l":
        if shutil.which("apt-get"):
            sim = _run(["apt-get", "-s", "autoremove", "--purge"], 120)
            pk = re.findall(r"^(?:Purg|Remv) (\S+)", sim, re.M)
            if pk:
                acts.append(_act(D, "%d packages nothing needs anymore: %s" % (len(pk), ", ".join(pk[:12]) + (" ..." if len(pk) > 12 else "")),
                                 ["apt-get", "autoremove", "--purge", "-y"], sudo=True))
            rc = [l.split()[1] for l in _run(["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${Package}\\n"], 60).splitlines()
                  if l.startswith("rc ")]
            if rc:
                acts.append(_act(D, "%d removed packages that left their config files: %s" % (len(rc), ", ".join(rc[:12])),
                                 ["apt-get", "purge", "-y"] + rc, sudo=True))
            if shutil.which("deborphan"):
                orph = _run(["deborphan"], 60).split()
                if orph:
                    acts.append(_act(D, "%d orphan libraries (deborphan): %s" % (len(orph), ", ".join(orph[:12])),
                                     ["apt-get", "purge", "-y"] + orph, sudo=True))
            b = _dir_bytes(D, "/var/cache/apt/archives")
            if b > 1 << 20:
                acts.append(_act(D, "downloaded .deb installer files kept by apt (installers only: installed programs stay)", ["apt-get", "clean"], b, sudo=True))
        if shutil.which("dnf"):
            pk = _run(["dnf", "repoquery", "--unneeded", "-q"], 180).split()
            if pk:
                acts.append(_act(D, "%d packages nothing needs anymore" % len(pk), ["dnf", "autoremove", "-y"], sudo=True))
            acts.append(_act(D, "dnf download cache", ["dnf", "clean", "all"], _dir_bytes(D, "/var/cache/dnf"), sudo=True))
        if shutil.which("pacman"):
            pk = _run(["pacman", "-Qdtq"], 60).split()
            if pk:
                acts.append(_act(D, "%d orphan packages: %s" % (len(pk), ", ".join(pk[:12])),
                                 ["pacman", "-Rns", "--noconfirm"] + pk, sudo=True))
            if shutil.which("paccache"):
                acts.append(_act(D, "old package versions in the pacman cache (keeps the newest)", ["paccache", "-rk1"],
                                 0, sudo=True))
        if shutil.which("zypper"):
            out = _run(["zypper", "--non-interactive", "packages", "--unneeded"], 180)
            pk = [c[2].strip() for c in (l.split("|") for l in out.splitlines()) if len(c) > 3 and c[0].strip() == "i"]
            if pk:
                acts.append(_act(D, "%d packages nothing needs anymore" % len(pk),
                                 ["zypper", "--non-interactive", "remove", "--clean-deps"] + pk, sudo=True))
        if shutil.which("snap"):
            installed = set()
            for l in _run(["snap", "list", "--all"], 60).splitlines()[1:]:
                c = l.split()
                if len(c) < 3:
                    continue
                installed.add(c[0])
                if "disabled" in l:
                    f = "/var/lib/snapd/snaps/%s_%s.snap" % (c[0], c[2])
                    acts.append(_act(D, "old snap version %s (revision %s), not in use" % (c[0], c[2]),
                                     ["snap", "remove", c[0], "--revision=" + c[2]],
                                     os.path.getsize(f) if os.path.exists(f) else 0, sudo=True))
            for e in D.safe_scandir(os.path.join(H, "snap")):
                if e.is_dir() and e.name not in installed:
                    trash.append((e.path, "data of snap '%s', which is no longer installed" % e.name))
        if shutil.which("flatpak"):
            apps = set(_flatpak_installed())
            acts.append(_act(D, "flatpak runtimes no app uses any more (your apps)", ["flatpak", "uninstall", "--user", "--unused", "-y"]))
            acts.append(_act(D, "flatpak runtimes no app uses any more (system)", ["flatpak", "uninstall", "--system", "--unused", "-y"],
                             sudo=True))
            for e in D.safe_scandir(os.path.join(H, ".var", "app")):
                if e.is_dir() and e.name not in apps:
                    trash.append((e.path, "data of flatpak '%s', which is no longer installed" % e.name))
        apps = os.path.join(D.TOK.get("XDATA") or "", "applications")
        for e in D.safe_scandir(apps):
            if not e.name.endswith(".desktop"):
                continue
            try:
                txt = open(e.path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            m = re.search(r"^Exec=\"?([^\"\s]+\.AppImage)", txt, re.M | re.I)
            if m and not os.path.exists(m.group(1)):
                trash.append((e.path, "menu entry of a deleted AppImage: " + os.path.basename(m.group(1))))
    if D.OSK == "m" and shutil.which("brew"):
        acts.append(_act(D, "Homebrew packages nothing needs anymore", ["brew", "autoremove"]))
        acts.append(_act(D, "old Homebrew versions and downloads", ["brew", "cleanup", "--prune=all", "-s"],
                         _dir_bytes(D, os.path.join(H, "Library", "Caches", "Homebrew"))))
    if D.OSK == "w" and shutil.which("scoop"):
        acts.append(_act(D, "old Scoop versions and downloads", "scoop cleanup --all --cache", _dir_bytes(D, os.path.join(H, "scoop", "cache")),
                         shell=True))
    # download caches of language package managers: everything in them comes back from the internet when needed
    caches = [
        ("npm", ["npm", "cache", "clean", "--force"], [os.path.join(H, ".npm", "_cacache"), os.path.join(L, "npm-cache")]),
        ("pnpm", ["pnpm", "store", "prune"], [os.path.join(H, ".local", "share", "pnpm", "store"), os.path.join(L, "pnpm", "store"),
                                              os.path.join(H, "Library", "pnpm", "store")]),
        ("yarn", ["yarn", "cache", "clean"], [os.path.join(X, "yarn"), os.path.join(L, "Yarn", "Cache"),
                                              os.path.join(H, "Library", "Caches", "Yarn")]),
        ("pip", nowindow.pip("cache", "purge"), [os.path.join(X, "pip"), os.path.join(L, "pip", "Cache"),
                                                                  os.path.join(H, "Library", "Caches", "pip")]),
        ("uv", ["uv", "cache", "clean"], [os.path.join(X, "uv"), os.path.join(L, "uv", "cache")]),
    ]
    for name, cmd, dirs in caches:
        b = _dir_bytes(D, *dirs)
        if b and (shutil.which(cmd[0]) or cmd[0] == sys.executable):
            if D.OSK == "w" and cmd[0] != sys.executable:
                cmd = " ".join(cmd)                       # npm/pnpm/yarn are .cmd files on Windows
            acts.append(_act(D, "%s download cache (downloads again when needed)" % name, cmd, b, shell=isinstance(cmd, str)))
    bun = os.path.join(H, ".bun", "install", "cache")
    if os.path.isdir(bun):
        trash.append((bun, "bun download cache (downloads again when needed)"))
    return acts, trash


def run_action(a):
    """Run one package/uninstall command in the open window, so its questions and progress are visible."""
    r = fkproc.run(a["cmd"], shell=a["shell"], timeout=3600, moving=True)
    if r.returncode != 0:
        raise OSError("exit code %s" % r.returncode)


# ------------------------------------------------------------------ Windows' own records that a program ran
RECORDS = {"MuiCache (program was run)": "mui", "Compatibility Assistant (program was run)": "compat",
           "UserAssist (launched from Start/Explorer)": "ua"}
RECORD_KEYS = {"mui": r"Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache",
               "compat": r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store",
               "ua": r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"}


def record_traces(p):
    """A tool's past_evidence split into records Windows keeps for this account (they can be forgotten) and
    the rest (shown only). Each is (kind, shown path); kind None = shown only."""
    out = []
    for e in p.get("past_evidence", []):
        what, _, path = e.partition(": ")
        out.append((RECORDS.get(what), path, what))
    return out


def _user_root(D):
    import winreg
    if getattr(D, "USER_SID", None):
        return winreg.HKEY_USERS, D.USER_SID + "\\", "HKEY_USERS\\" + D.USER_SID + "\\"
    return winreg.HKEY_CURRENT_USER, "", "HKCU\\"


def forget_record(D, kind, shown, backup_dir):
    """Delete the values in this account's record of `kind` whose program is `shown` (the path as Discovery
    printed it). The whole key is exported to backup_dir first (double-click the .reg file to bring it back).
    Returns the deleted value names."""
    import codecs
    if sys.platform != "win32":
        return []
    import winreg
    root, pre, text = _user_root(D)
    keys = [RECORD_KEYS[kind]]
    if kind == "ua":
        try:
            with winreg.OpenKey(root, pre + RECORD_KEYS["ua"]) as k:
                keys = [RECORD_KEYS["ua"] + "\\" + winreg.EnumKey(k, i) + r"\Count"
                        for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            return []
    want = os.path.normcase(shown)
    gone = []
    for key in keys:
        try:
            with winreg.OpenKey(root, pre + key, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                names = [winreg.EnumValue(k, i)[0] for i in range(winreg.QueryInfoKey(k)[1])]
                hit = []
                for n in names:
                    real = codecs.decode(n, "rot13") if kind == "ua" else n
                    if kind == "mui":
                        real = re.sub(r"\.(FriendlyAppName|ApplicationCompany)$", "", real)
                    if os.path.normcase(D.portable(real)) == want or os.path.normcase(real) == want:
                        hit.append(n)
                if not hit:
                    continue
                os.makedirs(backup_dir, exist_ok=True)
                f = os.path.join(backup_dir, "record-%s-%d.reg" % (kind, abs(hash(key)) % 100000))
                if not os.path.exists(f):
                    r = fkproc.run(["reg", "export", text + key, f, "/y"], capture_output=True, creationflags=NOWIN)
                    if r.returncode:
                        raise OSError("backup failed, nothing deleted: " + key)
                for n in hit:
                    winreg.DeleteValue(k, n)
                    gone.append(n)
        except FileNotFoundError:
            continue
    return gone
