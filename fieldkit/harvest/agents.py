"""Load the agent YAML files (fieldkit/harvest/agents/*.yaml): one file per coding agent, no agent special-cased
in code. Adding an agent = adding one YAML file.

    id: codex
    name: OpenAI Codex
    stores:                      # where its data lives; first match wins
      - {format: codex-rollout, kind: transcript, glob: "{home}/.codex/sessions/**/*.jsonl.zst"}
    deny: ["{home}/.codex/auth*"]      # never opened, never copied (on top of the built-in secret names)

Glob words: {home} {appdata} {localappdata} {temp} {xdg_data} {fk_scratch}; * one folder level, ** any depth.
`only: windows|linux` on a store limits it to one system.
"""
import os
import re
import sys
import tempfile
from pathlib import Path
from fieldkit.core.settings import load_yaml


DIR = Path(__file__).with_name("agents")


def system():
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"


def places(home=None):
    """The folders the glob words stand for. `home` given (tests, another user's tree): nothing from the environment."""
    real = home is None
    home = Path(home or Path.home())
    env = (lambda name: os.environ.get(name)) if real else (lambda name: None)
    kind = system()
    if kind == "windows":
        appdata = env("APPDATA") or home / "AppData/Roaming"
        local = env("LOCALAPPDATA") or home / "AppData/Local"
        temp = env("TEMP") or Path(local) / "Temp"
        scratch = "C:/fk-scratch" if real else home / "fk-scratch"
    else:
        sub = "Library/Application Support" if kind == "macos" else ".config"
        appdata = env("XDG_CONFIG_HOME") or home / sub
        local = env("XDG_DATA_HOME") or home / ".local/share"
        temp = tempfile.gettempdir() if real else home / "tmp"
        scratch = home / ".cache/fieldkit-scratch"
    values = {"home": home, "appdata": appdata, "localappdata": local, "temp": temp,
              "xdg_data": env("XDG_DATA_HOME") or home / ".local/share", "fk_scratch": scratch}
    return {k: posix(v) for k, v in values.items()}


def posix(path):
    return str(path).replace("\\", "/").rstrip("/")


def expand(glob, table):
    return re.sub(r"\{(\w+)\}", lambda m: table[m.group(1)], glob)


def regex(glob):
    """A glob as a regex over a posix path. `**/` any number of folders (also none), `*` within one folder."""
    out, i = [], 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z", re.I if os.name == "nt" else 0)


def fixed_base(glob):
    """The deepest folder of an expanded glob that has no wildcard."""
    head = re.split(r"[*?]", glob, maxsplit=1)[0]
    return head.rsplit("/", 1)[0] if "/" in head else head


def load(directory=None):
    out = []
    for f in sorted(Path(directory or DIR).glob("*.yaml")):
        d = load_yaml(f.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or not d.get("id") or not isinstance(d.get("stores"), list):
            raise ValueError(f"{f.name}: needs id and stores")
        out.append(d)
    return out


def compile_stores(agent_list, home=None):
    """-> ([(agent id, store, regex, base folder)], [deny regex]) for this system."""
    table, kind = places(home), system()
    stores, deny = [], []
    for a in agent_list:
        for s in a["stores"]:
            if s.get("only") and s["only"] != kind:
                continue
            g = expand(s["glob"], table)
            stores.append((a["id"], s, regex(g), fixed_base(g)))
        deny += [regex(expand(g, table)) for g in a.get("deny") or []]
    return stores, deny
