"""Which machine are we on, and where are the tools?

Every difference between Windows and Debian lives here or in a tool's own
small adapter, never scattered through the harness code. Callers ask
`host()` once and branch on facts, not on guesses.
"""
import os
import platform
import shutil
import sys
from functools import lru_cache
from pathlib import Path

# Places tools hide on Windows that are not on PATH by default.
WINDOWS_EXTRA = {
    "soffice": [r"C:\Program Files\LibreOffice\program\soffice.exe",
                r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"],
    "pdftotext": [r"C:\Program Files\Git\mingw64\bin\pdftotext.exe"],
    "pwsh": [r"C:\Program Files\PowerShell\7\pwsh.exe"],
    "bash": [r"C:\Program Files\Git\bin\bash.exe"],
}


def _os_release():
    data = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                data[k] = v.strip().strip('"')
    except OSError:
        pass
    return data


SYSTEMS = {"win32": "Windows", "linux": "Linux", "darwin": "Darwin"}


def _windows():
    """-> (release, machine) of a home Windows 10 or 11 from what the process already knows, else None. 2026-12-30:
    `platform.system()` asks the WMI service for them: 3.5 MB and 40 ms at the start of EVERY fieldkit command."""
    v = sys.getwindowsversion()
    machine = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE")
    if v.major != 10 or v.product_type != 1 or not machine:
        return None                                  # an older Windows or a server has names of its own: ask as before
    return ("11" if v.build >= 22000 else "10"), machine


@lru_cache(maxsize=1)
def host():
    """Facts about this machine, as a plain dict (JSON-safe)."""
    system = SYSTEMS.get(sys.platform) or platform.system()
    known = _windows() if sys.platform == "win32" else None
    info = {
        "system": system,                     # Windows | Linux | Darwin
        "is_windows": system == "Windows",
        "is_linux": system == "Linux",
        "is_mac": system == "Darwin",         # 2026-10-23: the first Mac (a 2011 Air, 10.13) met the harness
        "release": known[0] if known else platform.release(),
        "machine": known[1] if known else platform.machine(),
        "python": sys.version.split()[0],
        "distro": None,
        "distro_like": [],
        "cpus": os.cpu_count() or 1,
    }
    if info["is_linux"]:
        rel = _os_release()
        info["distro"] = rel.get("ID")
        info["distro_like"] = rel.get("ID_LIKE", "").split()
    return info


def is_debian_family():
    h = host()
    return h["is_linux"] and (h["distro"] in ("debian", "ubuntu") or "debian" in h["distro_like"])


# Where programs live that a user's PATH often lacks: the sbin folders (nft, dnsmasq, ip) and sudo's secure_path.
# 2026-11-12: `doctor --for leakgate` said "NOT READY: nftables, dnsmasq" with both installed in /usr/sbin.
SBIN_DIRS = ["/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]   # root's secure_path


def tool_dirs(runs_as="user"):
    """The folders a program is looked for in: PATH (user only) + sbin dirs; for root only sudo's secure_path
    (a program in ~/.local/bin is invisible to a tool that runs under sudo)."""
    if host()["is_windows"]:
        return os.environ.get("PATH", "").split(os.pathsep)
    if runs_as == "root":
        return list(SBIN_DIRS)
    dirs = os.environ.get("PATH", "").split(os.pathsep) + SBIN_DIRS + [os.path.expanduser("~/.local/bin")]
    return list(dict.fromkeys(d for d in dirs if d))


def find_tool(name, extra=None, runs_as="user"):
    """Full path to a program, or None. Looks on PATH, the sbin folders (the PATH the tool will run under: root's
    secure_path when runs_as="root"), then known locations."""
    found = shutil.which(name, path=os.pathsep.join(tool_dirs(runs_as))) if runs_as == "root" else shutil.which(name)
    if found:
        return found
    if not host()["is_windows"]:
        found = shutil.which(name, path=os.pathsep.join(tool_dirs(runs_as)))
        if found:
            return found
    candidates = list(extra or [])
    if host()["is_windows"]:
        candidates += WINDOWS_EXTRA.get(name, [])
    for c in candidates:
        if Path(c).is_file():
            return str(c)
    return None


def this_platform():
    """'windows', 'linux' or 'macos': the word cards use in `platforms`."""
    h = host()
    return "windows" if h["is_windows"] else "linux" if h["is_linux"] else \
        "macos" if h["system"] == "Darwin" else h["system"].lower()


def platform_ok(platforms):
    """True if this host is in a stage/tool's platform list.

    platforms: None/[] = anywhere; entries are 'windows', 'linux', 'debian', 'macos' (cards write it 'darwin', the
    word platformcheck knows; 2026-10-26: a card saying darwin was refused on every Mac, because only 'macos' was read).
    """
    if not platforms:
        return True
    h = host()
    for p in platforms:
        if p == "windows" and h["is_windows"]:
            return True
        if p == "linux" and h["is_linux"]:
            return True
        if p == "debian" and is_debian_family():
            return True
        if p in ("macos", "darwin") and h["system"] == "Darwin":
            return True
    return False


def platform_refusal(name, platforms, why=None):
    """None when `name` runs on this system, else the sentence that says it does not, why, and what to do.

    The one place the harness decides "this tool is not for this machine" (owner, 2026-10-20: "the harness queries
    the os on which operating system is and never tries to run stuff that won't work on that operating system").
    Used by the command line (cli.platform_gate), agent.run and agent.discover, so a person, a script and a model
    all meet the same rule before anything starts."""
    if platform_ok(platforms):
        return None
    because = f" ({why})" if why else ""
    return (f"'{name}' runs on {', '.join(platforms)} only{because}; this machine is {this_platform()}. "
            "Nothing was started. NEXT: use a tool made for this system (fieldkit agent discover), or run this one "
            f"on a {' or '.join(platforms)} machine.")


def os_row(rows, platforms, name, check):
    """Append one check row that declares the systems it is for (P9, owner 2026-11-12: "the harness needs to be aware
    of what operating system is running"). `check` is a callable returning (ok, evidence); it runs only where
    `platforms` includes this system. Elsewhere the row is `not-this-platform` (Rule 6): ok, never a FAIL, and its
    evidence says which system it is for. The Linux twin of a Windows row is a second os_row with its own platforms."""
    if not platform_ok(platforms):
        rows.append({"check": name, "ok": True, "status": "not-this-platform",
                     "evidence": f"not-this-platform: a {'/'.join(platforms)} check; this machine is {this_platform()}"})
        return rows[-1]
    ok, evidence = check()
    rows.append({"check": name, "ok": bool(ok), "evidence": evidence})
    return rows[-1]
