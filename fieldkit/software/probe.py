"""P79: is a program installed on this computer? One function reads the probe table (probes.yaml) for every caller.

Callers: `fieldkit software find|list|where|version|audit`, `fieldkit programs find NAME`, the rules install and check,
portable check and the doctor (agent detection), and the link probe `software` (another computer answers the same way).
Every probe is a plain argument list started from Python, never the login shell. Every place (PATH, folders, command
runner, system, home, environment) is a parameter, so a test fakes each system.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from fieldkit import proc as fkproc

TABLE = Path(__file__).with_name("probes.yaml")
VERSION_RE = re.compile(r"\d+(?:\.\d+)+[\w.+-]*")
NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+ ()-]{0,63}$")
_cache: dict = {}


def table() -> dict:
    if "t" not in _cache:
        _cache["t"] = yaml.safe_load(TABLE.read_text(encoding="utf-8"))
    return _cache["t"]


def family(platform_name: str | None = None) -> str:
    """-> windows | macos | linux, from sys.platform."""
    p = platform_name or sys.platform
    return "windows" if p.startswith("win") or p == "cygwin" else "macos" if p == "darwin" else "linux"


def os_version(fam: str) -> tuple:
    """-> the macOS version as a tuple (10, 6); () elsewhere or when unknown."""
    if fam != "macos":
        return ()
    try:
        return tuple(int(x) for x in platform.mac_ver()[0].split(".")[:2])
    except ValueError:
        return ()


def _ver(s) -> tuple:
    return tuple(int(x) for x in str(s).split("."))


def probes_for(fam: str, version: tuple = (), max_cost: int = 9, lister: bool = False) -> list[dict]:
    """The probes of one system family in table order (cheapest first), those newer than `version` left out."""
    out = []
    for p in table()["probes"]:
        if fam not in p["os"] or p.get("cost", 3) > max_cost:
            continue
        if p.get("list_only") and not lister:
            continue
        if p.get("min_os") and version and version < _ver(p["min_os"]):
            continue
        out.append(p)
    return out


class Env:
    """Everything a probe reads, so a test can fake it."""

    def __init__(self, fam=None, home=None, environ=None, which=None, run=None, version=None):
        self.fam = fam or family()
        self.home = Path(home) if home is not None else Path.home()
        self.explicit_home = home is not None
        self.environ = dict(os.environ) if environ is None else environ
        self.which = which or shutil.which
        self.run = run or fkproc.run
        self.version = os_version(self.fam) if version is None else version

    def expand(self, s: str, name: str = "") -> str:
        s = s.replace("{name}", name)
        if s.startswith("~"):
            s = str(self.home) + s[1:]
        # with an explicit home (tests, another user) only that home is read: never this machine's own variables
        if self.explicit_home and "%" in s:
            return ""
        return re.sub(r"%([^%]+)%", lambda m: self.environ.get(m.group(1), "\0"), s)

    def out(self, argv, timeout=20) -> tuple:
        """-> (return code, stdout); (-1, "") when the program cannot start."""
        try:
            r = self.run(argv, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return -1, ""
        return r.returncode, r.stdout or ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _names(name_or_names) -> list[str]:
    return [name_or_names] if isinstance(name_or_names, str) else list(name_or_names)


def _hit(probe, where="", version="", name=""):
    return {"installed": True, "where": where, "version": version, "found_by": probe["id"], "how": probe.get("why", probe["id"]),
            "name": name}


def _run_probe(p: dict, names: list[str], env: Env):
    kind = p["kind"]
    needs = p.get("needs")
    if needs and not env.which(needs):
        return None
    if kind == "path":
        for n in names:
            w = env.which(n)
            if w:
                return _hit(p, w, name=n)
    elif kind == "places":
        exts = p.get("exts") or [""] if env.fam == "windows" else [""]
        for n in names:
            for d in p["dirs"]:
                base = env.expand(d, n)
                if not base:
                    continue
                for e in exts:
                    f = Path(base) / (n + e)
                    if f.is_file():
                        return _hit(p, str(f), name=n)
    elif kind == "app_dirs":
        for n in names:
            for d in p["dirs"]:
                base = env.expand(d)
                try:
                    for entry in sorted(os.listdir(base)):
                        if entry.lower().endswith(".app") and _norm(n) in _norm(entry[:-4]):
                            return _hit(p, str(Path(base) / entry), name=n)
                except OSError:
                    continue
    elif kind == "query":
        for n in names:
            rc, text = env.out([a.replace("{name}", n) for a in p["argv"]])
            if rc == 0:
                m = re.search(r"^Version:\s*(\S+)", text, re.M)
                return _hit(p, "", m.group(1) if m else "", name=n)
    elif kind == "list":
        rc, text = env.out(p["argv"], timeout=60)
        if rc == 0 or text:
            for row in parse_list(p, text):
                for n in names:
                    if _norm(n) == _norm(row["name"]) or (len(_norm(n)) >= 3 and _norm(n) in _norm(row["name"])):
                        return _hit(p, "", row["version"], name=row["name"])
    elif kind == "find":
        for n in names:
            rc, text = env.out([a.replace("{name}", n) for a in p["argv_name"]])
            line = next((x.strip() for x in text.splitlines() if x.strip()), "")
            if line:
                return _hit(p, line, name=n)
    return None


def parse_list(p: dict, text: str) -> list[dict]:
    """The rows {name, version} of a package manager's list output, by the probe's own layout."""
    rows = []
    col = p.get("name_col", 0)
    for line in text.splitlines():
        line = line.strip()
        if not line or set(line) <= set("-= "):
            continue
        if p.get("line_starts") and not line.startswith(p["line_starts"]):
            continue
        parts = re.split(r"\s{2,}", line) if p.get("split") == "gap" else line.split()
        if len(parts) <= col:
            continue
        ver = next((x for x in parts[col + 1:col + 3] if re.match(r"v?\d", x)), "")
        rows.append({"name": parts[col], "version": ver})
    return rows


def exe_version(path: str, env: Env | None = None, timeout=5) -> str:
    """-> the version a found program prints for --version (first version-looking text), or "". Only .exe/.cmd or files."""
    if not path or not Path(path).is_file():
        return ""
    try:
        r = (env.run if env else fkproc.run)([path, "--version"], capture_output=True, text=True, timeout=timeout,
                                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    m = VERSION_RE.search((r.stdout or "") + " " + (r.stderr or ""))
    return m.group(0) if m else ""


def find(name, env: Env | None = None, max_cost: int = 9, want_version: bool = True) -> dict:
    """-> {name, installed, where, version, found_by, how, os}. `name` may be one name or several (first hit wins)."""
    env = env or Env()
    names = _names(name)
    for p in probes_for(env.fam, env.version, max_cost):
        try:
            r = _run_probe(p, names, env)
        except Exception:  # noqa: BLE001 - a probe that fails says nothing; the next one answers
            continue
        if r:
            if want_version and not r["version"] and r["where"]:
                r["version"] = exe_version(r["where"], env)
            r["name"] = r["name"] or names[0]
            r["os"] = env.fam
            return r
    return {"name": names[0], "installed": False, "where": "", "version": "", "found_by": "", "how": "", "os": env.fam,
            "get": table().get("get_hint", {}).get(env.fam, "").replace("NAME", names[0])}


def verify(name, env: Env | None = None, timeout=10) -> dict:
    """-> find() plus {runs, ok, why}: a program counts as verified only if it is found AND `--version` exits 0.
    A program with no file path (a package-manager row) is `ok` by its record but `runs` stays None (not tried)."""
    env = env or Env()
    r = find(name, env, want_version=False)
    r["runs"], r["ok"], r["why"] = None, False, "not installed"
    if not r["installed"]:
        return r
    path = r["where"]
    if not path or not Path(path).is_file():
        r["ok"], r["why"] = True, "listed by " + (r["found_by"] or "a package manager") + ", no file to run"
        return r
    try:
        c = env.run([path, "--version"], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        r["runs"], r["why"] = False, f"found but did not start ({type(e).__name__})"
        return r
    r["runs"] = c.returncode == 0
    r["ok"] = r["runs"]
    r["why"] = "runs" if r["ok"] else f"found but --version exited {c.returncode}"
    m = VERSION_RE.search((c.stdout or "") + " " + (c.stderr or ""))
    r["version"] = r["version"] or (m.group(0) if m else "")
    return r


def agent_installed(agent: str, home=None, which=None, fam=None, run=None) -> bool:
    """True when the agent is here: its config folder, else its program (cheap probes only: no program is started)."""
    spec = table()["agents"][agent]
    h = Path(home) if home is not None else Path.home()
    if any((h / c).is_dir() for c in spec["config"]):
        return True
    env = Env(fam=fam, home=home, which=which, run=run)
    return find(spec["names"], env, max_cost=2, want_version=False)["installed"]


def agent_names(agent: str) -> list[str]:
    return list(table()["agents"][agent]["names"])


def listing(env: Env | None = None) -> list[dict]:
    """-> every program the package managers and app folders list: [{name, version, source}], sorted by name."""
    env = env or Env()
    seen, rows = set(), []
    for p in probes_for(env.fam, env.version, lister=True):
        if p.get("needs") and not env.which(p["needs"]):
            continue
        try:
            if p["kind"] == "list":
                _rc, text = env.out(p["argv"], timeout=90)
                found = parse_list(p, text)
            elif p["kind"] == "app_dirs":
                found = []
                for d in p["dirs"]:
                    try:
                        found += [{"name": e[:-4], "version": ""} for e in sorted(os.listdir(env.expand(d))) if e.lower().endswith(".app")]
                    except OSError:
                        pass
            else:
                continue
        except Exception:  # noqa: BLE001
            continue
        for r in found:
            key = (_norm(r["name"]), p["id"])
            if key not in seen:
                seen.add(key)
                rows.append({"name": r["name"], "version": r["version"], "source": p["id"]})
    return sorted(rows, key=lambda r: (r["name"].lower(), r["source"]))


def answer_line(r: dict) -> str:
    """The one fixed line a small model can read."""
    if not r["installed"]:
        return f"installed: no | name: {r['name']} | get: {r.get('get') or '-'}"
    return f"installed: yes | where: {r['where'] or '-'} | version: {r['version'] or '-'} | found by: {r['found_by']}"
