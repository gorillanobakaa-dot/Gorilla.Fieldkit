"""Read the signs of a developer setup on this computer, offline (G11.36, the experience layer).

The patterns are data (patterns.yaml); this file only knows how to read one kind of sign each. Nothing here writes,
starts a program or opens a network connection: a sign is a file, a program on PATH, the operating system, the
computer's maker, or a Windows registry value.
"""
import os
import re
import shutil
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).resolve().parent
PATTERNS = HERE / "patterns.yaml"
AGENTS = HERE / "agents.yaml"
MAX_DEPTH = 3
#: folders a marker search never walks into: huge, generated, or not ours
SKIP = {"node_modules", ".git", ".hg", "__pycache__", "AppData", "Library", ".cache", "obj-x86_64-pc-linux-gnu",
        "target", "build", "dist", ".venv", "venv", "$Recycle.Bin", "OneDrive"}


def load(path=None):
    data = load_yaml(Path(path or PATTERNS).read_text(encoding="utf-8")) or {}
    return data


def expand(p):
    """~, %VAR% and $VAR expanded; an unset %VAR% leaves the path unmatched rather than guessed."""
    s = os.path.expandvars(os.path.expanduser(str(p)))
    if re.search(r"%[^%]+%", s):
        return None
    return Path(s)


def home_short(p):
    try:
        return "~/" + Path(p).resolve().relative_to(Path.home().resolve()).as_posix()
    except (ValueError, OSError):
        return Path(p).as_posix()


def roots(data, local_cfg=None):
    cfg = local_cfg if local_cfg is not None else _local_cfg()
    rs = cfg.get("experience_roots") or data.get("roots") or ["~"]
    out = []
    for r in rs:
        p = expand(r)
        if p and p.is_dir() and p not in out:
            out.append(p)
    return out


def _local_cfg():
    try:
        from fieldkit.core.settings import local_settings
        return local_settings() or {}
    except Exception:  # noqa: BLE001 - no local settings is the normal case on a fresh install
        return {}


def find_marker(files, search_roots, depth=MAX_DEPTH):
    """-> the first folder (breadth first, depth-limited) that holds every one of `files`, or None."""
    seen = set()
    level = [r for r in search_roots]
    for _ in range(depth + 1):
        nxt = []
        for d in level:
            try:
                key = d.resolve()
            except OSError:
                continue
            if key in seen:
                continue
            seen.add(key)
            if all((d / f).exists() for f in files):
                return d
            try:
                for c in d.iterdir():
                    if c.is_dir() and not c.is_symlink() and c.name not in SKIP and not c.name.startswith("."):
                        nxt.append(c)
            except OSError:
                continue
        level = nxt
    return None


def _model(*parts):
    """The model words once each: family and version often repeat each other."""
    out = []
    for p in parts:
        p = p.strip().lower()
        if p and p not in out:
            out.append(p)
    return " ".join(out)


def hardware():
    """-> (vendor, model) of this computer, lower case, '' when unknown."""
    if sys.platform.startswith("linux"):
        def rd(n):
            try:
                return Path("/sys/class/dmi/id", n).read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                return ""
        return rd("sys_vendor").lower(), _model(rd("product_family"), rd("product_version"))
    if sys.platform == "win32":
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS")
            def q(n):
                try:
                    return str(winreg.QueryValueEx(k, n)[0])
                except OSError:
                    return ""
            return q("SystemManufacturer").lower(), _model(q("SystemFamily"), q("SystemVersion"))
        except OSError:
            return "", ""
    return "", ""


def registry(key, value):
    """-> the value, or None (and always None off Windows)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        hive, _, sub = key.partition("\\")
        h = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}.get(hive)
        if h is None:
            return None
        with winreg.OpenKey(h, sub) as k:
            return winreg.QueryValueEx(k, value)[0]
    except OSError:
        return None


def os_name():
    return "windows" if sys.platform == "win32" else "linux" if sys.platform.startswith("linux") else sys.platform


def read_sign(sign, ctx):
    """-> (found: bool, evidence: str). ctx caches the roots and the hardware between signs."""
    if "os" in sign:
        return os_name() == sign["os"], f"system is {os_name()}"
    if "which" in sign:
        for prog in sign["which"]:
            if shutil.which(prog):
                return True, f"{prog} is on PATH"
        return False, f"none of {', '.join(sign['which'])} on PATH"
    if "exists" in sign:
        for p in sign["exists"]:
            e = expand(p)
            if e is not None and e.exists():
                return True, f"{home_short(e)} exists"
        return False, "none of the paths exist"
    if "marker" in sign:
        hit = find_marker(sign["marker"], ctx["roots"])
        if hit is not None:
            return True, f"{home_short(hit)} holds {', '.join(sign['marker'])}"
        return False, f"no folder holds {', '.join(sign['marker'])}"
    if "hardware" in sign:
        if "hw" not in ctx:
            ctx["hw"] = hardware()
        vendor, model = ctx["hw"]
        want = sign["hardware"]
        ok = bool(vendor) and re.search(want.get("vendor", ""), vendor) is not None and \
            re.search(want.get("model", ""), model) is not None
        return ok, f"hardware is {vendor or 'unknown'} {model}".strip()
    if "registry" in sign:
        r = sign["registry"]
        v = registry(r["key"], r["value"])
        ok = v is not None and str(v) == str(r.get("equals", v))
        return ok, f"{r['value']} = {v}" if v is not None else f"{r['value']} not set"
    return False, f"unknown sign {sorted(sign)}"


def fit(data=None, search_roots=None):
    """-> list of {name, title, score, need, match, evidence: [..], cards: [..], setup: [..]}, best first."""
    data = data or load()
    ctx = {"roots": search_roots if search_roots is not None else roots(data)}
    out = []
    for name, p in (data.get("patterns") or {}).items():
        score, ev = 0, []
        for s in p.get("signs") or []:
            ok, why = read_sign(s, ctx)
            if ok:
                score += int(s.get("weight", 1))
                ev.append(why)
        need = int(p.get("need", 1))
        out.append({"name": name, "title": p.get("title", name), "score": score, "need": need,
                    "match": score >= need, "evidence": ev, "cards": list(p.get("cards") or []),
                    "setup": list(p.get("setup") or [])})
    out.sort(key=lambda r: (not r["match"], -r["score"], r["name"]))
    return out


def agents(path=None):
    return (load_yaml(Path(path or AGENTS).read_text(encoding="utf-8")) or {}).get("agents") or {}
