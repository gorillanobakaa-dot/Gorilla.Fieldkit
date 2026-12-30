"""Load JSON, YAML or TOML settings, with variables instead of personal paths.

Pipelines and profiles that are shared (or published) must not contain
C:\\Users\\<name> or /home/<name>. They write ${HOME}, ${DOCUMENTS},
${FIELDKIT}, ${ENV:NAME} or ${LOCAL:key} instead, and this module expands
them on the machine that runs them. ${LOCAL:key} reads fieldkit.local.json
(or .yaml), a per-machine file that is git-ignored and never published.
${LOCAL:key=default} gives the value used when the machine sets no key.
"""
import functools
import json
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # the Fieldkit folder
LOCAL_FILES = ("fieldkit.local.json", "fieldkit.local.yaml")
# a default may hold one variable itself: ${LOCAL:key=${TOOLBOX}/Gorilla.Size}
_VAR = re.compile(r"\$\{([A-Z]+)(?::((?:[^{}$]|\$(?!\{)|\$\{[^{}]*\})+))?\}")


class SettingsError(ValueError):
    pass


def installed_home():
    """The checkout whose state/ an installed (site-packages) fieldkit must use, never package data (G15.22):
    $FIELDKIT_HOME, else "fieldkit_home" in fieldkit.local.json beside the package or in the working folder, else
    ~/Documents/Scripts/Fieldkit. Returns None when none of them holds a state/ folder."""
    cands = []
    if os.environ.get("FIELDKIT_HOME"):
        cands.append(Path(os.environ["FIELDKIT_HOME"]))
    for base in (ROOT, Path.cwd()):
        try:
            data = json.loads((base / "fieldkit.local.json").read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("fieldkit_home"):
                cands.append(Path(os.path.expandvars(str(data["fieldkit_home"]))).expanduser())
        except (OSError, ValueError):
            pass
    cands.append(Path.home() / "Documents" / "Scripts" / "Fieldkit")
    for c in cands:
        if (c / "state").is_dir():
            return c
    return None


class OutsideTestRunner(RuntimeError):
    pass


RUNNER_MARK = "FIELDKIT_TEST_ISOLATED"            # tests/conftest.py sets it before any test file is imported
_loaded = [0, False]                               # modules counted, answer: looked at again only after an import


def _a_test_file_is_loaded(modules=None, tests=None):
    tests = os.path.normcase(os.path.abspath(str(tests or ROOT / "tests"))) + os.sep
    for m in list((sys.modules if modules is None else modules).values()):
        f = getattr(m, "__file__", None)
        if f and "test_" in f and os.path.basename(f).startswith("test_") and os.path.normcase(os.path.abspath(f)).startswith(tests):
            return True
    return False


def ran_outside_runner(env=None):
    """True when a test file of this checkout is loaded in this process and the runner's isolation is not.
    A test file keeps the real state safe only through tests/conftest.py and its always-on fixtures. 2026-12-22: two
    sessions ran test files with a small runner of their own; the tests wrote 254 rows into the real job ledger, a
    lease and the process list, and the keeper woke on a job that never existed. A check before a push runs the tests
    with pytest, never by importing the file."""
    if (os.environ if env is None else env).get(RUNNER_MARK):
        return False
    n = len(sys.modules)
    if n != _loaded[0]:
        _loaded[0], _loaded[1] = n, _a_test_file_is_loaded()
    return _loaded[1]



def lifecycle_dir():
    """The folder of the jobs' own state (ledger, leases, routing log); here so that a hook finds it without the job module."""
    d = Path(os.environ.get("FIELDKIT_LIFECYCLE_DIR") or (state_root() / "state" / "lifecycle"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def state_root(root=None):
    """The folder whose state/ every checkout shares: the main checkout when `root` (default ROOT) is a linked git
    worktree, else `root` itself. 2026-10-28: each worktree wrote its own state/, so a task ledger, a hold, a turbo
    marker or a ROOM line written from a worktree never reached the command post (turbo stayed off with its original
    value recorded only in a worktree). Pure file reads, no git call."""
    if ran_outside_runner():
        raise OutsideTestRunner("a test file is loaded outside the test runner, so nothing keeps the real state folder "
                                "safe: run it with `python -m pytest FILE` (its isolation lives in tests/conftest.py)")
    if (root is None or Path(root) == ROOT) and not (ROOT / ".git").exists():
        home = installed_home()                       # G15.22 installed layout (site-packages): the live state folder
        if home is not None:
            return home
    if root is None:
        from .rulesroot import rules_root          # G15.23: from a wheel ROOT is site-packages, not a git folder
        root = rules_root(ROOT)
    root = Path(root)
    try:
        st = (root / ".git").stat()
        main = None if stat.S_ISDIR(st.st_mode) else _main_checkout(root, (st.st_mtime_ns, st.st_size))
    except OSError:
        return root                                   # no git at all, or a link that cannot be read now
    return main if main is not None and (main / "fieldkit").is_dir() else root


@functools.lru_cache(maxsize=8)
def _main_checkout(root, _changed):
    """-> the main checkout a linked worktree names. Asked for every state file (about 20,000 times in one keeper round),
    so the answer is kept until the .git file changes. No answer raises OSError, so only a good one is kept."""
    line = (root / ".git").read_text(encoding="utf-8").strip()
    if not line.startswith("gitdir:"):
        raise OSError("not a linked worktree")
    gitdir = Path(line[len("gitdir:"):].strip())
    gitdir = gitdir if gitdir.is_absolute() else (root / gitdir)
    common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
    if common.name != ".git":
        raise OSError("a bare repository has no main checkout")
    return common.parent


def load_yaml(text):
    """YAML text as Python data, read by libyaml where it is built in: the same result 9 times faster than
    yaml.safe_load, which is Python all the way down (423 files of this repository: 4.6 s, 0.5 s; G18.19)."""
    import yaml
    return yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))


SLOW_READER_MAY = ("fieldkit/core/settings.py", "fieldkit/repair/ps_compat_check.py")   # one names it, one runs alone


def slow_readers(root):
    """-> the modules under fieldkit/ that read YAML with the slow reader and are not in SLOW_READER_MAY."""
    root, mark = Path(root), ".safe_" + "load("
    found = (f.relative_to(root).as_posix() for f in sorted((root / "fieldkit").rglob("*.py"))
             if mark in f.read_text(encoding="utf-8", errors="replace"))
    return [f for f in found if f not in SLOW_READER_MAY]


def slow_reader_gate(root):
    """The push gate `fast-yaml`: None, or the modules to change. 2026-12-28: the rule stood only in a test, so a push
    went out and every shard went red a minute later on a check that reads files."""
    slow = slow_readers(root)
    return ("read it with fieldkit.core.settings.load_yaml: " + ", ".join(slow[:5])) if slow else None


def read_file(path):
    """Parse .json / .yaml / .yml / .toml into Python data."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    ext = path.suffix.lower()
    if ext == ".json":
        return json.loads(text)
    if ext in (".yaml", ".yml"):
        return load_yaml(text)
    if ext == ".toml":
        import tomllib
        return tomllib.loads(text)
    raise SettingsError(f"{path}: unsupported settings format {ext}")


def local_settings():
    """fieldkit.local.json of this checkout, else of the main checkout when this one is a linked worktree.
    2026-11-11 (P27): a job worktree has no fieldkit.local.json (git-ignored), so every ${LOCAL:...} stayed unexpanded
    there and `emerge plan firefox-debian` stopped on "${LOCAL:firefox.root}: no git tree here"."""
    for root in dict.fromkeys((ROOT, state_root())):
        for name in LOCAL_FILES:
            p = Path(root) / name
            if p.is_file():
                return read_file(p) or {}
    return {}


def _documents():
    home = Path.home()
    for cand in (home / "Documents", home / "documents"):
        if cand.is_dir():
            return cand
    return home


def expand(value, local=None, strict=True):
    """Expand ${...} variables in strings, recursively through lists/dicts."""
    if isinstance(value, (dict, list)) and local is None:
        # 2026-12-16: read the local settings ONCE for the whole walk. Each string used to read them again: 21,720
        # reads (127 s) over the ~1,700 cards, and the pre-push gates timed out on a machine with room to spare.
        local = local_settings()
    if isinstance(value, dict):
        return {k: expand(v, local, strict) for k, v in value.items()}
    if isinstance(value, list):
        return [expand(v, local, strict) for v in value]
    if not isinstance(value, str):
        return value
    local = local_settings() if local is None else local
    depth = [0]

    def sub(m):
        depth[0] += 1
        kind, arg = m.group(1), m.group(2)
        if kind == "HOME":
            return str(Path.home())
        if kind == "DOCUMENTS":
            return str(_documents())
        if kind == "TOOLBOX":
            # the folder that holds the owner's single-tool repositories (Gorilla.Size, Gorilla.FanControl, ...):
            # fieldkit.local.json "toolbox_dir" when set, else Documents/Gorilla.Toolbox (owner, 2026-12-13)
            cur = local.get("toolbox_dir") if isinstance(local, dict) else None
            if cur:
                return expand(str(cur), local, strict) if "${" in str(cur) and depth[0] < 5 else str(cur)
            return str(_documents() / "Gorilla.Toolbox")
        if kind == "FIELDKIT":
            return str(ROOT)
        if kind == "EXE":
            return ".exe" if os.name == "nt" else ""   # the program suffix of this system
        if kind == "ENV":
            if arg in os.environ:
                return os.environ[arg]
        elif kind == "LOCAL":
            key, has_default, default = (arg or "").partition("=")
            cur = local
            for part in key.split("."):
                cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None and has_default:
                cur = default
            if cur is not None:
                # a local setting may use variables itself ("${DOCUMENTS}/Vault"): expand it too
                return expand(str(cur), local, strict) if "${" in str(cur) and depth[0] < 5 else str(cur)
        if strict:
            raise SettingsError(f"cannot expand ${{{kind}{':' + arg if arg else ''}}}")
        return m.group(0)

    return _VAR.sub(sub, value)


def load(path, strict=True):
    return expand(read_file(path), strict=strict)


def self_cmd():
    """The fieldkit command as a person can paste it from ANY folder: the launcher's absolute path, or
    the running Python (python -m fieldkit) when there is no launcher. Owner's rule (2026-10-14, from the
    Windows harness, for readers who open a terminal wherever they are): a command handed to a person
    carries its full path. Every NEXT line that hands a person the command goes through here."""
    import shutil
    import sys
    user_launcher = os.path.join(os.path.expanduser("~"), ".local", "bin", "fieldkit")   # what a person's PATH has
    exe = user_launcher if os.path.isfile(user_launcher) else shutil.which("fieldkit")
    if exe:
        return os.path.abspath(exe)
    return f"{sys.executable} -m fieldkit"
