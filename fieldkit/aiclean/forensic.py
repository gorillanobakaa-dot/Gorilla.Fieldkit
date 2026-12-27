"""The AI check: every trace of AI that came with the computer, with Windows updates or with a browser.

Read only. It never moves, deletes, switches or starts anything: it reads folders, the registry, Windows' own
package list and the browsers' settings files, and says for each trace WHAT it is, its exact STATUS, WHERE it is
and WHERE it came from, so nobody removes the wrong thing by mistake. Removing stays with choice 4 (Store apps)
or with the program's own settings (browsers), and the screen says which.

Rows are dicts: area, label (text key), status (text key), kw (values for the texts), path, bytes, how (text key),
tone ("active", "off", "info"). The tables below are data: a new trace is a new line, not new code.
"""
import json
import os
import re
import subprocess
import sys

from fieldkit import proc as fkproc

import time

# --------------------------------------------------------------------------------------------- tables (data)
# Windows Store / MSIX packages: name -> what it is
STORE = {
    "Microsoft.Copilot": "fx_p_copilot",
    "Microsoft.Windows.Ai.Copilot.Provider": "fx_p_provider",
    "Microsoft.MicrosoftOfficeHub": "fx_p_m365",
    "MicrosoftWindows.Client.AIX": "fx_p_aix",
    "MicrosoftWindows.Client.CoreAI": "fx_p_coreai",
}
STORE_MATCH = r"copilot|\.ai\.|aix|coreai|officehub"

# Registry values: (hive, key, value, label, {value: status}); a missing value = "not set"
HKCU, HKLM = "HKCU", "HKLM"
REG = [
    (HKCU, r"Software\Microsoft\Windows\Shell\Copilot", "IsCopilotAvailable", "fx_r_avail",
     {0: "fx_v_no", 1: "fx_v_yes"}),
    (HKCU, r"Software\Microsoft\Windows\Shell\Copilot", "CopilotDisabledReason", "fx_r_reason", {}),
    (HKCU, r"Software\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", "fx_r_turnoff_me",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Windows\WindowsCopilot", "TurnOffWindowsCopilot", "fx_r_turnoff_all",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "ShowCopilotButton", "fx_r_button",
     {0: "fx_v_hidden", 1: "fx_v_shown"}),
    (HKLM, r"Software\Policies\Microsoft\Windows\WindowsAI", "DisableAIDataAnalysis", "fx_r_recall_snap",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKCU, r"Software\Policies\Microsoft\Windows\WindowsAI", "DisableAIDataAnalysis", "fx_r_recall_snap",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Windows\WindowsAI", "AllowRecallEnablement", "fx_r_recall_allow",
     {0: "fx_v_off", 1: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Windows\WindowsAI", "DisableClickToDo", "fx_r_clicktodo",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKCU, r"Software\Policies\Microsoft\Windows\WindowsAI", "DisableClickToDo", "fx_r_clicktodo",
     {1: "fx_v_off", 0: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Edge", "HubsSidebarEnabled", "fx_r_edge_side", {0: "fx_v_off", 1: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Edge", "CopilotPageContext", "fx_r_edge_page", {0: "fx_v_off", 1: "fx_v_on"}),
    (HKLM, r"Software\Policies\Microsoft\Edge", "Microsoft365CopilotChatIconEnabled", "fx_r_edge_icon",
     {0: "fx_v_off", 1: "fx_v_on"}),
]
SERVICES = {"WSAIFabricSvc": "fx_svc_fabric"}
SVC_START = {0: "fx_v_boot", 1: "fx_v_boot", 2: "fx_v_auto", 3: "fx_v_manual", 4: "fx_v_disabled"}

# Browser folders (Chromium family: Chrome, Edge, Brave, Vivaldi, Opera): folder name -> (what it is, generative?)
CHROMIUM_TOP = {
    "optguideondevicemodel": ("fx_b_nano", True),
    "edgellmondevicemodel": ("fx_b_phi", True),
    "optimization_guide_model_store": ("fx_b_store", False),
    "ondeviceheadsuggestmodel": ("fx_b_suggest", False),
    "edgelanguagedetectionmodel": ("fx_b_lang", False),
    "translatekit": ("fx_b_translate", False),
    "edgeondevicespeechmodel": ("fx_b_speech", False),
    "soda": ("fx_b_speech", False),
    "sodalanguagepacks": ("fx_b_speech", False),
    "screen_ai": ("fx_b_screenai", False),
    "optguidepredictionmodels": ("fx_b_manifest", False),
    "optimizationguidemodelsmanifest": ("fx_b_manifest", False),
    "edgeoptimizationguidemodelsmanifest": ("fx_b_manifest", False),
}
CHROMIUM_PROFILE = {
    "autofillaimodelcache": ("fx_b_autofill", False),
}
MODEL_WORDS = re.compile(r"(?i)model|llm")


def chromium_roots(D):
    """Every Chromium-family 'User Data' folder this system keeps, with the browser's name."""
    t, h = D.TOK, D.HOME
    if D.OSK == "w":
        loc = t.get("LOCAL") or os.path.join(h, "AppData", "Local")
        roam = t.get("APPDATA") or os.path.join(h, "AppData", "Roaming")
        return [("Chrome", os.path.join(loc, "Google", "Chrome", "User Data")),
                ("Edge", os.path.join(loc, "Microsoft", "Edge", "User Data")),
                ("Brave", os.path.join(loc, "BraveSoftware", "Brave-Browser", "User Data")),
                ("Vivaldi", os.path.join(loc, "Vivaldi", "User Data")),
                ("Opera", os.path.join(roam, "Opera Software", "Opera Stable"))]
    if D.OSK == "m":
        sup = os.path.join(h, "Library", "Application Support")
        return [("Chrome", os.path.join(sup, "Google", "Chrome")), ("Edge", os.path.join(sup, "Microsoft Edge")),
                ("Brave", os.path.join(sup, "BraveSoftware", "Brave-Browser")), ("Vivaldi", os.path.join(sup, "Vivaldi")),
                ("Opera", os.path.join(sup, "com.operasoftware.Opera"))]
    cfg = os.path.join(h, ".config")
    return [("Chrome", os.path.join(cfg, "google-chrome")), ("Chromium", os.path.join(cfg, "chromium")),
            ("Edge", os.path.join(cfg, "microsoft-edge")), ("Brave", os.path.join(cfg, "BraveSoftware", "Brave-Browser")),
            ("Vivaldi", os.path.join(cfg, "vivaldi")), ("Opera", os.path.join(cfg, "opera"))]


def firefox_roots(D):
    h = D.HOME
    if D.OSK == "w":
        return [os.path.join(D.TOK.get("APPDATA") or os.path.join(h, "AppData", "Roaming"), "Mozilla", "Firefox", "Profiles")]
    if D.OSK == "m":
        return [os.path.join(h, "Library", "Application Support", "Firefox", "Profiles")]
    return [os.path.join(h, ".mozilla", "firefox"), os.path.join(h, "snap", "firefox", "common", ".mozilla", "firefox"),
            os.path.join(h, ".var", "app", "org.mozilla.firefox", ".mozilla", "firefox")]


# --------------------------------------------------------------------------------------------- helpers
def size_of(path):
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def row(area, label, status, path="", bytes_=0, how="fx_h_info", tone="info", **kw):
    return dict(area=area, label=label, status=status, path=path, bytes=bytes_, how=how, tone=tone, kw=kw)


def _hidden_run(cmd, idle=180):
    try:
        return fkproc.run(cmd, capture_output=True, text=True, timeout=idle, moving=True, errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def firefox_db_name(filename):
    """Firefox names IndexedDB files <hash><letters taken from both ends of the database name>:
    '3870112724rsegmnoittet-es.sqlite' -> 'remote-settings'. Undo it to learn what the database is."""
    s = re.sub(r"^\d+", "", re.sub(r"\.(sqlite|files)$", "", filename))
    return s[0::2] + s[1::2][::-1]


# --------------------------------------------------------------------------------------------- Windows parts
def store_packages(D):
    """Windows' own package list. As administrator: every account (Installed or only Staged, i.e. downloaded and
    waiting for that account's next sign-in) and what Windows provisions for new accounts."""
    if sys.platform != "win32":
        return {}
    admin = D.is_admin()
    script = ("$P='%s'; $o=@{}; $o.me=@(Get-AppxPackage | ? { $_.Name -match $P } | "
              "select Name,Version,InstallLocation,SignatureKind); " % STORE_MATCH)
    if admin:
        script += ("$o.all=@(Get-AppxPackage -AllUsers | ? { $_.Name -match $P } | % { [pscustomobject]@{Name=$_.Name;"
                   "Version=$_.Version.ToString();InstallLocation=$_.InstallLocation;Users=@($_.PackageUserInformation |"
                   " % { [string]$_.UserSecurityId.Username + '=' + [string]$_.InstallState })} }); "
                   "$o.prov=@(Get-AppxProvisionedPackage -Online | ? { $_.DisplayName -match $P } | "
                   "select DisplayName,Version,InstallLocation); ")
    script += "$o | ConvertTo-Json -Depth 5 -Compress"
    out = _hidden_run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
    try:
        return json.loads(out[out.index("{"):]) if "{" in out else {}
    except ValueError:
        return {}


def _label(name):
    for k, v in STORE.items():
        if name.lower() == k.lower():
            return v
    return "fx_p_other"


def windows_rows(D, rows):
    admin = D.is_admin()
    got = store_packages(D)
    mine = {p.get("Name", ""): p for p in (got.get("me") or [])}
    for name, p in sorted(mine.items()):
        loc = p.get("InstallLocation") or ""
        system = "\\systemapps\\" in loc.lower() or p.get("SignatureKind") == "System"
        rows.append(row("fx_a_store", _label(name), "fx_s_system" if system else "fx_s_you", loc, size_of(loc) if loc else 0,
                        "fx_h_windows" if system else "fx_h_choice4", "info" if system else "active",
                        n=name, v=p.get("Version", "")))
    if admin:
        for p in got.get("all") or []:
            for u in p.get("Users") or []:
                who, _, st = u.rpartition("=")
                if p.get("Name") in mine and who.lower().endswith("\\" + os.environ.get("USERNAME", "").lower()):
                    continue
                rows.append(row("fx_a_store", _label(p.get("Name", "")), "fx_s_staged" if st.lower() == "staged" else
                                "fx_s_other_acc", p.get("InstallLocation") or "", 0, "fx_h_choice4", "active",
                                n=p.get("Name", ""), v=p.get("Version", ""), u=who or "?", st=st))
        for p in got.get("prov") or []:
            rows.append(row("fx_a_store", _label(p.get("DisplayName", "")), "fx_s_prov", p.get("InstallLocation") or "", 0,
                            "fx_h_choice4", "active", n=p.get("DisplayName", ""), v=p.get("Version", "")))
    # what the apps left in this account (their own folder), installed or not
    pk = os.path.join(D.TOK.get("LOCAL") or "", "Packages")
    for e in D.safe_scandir(pk):
        name = e.name.split("_")[0]
        if e.is_dir() and re.search(STORE_MATCH, name, re.I):
            gone = name not in mine
            rows.append(row("fx_a_data", _label(name), "fx_s_orphan" if gone else "fx_s_appdata", e.path, size_of(e.path),
                            "fx_h_left" if gone else "fx_h_choice4", "active" if gone else "info", n=name))
    # the WindowsApps folder: only an administrator may look inside
    wa = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "WindowsApps")
    try:
        names = os.listdir(wa)
    except OSError:
        names = None
    for n in sorted(names or []):
        if re.search(STORE_MATCH, n.split("_")[0], re.I):
            rows.append(row("fx_a_store", _label(n.split("_")[0]), "fx_s_folder", os.path.join(wa, n), 0,
                            "fx_h_choice4", "active", n=n.split("_")[0]))
    # Recall, the optional Windows feature
    if admin:
        out = _hidden_run(["dism", "/online", "/get-featureinfo", "/featurename:Recall", "/English"], 120)
        m = re.search(r"State : (\w+)", out)
        if m:
            on = m.group(1).lower() == "enabled"
            rows.append(row("fx_a_feature", "fx_f_recall", "fx_v_on" if on else "fx_v_off", "Recall", 0,
                            "fx_h_feature", "active" if on else "off"))
    else:
        rows.append(row("fx_a_store", "fx_noadmin", "fx_s_noadmin", wa, 0, "fx_h_admin", "info"))
    # registry: Windows' own notes, policies, the taskbar button
    try:
        import winreg
    except ImportError:
        winreg = None
    if winreg and sys.platform == "win32":
        for hive, key, value, label, meaning in REG:
            v = None
            try:
                with winreg.OpenKey(getattr(winreg, "HKEY_CURRENT_USER" if hive == HKCU else "HKEY_LOCAL_MACHINE"), key) as k:
                    v = winreg.QueryValueEx(k, value)[0]
            except OSError:
                pass
            if v is None:
                if label in ("fx_r_avail", "fx_r_reason"):
                    continue                                  # Windows writes these only where Copilot ever was
                rows.append(row("fx_a_reg", label, "fx_v_unset", "%s\\%s\\%s" % (hive, key, value)))
                continue
            st = meaning.get(v) if isinstance(v, int) else None
            tone = {"fx_v_off": "off", "fx_v_hidden": "off", "fx_v_no": "off", "fx_v_on": "active",
                    "fx_v_shown": "active", "fx_v_yes": "active"}.get(st, "info")
            rows.append(row("fx_a_reg", label, st or "fx_v_raw", "%s\\%s\\%s" % (hive, key, value), tone=tone, v=v))
        for svc, label in SERVICES.items():
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\\" + svc) as k:
                    start = winreg.QueryValueEx(k, "Start")[0]
            except OSError:
                continue
            state = re.search(r"STATE\s+:\s+\d+\s+(\w+)", _hidden_run(["sc", "query", svc], 30))
            st = SVC_START.get(start, "fx_v_raw")
            rows.append(row("fx_a_svc", label, st, svc, 0, "fx_h_windows", "off" if start == 4 else "active",
                            v=start, run=(state.group(1) if state else "?")))
        for hive in (HKCU, HKLM):
            try:
                with winreg.OpenKey(getattr(winreg, "HKEY_CURRENT_USER" if hive == HKCU else "HKEY_LOCAL_MACHINE"),
                                    r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                    i = 0
                    while True:
                        n, data, _t = winreg.EnumValue(k, i)
                        i += 1
                        if re.search(r"copilot", "%s %s" % (n, data), re.I):
                            rows.append(row("fx_a_start", "fx_l_run", "fx_s_autostart",
                                            "%s\\...\\Run\\%s = %s" % (hive, n, data), 0, "fx_h_startup", "active"))
            except OSError:
                pass
    # scheduled tasks, shortcuts and command names
    for line in (_hidden_run(["schtasks", "/query", "/fo", "csv", "/nh"], 120) if sys.platform == "win32" else "").splitlines():
        cells = [x.strip('"') for x in line.split('","')]
        if cells and re.search(r"(?i)copilot|recall|\\windowsai\\", cells[0]):
            rows.append(row("fx_a_start", "fx_l_task", "fx_v_raw", cells[0], 0, "fx_h_startup",
                            "off" if "disabled" in line.lower() else "active", v=cells[-1]))
    menus = [os.path.join(D.TOK.get("APPDATA") or "", "Microsoft", "Windows", "Start Menu"),
             os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Microsoft", "Windows", "Start Menu")]
    for m in menus:
        for root, _d, files in os.walk(m):
            for f in files:
                if re.search(r"(?i)copilot", f):
                    rows.append(row("fx_a_start", "fx_l_github" if "github" in f.lower() else "fx_l_ms", "fx_s_shortcut",
                                    os.path.join(root, f), 0, "fx_h_info", "info"))
    alias = os.path.join(D.TOK.get("LOCAL") or "", "Microsoft", "WindowsApps")
    for e in D.safe_scandir(alias):
        if re.search(r"(?i)copilot", e.name):
            rows.append(row("fx_a_start", "fx_l_alias", "fx_s_alias", e.path, 0, "fx_h_choice4", "active"))


# --------------------------------------------------------------------------------------------- browsers
def browser_rows(D, rows):
    for browser, root in chromium_roots(D):
        if not os.path.isdir(root):
            continue
        profiles = [root] + [e.path for e in D.safe_scandir(root)
                             if e.is_dir() and (e.name == "Default" or e.name.startswith("Profile "))]
        for where in profiles:
            table = CHROMIUM_TOP if where == root else CHROMIUM_PROFILE
            for e in D.safe_scandir(where):
                if not e.is_dir():
                    continue
                key = e.name.lower()
                known = table.get(key)
                if not known and not (where == root and MODEL_WORDS.search(key)):
                    continue
                label, gen = known or ("fx_b_unknown", False)
                b = size_of(e.path)
                rows.append(row("fx_a_browser", label, "fx_s_gen" if gen else "fx_s_small", e.path, b, "fx_h_browser",
                                "active" if gen else "info", b_=browser))
    for base in firefox_roots(D):
        for prof in D.safe_scandir(base):
            if not prof.is_dir():
                continue
            prefs = os.path.join(prof.path, "prefs.js")
            try:
                with open(prefs, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        m = re.match(r'user_pref\("(browser\.ml\.[^"]+)",\s*(.+)\);', line.strip())
                        if m:
                            rows.append(row("fx_a_browser", "fx_f_pref", "fx_v_raw", prefs + "  " + m.group(1), 0,
                                            "fx_h_browser", "info", b_="Firefox", v=m.group(2)))
            except OSError:
                pass
            idb = os.path.join(prof.path, "storage", "permanent", "chrome", "idb")
            for e in D.safe_scandir(idb):
                db = firefox_db_name(e.name)
                if MODEL_WORDS.search(db):
                    b = size_of(e.path)
                    rows.append(row("fx_a_browser", "fx_f_models", "fx_s_gen", e.path, b, "fx_h_browser", "active",
                                    b_="Firefox", db=db))


# --------------------------------------------------------------------------------------------- model files anywhere
# A model hides under any folder name, so the file TYPE tells: these extensions hold AI model weights.
MODEL_EXT = {".gguf": "fx_e_gguf", ".ggml": "fx_e_gguf", ".safetensors": "fx_e_weights", ".onnx": "fx_e_onnx",
             ".ort": "fx_e_onnx", ".tflite": "fx_e_tflite", ".pte": "fx_e_torch", ".pt": "fx_e_torch",
             ".pth": "fx_e_torch", ".mlmodel": "fx_e_coreml", ".mlpackage": "fx_e_coreml", ".mlmodelc": "fx_e_coreml"}
MODEL_MIN = 512 * 1024                     # smaller files are tables and tests, not models
# a folder that only groups programs (vendor or "Programs"): the program is one level deeper
CONTAINERS = {"programs", "microsoft", "google", "mozilla", "packages", "apple", "common files", "lenovo", "intel",
              "nvidia corporation", "amd", "jetbrains", "adobe", "programdata"}
SKIP_DIRS = {"node_modules", ".git", "windowsapps", "winsxs", "$recycle.bin", "__pycache__", "site-packages"}


def model_roots(D):
    h, t = D.HOME, D.TOK
    if D.OSK == "w":
        return [p for p in (t.get("LOCAL"), t.get("APPDATA"), os.environ.get("ProgramFiles"),
                            os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramData")) if p]
    if D.OSK == "m":
        return [os.path.join(h, "Library", "Application Support"), os.path.join(h, "Library", "Caches"),
                "/Applications"]
    return [os.path.join(h, ".config"), os.path.join(h, ".local", "share"), os.path.join(h, ".cache"),
            os.path.join(h, "snap"), os.path.join(h, ".var", "app"), "/opt", "/usr/lib", "/usr/share"]


def _app(owner):
    r"""'C:\Program Files\Microsoft Office' -> 'Microsoft Office'; '...\Local\Microsoft\Edge' -> 'Microsoft\Edge'."""
    parent, base = os.path.split(owner)
    return os.path.join(os.path.basename(parent), base) if os.path.basename(parent).lower() in CONTAINERS else base


def model_file_rows(D, rows):
    r"""Every AI model file under the program folders, grouped by the program that keeps it (the first two
    folders below the root, e.g. Local\Google\Chrome). Files inside a place already listed above are skipped."""
    covered = tuple(os.path.normcase(r["path"]) + os.sep for r in rows if r.get("path") and os.path.isdir(r["path"]))
    groups = {}
    for root in model_roots(D):
        if not os.path.isdir(root):
            continue
        for here, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
            if getattr(D, "SC", None) is not None and hasattr(D.SC, "STATUS"):
                D.SC.STATUS.where = here
            nh = os.path.normcase(here) + os.sep
            if covered and nh.startswith(covered):
                dirs[:] = []
                continue
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext not in MODEL_EXT:
                    continue
                full = os.path.join(here, f)
                try:
                    b = os.path.getsize(full)
                except OSError:
                    continue
                if b < MODEL_MIN:
                    continue
                rel = os.path.relpath(full, root).split(os.sep)[:-1]
                depth = 2 if rel and rel[0].lower() in CONTAINERS else 1
                owner = os.path.join(root, *rel[:depth]) if rel else root
                g = groups.setdefault(owner, {"files": [], "bytes": 0, "kinds": set()})
                g["files"].append((b, full))
                g["bytes"] += b
                g["kinds"].add(MODEL_EXT[ext])
    for owner, g in sorted(groups.items(), key=lambda x: -x[1]["bytes"]):
        g["files"].sort(reverse=True)
        r = row("fx_a_models", "fx_m_found" if len(g["files"]) > 1 else "fx_m_found1", "fx_s_kinds", owner, g["bytes"], "fx_h_model", "active",
                k=len(g["files"]), app=_app(owner), kinds=" + ".join(sorted(g["kinds"])))
        r["files"] = g["files"]
        r["kinds"] = sorted(g["kinds"])
        rows.append(r)


# --------------------------------------------------------------------------------------------- where a profile came from
NAMED_IN = [("{HOME}", ".claude", "skills"), ("{HOME}", ".claude", "agents"), ("{HOME}", ".claude", "commands"),
            ("{HOME}", ".codex"), ("{HOME}", ".gemini"), ("{HOME}", ".config", "opencode"), ("{HOME}", ".kiro"),
            ("{HOME}", "Documents", "Scripts"), ("{HOME}", "bin"), ("{HOME}", ".local", "bin")]
TEXT_EXT = (".md", ".txt", ".ps1", ".psm1", ".py", ".bat", ".cmd", ".sh", ".js", ".mjs", ".ts", ".json", ".yaml", ".yml",
            ".toml")
PS_HISTORY = ("{APPDATA}", "Microsoft", "Windows", "PowerShell", "PSReadLine", "ConsoleHost_history.txt")


def named_in(D, name, limit=3, max_files=40000):
    """Skills, agent instructions, scripts and the PowerShell history that name this folder: who started it.
    Small text files only, at most max_files read; .git and node_modules are skipped."""
    found, seen = [], 0
    places = [os.path.join(*[(D.TOK.get("APPDATA") or "") if p == "{APPDATA}" else p for p in PS_HISTORY])]
    for parts in NAMED_IN:
        places.append(os.path.join(D.HOME, *parts[1:]))
    needle = name.lower()
    for place in places:
        files = [place] if os.path.isfile(place) else []
        if os.path.isdir(place):
            for root, dirs, fs in os.walk(place):
                dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".git")]
                files.extend(os.path.join(root, f) for f in fs if f.lower().endswith(TEXT_EXT))
                if len(files) > max_files:
                    break
        for f in files:
            seen += 1
            if seen > max_files or len(found) >= limit:
                return found
            try:
                if os.path.getsize(f) > 2 * 1024 * 1024:
                    continue
                with open(f, encoding="utf-8", errors="replace") as fh:
                    for n, line in enumerate(fh, 1):
                        if needle in line.lower():
                            found.append((f, n))
                            break
            except OSError:
                pass
    return found


def _ext_name(d):
    """An extension's name from its manifest; '__MSG_x__' names are looked up in its default language."""
    try:
        with open(os.path.join(d, "manifest.json"), encoding="utf-8-sig") as fh:
            m = json.load(fh)
    except (OSError, ValueError):
        return None
    name = m.get("name") or "?"
    mm = re.fullmatch(r"__MSG_(\w+)__", name)
    if mm:
        try:
            with open(os.path.join(d, "_locales", m.get("default_locale", "en"), "messages.json"), encoding="utf-8-sig") as fh:
                msgs = {k.lower(): v.get("message") for k, v in json.load(fh).items()}
            name = msgs.get(mm.group(1).lower()) or name
        except (OSError, ValueError, AttributeError):
            pass
    return name


def profile_origin(D, path):
    """Facts that tell where a separate profile came from, each a (text key, values) pair. Read only: the history
    database is opened read-only and only page addresses are read (no passwords, no cookies, no account address)."""
    notes = []
    hits = named_in(D, os.path.basename(path))
    notes += [("fx_o_named", dict(f=f, n=n)) for f, n in hits] or [("fx_o_nobody", {})]
    prof = os.path.join(path, "Default")
    try:
        import sqlite3
        db = sqlite3.connect("file:%s?mode=ro&immutable=1" % os.path.join(prof, "History").replace("\\", "/"), uri=True)
        try:
            first = []
            for (u,) in db.execute("select urls.url from visits join urls on urls.id = visits.url order by visit_time"):
                m = re.match(r"https?://([^/?#]+)([^?#]*)", u or "")
                if m and not m.group(1).startswith(("accounts.", "consent.")) and "/accounts/" not in m.group(2):
                    short = (m.group(1) + m.group(2))[:70]
                    if short not in first:
                        first.append(short)
                if len(first) >= 3:
                    break
        finally:
            db.close()
        if first:
            notes.append(("fx_o_pages", dict(x=" · ".join(first))))
    except Exception:
        pass
    names = []
    for e in D.safe_scandir(os.path.join(prof, "Extensions")):
        vers = [v.path for v in D.safe_scandir(e.path) if v.is_dir()]
        n = _ext_name(sorted(vers)[-1]) if vers else None
        if n and not n.startswith("__MSG_"):
            names.append(n)
    if names:
        notes.append(("fx_o_ext", dict(x=", ".join(sorted(set(names))))))
    try:
        with open(os.path.join(path, "Local State"), encoding="utf-8") as fh:
            cache = json.load(fh).get("profile", {}).get("info_cache", {})
        signed = any(v.get("user_name") for v in cache.values())
        notes.append(("fx_o_signed" if signed else "fx_o_notsigned", {}))
    except (OSError, ValueError, AttributeError):
        pass
    return notes


def stray_profiles(D, rows):
    """A browser started by a program or script with its own data folder (chrome --user-data-dir=...): it has
    Chrome's 'Last Browser' and 'Local State' files but is none of the browsers' own folders. Read only."""
    known = {os.path.normcase(r) for _b, r in chromium_roots(D)}
    bases = [D.TOK.get("LOCAL"), D.TOK.get("APPDATA")] if D.OSK == "w" else [os.path.join(D.HOME, ".config"), D.HOME]
    for base in [b for b in bases if b]:
        for e in D.safe_scandir(base):
            if not e.is_dir() or os.path.normcase(e.path) in known:
                continue
            if os.path.isfile(os.path.join(e.path, "Last Browser")) and os.path.isfile(os.path.join(e.path, "Local State")):
                try:
                    with open(os.path.join(e.path, "Last Browser"), "rb") as fh:
                        exe = fh.read().decode("utf-16-le", "replace").strip(chr(0)).strip() or "?"
                except OSError:
                    exe = "?"
                when = max((os.path.getmtime(x.path) for x in D.safe_scandir(e.path)), default=0)
                made = os.path.getctime(e.path) if D.OSK == "w" else min(
                    (os.path.getmtime(x.path) for x in D.safe_scandir(e.path)), default=0)
                r = row("fx_a_browser", "fx_b_profile", "fx_s_profile", e.path, size_of(e.path), "fx_h_profile",
                        "active", exe=exe, d=time.strftime("%Y-%m-%d %H:%M", time.localtime(when)),
                        c=time.strftime("%Y-%m-%d %H:%M", time.localtime(made)))
                r["notes"] = profile_origin(D, e.path)
                rows.append(r)


# --------------------------------------------------------------------------------------------- what may be removed
# Which rows the person may send to the Recycle Bin, and what they lose (text key). Everything else stays:
# Windows' own parts, Store apps (choice 4), registry values, lists of models.
LOSE = {"fx_b_nano": "fx_lose_gen", "fx_b_phi": "fx_lose_gen", "fx_f_models": "fx_lose_gen",
        "fx_b_autofill": "fx_lose_autofill", "fx_b_suggest": "fx_lose_suggest", "fx_b_lang": "fx_lose_translate",
        "fx_b_translate": "fx_lose_translate", "fx_b_speech": "fx_lose_speech", "fx_b_screenai": "fx_lose_screen",
        "fx_b_store": "fx_lose_store", "fx_b_unknown": "fx_lose_unknown", "fx_m_found": "fx_lose_program",
        "fx_m_found1": "fx_lose_program", "fx_b_profile": "fx_lose_profile"}
# The browsers' own rule that stops the generative model coming back: GenAILocalFoundationalModelSettings = 1
# ("do not download the model"; Chrome also deletes one it already has).
POLICY = {"Chrome": r"SOFTWARE\Policies\Google\Chrome", "Edge": r"SOFTWARE\Policies\Microsoft\Edge"}
POLICY_VALUE = "GenAILocalFoundationalModelSettings"


def lose_key(r):
    if r.get("status") == "fx_s_orphan":
        return "fx_lose_orphan"
    return LOSE.get(r["label"])


def removable(rows):
    return [r for r in rows if lose_key(r) and r.get("path") and os.path.exists(r["path"])
            and sum(b for _p, b in targets(r)) > 0]          # an empty folder frees nothing: not offered


def targets(r):
    """What actually moves: for a program's model files only those files, never the program's folder."""
    if r["label"] in ("fx_m_found", "fx_m_found1"):
        return [(p, b) for b, p in r.get("files", [])]
    return [(r["path"], r["bytes"])]


def firefox_profile(path):
    """.../<profile>/storage/permanent/chrome/idb/<db> -> .../<profile>"""
    p = path
    for _ in range(5):
        p = os.path.dirname(p)
    return p


def parse_pick(ans, n):
    """'1 3 5-7' or '1,3' -> [1, 3, 5, 6, 7]; anything else is ignored. Never more than n."""
    out = []
    for part in re.split(r"[\s,;]+", ans.strip()):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        out.extend(k for k in range(min(a, b), max(a, b) + 1) if 1 <= k <= n and k not in out)
    return out


# --------------------------------------------------------------------------------------------- AI browser extensions
# An extension is AI when its own name or description says so. Whole words only: "maintain" is not "ai".
AI_EXT = re.compile(r"(?i)(?<![a-z])(ai|a\.i\.|gpt|chatgpt|openai|claude|anthropic|gemini|bard|copilot|llm|"
                    r"perplexity|grammarly|monica|merlin|sider|harpa|maxai|writesonic|jasper|quillbot|wordtune|"
                    r"poe|mistral|deepseek|qwen|kimi|grok|chatbot|genai|generative|language model)(?![a-z])")
EXT_PAGE = {"Chrome": "chrome://extensions", "Chromium": "chrome://extensions", "Edge": "edge://extensions",
            "Brave": "brave://extensions", "Vivaldi": "vivaldi://extensions", "Opera": "opera://extensions",
            "Firefox": "about:addons"}
ALL_SITES = {"<all_urls>", "*://*/*", "http://*/*", "https://*/*"}


def _msg(d, m, text):
    """'__MSG_x__' -> the text in the extension's own default language."""
    mm = re.fullmatch(r"__MSG_(\w+)__", text or "")
    if not mm:
        return text or ""
    try:
        with open(os.path.join(d, "_locales", m.get("default_locale", "en"), "messages.json"), encoding="utf-8-sig") as fh:
            msgs = {k.lower(): v.get("message") for k, v in json.load(fh).items()}
        return msgs.get(mm.group(1).lower()) or ""
    except (OSError, ValueError, AttributeError):
        return ""


def _ext_states(profile):
    """id -> True (on) / False (off) from the profile's settings; a missing id is unknown."""
    out = {}
    for name in ("Preferences", "Secure Preferences"):
        try:
            with open(os.path.join(profile, name), encoding="utf-8") as fh:
                settings = json.load(fh).get("extensions", {}).get("settings", {})
        except (OSError, ValueError, AttributeError):
            continue
        for i, v in settings.items():
            if isinstance(v, dict) and ("state" in v or "disable_reasons" in v):
                out[i] = v.get("state", 1) == 1 and not v.get("disable_reasons")
    return out


def extension_rows(D, rows):
    """Every AI extension in every profile of every browser: its own name, whether it is on, whether it can read
    every page, and the browser page that removes it. Read only: the browser removes extensions itself (moving
    the folder would leave it half there and sync would bring it back)."""
    for browser, root in chromium_roots(D):
        if not os.path.isdir(root):
            continue
        for prof in D.safe_scandir(root):
            if not prof.is_dir() or not (prof.name == "Default" or prof.name.startswith("Profile ")):
                continue
            states = _ext_states(prof.path)
            for e in D.safe_scandir(os.path.join(prof.path, "Extensions")):
                vers = sorted(v.path for v in D.safe_scandir(e.path) if v.is_dir())
                if not vers:
                    continue
                try:
                    with open(os.path.join(vers[-1], "manifest.json"), encoding="utf-8-sig") as fh:
                        m = json.load(fh)
                except (OSError, ValueError):
                    continue
                name, desc = _msg(vers[-1], m, m.get("name")), _msg(vers[-1], m, m.get("description"))
                if not AI_EXT.search(name + " " + desc):
                    continue
                perms = set(m.get("host_permissions", [])) | set(m.get("permissions", []))
                for cs in m.get("content_scripts", []):
                    perms |= set(cs.get("matches", []))
                on = states.get(e.name)
                r = row("fx_a_ext", "fx_x_ext", "fx_s_ext_on" if on is not False else "fx_s_ext_off", e.path,
                        size_of(e.path), "fx_h_ext", "active" if on is not False else "off", name=name, b_=browser,
                        p=prof.name, v=m.get("version", "?"), u=EXT_PAGE.get(browser, ""))
                r["notes"] = ([("fx_x_all", {})] if perms & ALL_SITES else []) + \
                             ([("fx_x_desc", dict(x=desc[:140]))] if desc else [])
                rows.append(r)
    for base in firefox_roots(D):
        for prof in D.safe_scandir(base):
            try:
                with open(os.path.join(prof.path, "extensions.json"), encoding="utf-8") as fh:
                    addons = json.load(fh).get("addons", [])
            except (OSError, ValueError, AttributeError):
                continue
            for a in addons:
                loc_ = str(a.get("location", ""))
                if a.get("type") != "extension" or loc_ == "app-builtin" or loc_.startswith("app-system"):
                    continue
                loc = a.get("defaultLocale") or {}
                name, desc = loc.get("name") or a.get("id", "?"), loc.get("description") or ""
                if not AI_EXT.search(name + " " + desc):
                    continue
                perms = set((a.get("userPermissions") or {}).get("origins", []))
                on = bool(a.get("active"))
                path = a.get("path") or prof.path
                r = row("fx_a_ext", "fx_x_ext", "fx_s_ext_on" if on else "fx_s_ext_off", path,
                        size_of(path) if os.path.exists(path) else 0, "fx_h_ext", "active" if on else "off",
                        name=name, b_="Firefox", p=prof.name, v=a.get("version", "?"), u=EXT_PAGE["Firefox"])
                r["notes"] = ([("fx_x_all", {})] if perms & ALL_SITES else []) + \
                             ([("fx_x_desc", dict(x=desc[:140]))] if desc else [])
                rows.append(r)


# --------------------------------------------------------------------------------------------- since the last check
VOLATILE = {"d", "c"}          # dates that move on every run are not a change


def fingerprint(r):
    """(what it is, what state it is in): the same trace keeps its key between checks; its state may change."""
    kw = {k: v for k, v in r["kw"].items() if k not in VOLATILE}
    key = "|".join([r["area"], r["label"], r.get("path") or "", "" if r.get("path") else json.dumps(kw, sort_keys=True)])
    return key, "|".join([r["status"], r["tone"], json.dumps(kw, sort_keys=True, default=str)])


def snapshot(rows, label_of, status_of):
    """What to keep for the next check: key, state, and the words shown, so a gone trace can still be named."""
    out = []
    for r in rows:
        key, state = fingerprint(r)
        out.append(dict(key=key, state=state, text=label_of(r), status=status_of(r), path=r.get("path") or ""))
    return out


def last_snapshot(out_dir, skip=""):
    """The newest AI-CHECK-*.json in out_dir (not `skip`): (its time 'YYYY-MM-DD HH:MM', its rows) or (None, None)."""
    try:
        names = sorted(n for n in os.listdir(out_dir) if re.fullmatch(r"AI-CHECK-\d{8}-\d{6}\.json", n) and n != skip)
    except OSError:
        return None, None
    for n in reversed(names):
        try:
            with open(os.path.join(out_dir, n), encoding="utf-8") as fh:
                rows = json.load(fh)
            t = n[9:17] + n[18:22]
            return "%s-%s-%s %s:%s" % (t[:4], t[4:6], t[6:8], t[8:10], t[10:12]), rows
        except (OSError, ValueError):
            continue
    return None, None


def compare(prev, rows):
    """Against the last check: which rows are NEW, which CHANGED (with their old status), which are GONE."""
    before = {p["key"]: p for p in prev}
    new, changed, seen = set(), {}, set()
    for k, r in enumerate(rows):
        key, state = fingerprint(r)
        seen.add(key)
        if key not in before:
            new.add(k)
        elif before[key]["state"] != state:
            changed[k] = before[key]["status"]
    return new, changed, [p for p in prev if p["key"] not in seen]


def audit(D):
    """Every row, in a fixed order: Windows first, then the browsers, then model files anywhere else."""
    rows = []
    if D.OSK == "w":
        windows_rows(D, rows)
    browser_rows(D, rows)
    extension_rows(D, rows)
    stray_profiles(D, rows)
    model_file_rows(D, rows)
    return rows


AREAS = ["fx_a_store", "fx_a_data", "fx_a_feature", "fx_a_svc", "fx_a_reg", "fx_a_start", "fx_a_browser",
         "fx_a_ext", "fx_a_models"]


if __name__ == "__main__":                       # a quick look without the cleaner: python ai_cleaner_forensic.py
    sys.exit("run the cleaner and choose 8, or: AI.providers.Cleaner.py --do audit")
