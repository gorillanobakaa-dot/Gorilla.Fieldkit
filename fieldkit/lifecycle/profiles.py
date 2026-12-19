"""Model profiles with prices (plan P78, owner 2026-12-14): `fk profile`, `fieldkit models profile`.

    fk profile                  every mode and task profile with its price and tier, for Claude, Antigravity and Codex
    fk profile show             the active mode and what each role runs on now
    fk profile use NAME         economy (default) | crunch | budget; at a terminal; the pick is the approval
    fk profile cost [TASK]      the price of a job before it starts (profile, pair, tier)
    fk profile ask MODEL --why  a model above Opus 5.5: ONE command for the owner, inbox hardline, work degrades
    fk profile check            stale or missing prices, read-only helper agents used for long work (exit 3 = findings)
    fk profile helper           the brief header that makes a Haiku helper write its findings to a file as it goes
    --agent claude|antigravity|codex   (cost) the agent to price; default claude
    --json                      machine-readable output

One data file: profiles.yaml (modes, roles, tiers, task pairs). Prices come from tokens/prices.json (the one price table,
with page URL and date); nothing here types a price. The active mode is a small JSON file (~/.fieldkit/model-profile/
active.json) so the pre-tool hook and `task start` read it without the YAML parser; without it the default mode applies.
"""
import json
import os
import sys
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent / "profiles.yaml"
PRICES = Path(__file__).resolve().parents[1] / "tokens" / "prices.json"
ROLES = ("orchestrator", "executor", "helper")


def _yaml(path=None):
    import yaml
    return yaml.safe_load(Path(path or DATA).read_text(encoding="utf-8"))


def load(path=None):
    return _yaml(path)


def active_path():
    env = os.environ.get("FIELDKIT_MODEL_PROFILE")
    return Path(env) if env else Path.home() / ".fieldkit" / "model-profile" / "active.json"


def read_active():
    """-> the stored choice {mode, roles, at, granted} or None. JSON only: the hot path loads no YAML."""
    try:
        d = json.loads(active_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("mode") else None
    except (OSError, ValueError):
        return None


def _write_active(rec):
    p = active_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def default_mode(data=None):
    d = data or load()
    return next((n for n, m in d["modes"].items() if m.get("default")), "economy")


def roles_of(agent="claude", data=None):
    """-> {orchestrator, executor, helper} for the active mode (the default mode when none is chosen)."""
    a = read_active()
    if a and isinstance(a.get("roles"), dict) and agent in a["roles"]:
        return dict(a["roles"][agent])
    d = data or load()
    return dict(d["modes"][(a or {}).get("mode") or default_mode(d)][agent])


def start_name(agent, model, data=None):
    """-> the spelling `agent` accepts for a table model (profiles.yaml agents.NAME.start_names), else `model` itself."""
    return ((data or load())["agents"].get(agent) or {}).get("start_names", {}).get(model, model)

def worker_default(agent="claude"):
    """-> the model a job starts on when nobody names one: the active mode's executor. Reads JSON when a mode was chosen
    (no YAML on that path); None when none was chosen, so the caller's own default (roles.yaml: Sonnet = economy) holds."""
    a = read_active()
    try:
        return a["roles"][agent]["executor"] if a else None
    except (KeyError, TypeError):
        return None


# ---- prices ----------------------------------------------------------------------------------------------------
def _prices():
    return json.loads(PRICES.read_text(encoding="utf-8"))["providers"]


def price_row(key, today=None, prices=None):
    """-> (row, provider) of prices.json valid today for this model key, or (None, None)."""
    today = today or time.strftime("%Y-%m-%d")
    for pname, p in (prices or _prices()).items():
        rows = p["models"].get(key)
        if not rows:
            continue
        ok = [r for r in rows if (not r.get("from") or r["from"] <= today) and (not r.get("to") or today <= r["to"])]
        return (ok or rows)[-1], p
    return None, None


def model_price(model, data=None, fast=False, today=None):
    """-> {"in", "out", "cache", "fast"} dollars per 1M for a profile model, or None when no price is known."""
    d = data or load()
    info = d["models"].get(model) or {}
    if info.get("local"):                       # a local GGUF runs on this computer: no price row, 0 dollars
        return {"in": 0.0, "out": 0.0, "cache": None, "fast": None}
    key = info.get("price") or model
    row, _ = price_row(key, today)
    if not row:
        return None
    src = row["fast"] if fast and row.get("fast") else row
    return {"in": src["input"], "out": src["output"], "cache": row.get("cache_read"), "fast": row.get("fast")}


def tier_of(cost, data=None):
    """cheap / medium / expensive / ruin from a cost (input + output dollars per 1M), by the thresholds in profiles.yaml."""
    d = data or load()
    for name, t in d["tiers"].items():
        if cost <= float(t["max"]):
            return name
    return "ruin"


def pair_cost(models, data=None, fast=False, today=None):
    """-> (in, out, in+out, tier) of a pair or list of models; None when one has no price."""
    d = data or load()
    tin = tout = 0.0
    for m in models:
        p = model_price(m, d, fast, today)
        if not p:
            return None
        tin += p["in"]
        tout += p["out"]
    return tin, tout, tin + tout, tier_of(tin + tout, d)


def _fmt(x):
    return f"{x:g}"


def _pair_line(models, d, fast=False):
    c = pair_cost(models, d, fast)
    names = " + ".join(d["models"].get(m, {}).get("name", m) for m in models)
    if not c:
        return f"{names}: no price known"
    return f"{names}: ${_fmt(c[0])}/${_fmt(c[1])} = ${_fmt(c[2])} [{c[3]}]"


# ---- the menu --------------------------------------------------------------------------------------------------
def menu(data=None):
    d = data or load()
    act = (read_active() or {}).get("mode") or default_mode(d)
    out = ["MODES (fk profile use NAME); price = orchestrator + executor, input/output dollars per 1M tokens"]
    for n, m in d["modes"].items():
        out.append(f"{'*' if n == act else ' '} {n}{' (default)' if m.get('default') else ''}: {m['about']}")
        for ag in d["agents"]:
            r = m[ag]
            out.append(f"      {ag:<11} {_pair_line([r['orchestrator'], r['executor']], d)}")
    try:
        from . import jobmodel
        out.append(jobmodel.levels_text(d))
    except Exception:  # noqa: BLE001 - the menu still shows the modes
        pass
    out.append("")
    out.append("TASK PROFILES (fk profile cost TASK), per agent")
    for n, t in d["tasks"].items():
        out.append(f"  {n}: {t['about']}")
        for ag, pr in t["pairs"].items():
            out.append(f"      {ag:<11} {_pair_line(pr, d)}")
    out.append("")
    out.append("TIERS: " + "; ".join(f"[{n}] up to ${t['max']}" if t["max"] != float("inf") else f"[{n}] above" for n, t in d["tiers"].items()))
    out.append("ABOVE THE CEILING (Fable, Astra, Carbon, fast mode) = extraordinary: fk profile ask MODEL --why WORDS")
    return "\n".join(out)


def show(data=None):
    d = data or load()
    a = read_active()
    mode = (a or {}).get("mode") or default_mode(d)
    out = [f"ACTIVE MODE: {mode}" + ("" if a else " (the standing default; no choice made on this machine)")]
    for ag in d["agents"]:
        r = roles_of(ag, d)
        out.append(f"  {ag:<11} orchestrator {r['orchestrator']}, executor {r['executor']}, helper {r['helper']}")
    out.append(f"  one job on Claude: {_pair_line([roles_of('claude', d)['orchestrator'], roles_of('claude', d)['executor']], d)}")
    return "\n".join(out)


# ---- use -------------------------------------------------------------------------------------------------------
def _stdin_is_terminal():
    """A real terminal on stdin. On Windows the NUL device also says isatty, so ask the console API."""
    if sys.stdin is None or not sys.stdin.isatty():
        return False
    if sys.platform != "win32":
        return True
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetStdHandle.restype = wintypes.HANDLE
    k.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    return bool(k.GetConsoleMode(k.GetStdHandle(-10), ctypes.byref(wintypes.DWORD())))


def use(name, say=print, isatty=None, confirm=None, now=None):
    """Make a mode the active one. A mode that opens models (crunch) needs the owner at a terminal: that pick is the
    approval, recorded through `models allow` (until revoked); asked nothing more. Leaving it revokes what it opened."""
    from . import modelexception
    d = load()
    if name not in d["modes"]:
        say(f"REFUSED: no mode {name!r}; one of: {', '.join(d['modes'])}")
        return 2
    m = d["modes"][name]
    prev = read_active() or {}
    if m.get("approves"):
        tty = isatty if isatty is not None else _stdin_is_terminal()
        if not tty and not confirm:
            say(f"REFUSED: mode {name} opens {', '.join(m['approves'])}: the owner picks it at a terminal "
                "(a model never grants itself a model)")
            say(f"NEXT: fk profile use {name}   (owner, at a terminal)")
            return 3
    granted = []
    for model in m.get("approves", []):
        rc = modelexception.allow(model, f"profile {name} chosen by the owner at a terminal", confirm=True, isatty=True,
                                  say=say, until_revoked=True)
        if rc:
            return rc
        granted.append(model)
    for model in prev.get("granted", []):              # leaving a mode closes what it opened
        if model not in granted:
            modelexception.revoke(model, say=say)
    rec = {"mode": name, "roles": {ag: m[ag] for ag in d["agents"]}, "granted": granted,
           "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "agent_keys": {ag: d["agents"][ag].get("keys", {}) for ag in d["agents"]}}
    _write_active(rec)
    say(f"ACTIVE MODE: {name}: {m['about']}")
    for ag in d["agents"]:
        say(f"  {ag:<11} {_pair_line([m[ag]['orchestrator'], m[ag]['executor']], d)}")
    say("The next jobs start on the executor above. Nothing more is asked while it is active.")
    return 0


# ---- cost before a job -----------------------------------------------------------------------------------------
def estimate(task=None, agent="claude", data=None):
    """-> a plain line: the profile, the pair and its tier, shown before a job starts."""
    d = data or load()
    a = read_active()
    mode = (a or {}).get("mode") or default_mode(d)
    if task:
        if task not in d["tasks"]:
            return f"unknown task profile {task!r}; one of: {', '.join(d['tasks'])}"
        pair = d["tasks"][task]["pairs"][agent]
        return f"{task} on {agent}: {_pair_line(pair, d)}  (active mode {mode})"
    r = roles_of(agent, d)
    return f"mode {mode} on {agent}: {_pair_line([r['orchestrator'], r['executor']], d)}"


# ---- above the ceiling -----------------------------------------------------------------------------------------
def above_ceiling(model, data=None):
    d = data or load()
    return bool((d["models"].get(model) or {}).get("above_ceiling"))


def ceiling(agent="claude", data=None):
    return (data or load())["agents"][agent]["ceiling"]


def degrade(model, agent="claude", allowed=lambda m: False, data=None):
    """-> the model a job really gets: the asked one when it is within the ceiling or the owner allowed it, else the
    ceiling. The work degrades and goes on; it never stops."""
    d = data or load()
    if above_ceiling(model, d) and not allowed(model):
        return ceiling(agent, d)
    return model


def ask(model, why, say=print, add_inbox=True):
    """A job needs a model above the ceiling. Print the ONE command, queue it as a hardline inbox item (Zero is told in
    the same turn by the caller), and say what runs meanwhile. -> exit code 0."""
    d = load()
    from . import modelnames
    cid = modelnames.canonical(model) if modelnames.resolve(model) else model
    ag = (d["models"].get(cid) or {}).get("agent", "claude")
    cmd = d["extraordinary"]["command"].replace("{model}", cid)
    cmd = cmd.replace("WHY", str(why or "WHY")).replace("--hours N", "--hours 24")
    cost = pair_cost([cid], d)
    say(f"EXTRAORDINARY: {cid} is above {ceiling(ag, d)} ({cost[3] if cost else 'no price'}"
        + (f", ${_fmt(cost[2])} per 1M in+out" if cost else "") + ").")
    say("Until the owner runs this command at a terminal, the work runs on " + ceiling(ag, d) + " and goes on:")
    say(f"  {cmd}")
    if add_inbox:
        from fieldkit import proc as fkproc
        try:
            fkproc.run([sys.executable, "-m", "fieldkit", "inbox", "add", f"Allow {cid} for jobs", str(why or "a job needs it"),
                            cmd, "--kind", "hardline"], capture_output=True, text=True, timeout=60)
        except Exception:
            pass
    return 0


# ---- checks ----------------------------------------------------------------------------------------------------
def _age_days(day, today):
    t = time.mktime(time.strptime(day, "%Y-%m-%d"))
    return int((time.mktime(time.strptime(today, "%Y-%m-%d")) - t) // 86400)


def check_prices(data=None, today=None):
    """-> findings: a model with no price, or a price older than freshness.stale_days. Never edits a price."""
    d = data or load()
    today = today or time.strftime("%Y-%m-%d")
    out = []
    seen = set()
    for m, info in d["models"].items():
        if info.get("local"):
            continue
        row, prov = price_row(info.get("price") or m, today)
        if not row:
            out.append(f"{m}: no price in tokens/prices.json")
            continue
        day = prov.get("rechecked") or prov.get("fetched")
        if prov["source"] in seen:
            continue
        if not day or _age_days(day, today) > int(d["freshness"]["stale_days"]):
            seen.add(prov["source"])
            out.append(f"price page {prov['source']} was last checked {day}: compare it with the page and set 'rechecked' "
                       f"(never edited silently)")
    return out


def read_only_helpers(dirs=None):
    """-> agent definition files whose tools list has no way to write (Explore-like): a long run loses their findings."""
    out = []
    for base in dirs or [Path.cwd() / ".claude" / "agents", Path.home() / ".claude" / "agents"]:
        if not base.is_dir():
            continue
        for f in sorted(base.glob("*.md")):
            try:
                head = f.read_text(encoding="utf-8", errors="replace").split("---")[1]
            except IndexError:
                continue
            for line in head.splitlines():
                if line.lower().startswith("tools:"):
                    tools = {t.strip().lower() for t in line.split(":", 1)[1].split(",")}
                    if tools and not tools & {"write", "edit", "bash", "*"}:
                        out.append(str(f))
    return out


def check(data=None, today=None, dirs=None):
    d = data or load()
    out = [("price", x) for x in check_prices(d, today)]
    out += [("read-only helper", f"{p}: no Write, Edit or Bash; its findings are lost when it ends. Long work needs a helper that "
             "writes its own result file (fk profile helper)") for p in read_only_helpers(dirs)]
    return out


HELPER_HEADER = """HELPER RULES (read and write)
- You write your findings to a file as you go: create RESULT_FILE first, then append after every finding.
- Your last line of reply is the path of RESULT_FILE and the number of findings. Your reply may be lost; the file is not.
- Do not ask questions; decide, note the choice in the file, go on."""


# ---- CLI -------------------------------------------------------------------------------------------------------
def main(argv=None):
    argv = list(argv or [])
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    verb = argv[0] if argv and not argv[0].startswith("-") else "menu"
    rest = argv[1:] if argv and not argv[0].startswith("-") else argv
    js = "--json" in rest
    rest = [a for a in rest if a != "--json"]
    if verb in ("menu", "list"):
        if js:
            print(json.dumps(load(), indent=1, default=str))
        else:
            print(menu())
            print("NEXT: fk profile use economy|crunch|budget")
        return 0
    if verb == "show":
        print(json.dumps(read_active() or {"mode": default_mode()}, indent=1) if js else show())
        return 0
    if verb == "use":
        if not rest:
            print("fk profile use economy|crunch|budget")
            return 2
        return use(rest[0])
    if verb == "cost":
        ag = rest[rest.index("--agent") + 1] if "--agent" in rest else "claude"
        task = next((a for a in rest if not a.startswith("-") and a != ag), None)
        print(estimate(task, ag))
        return 0
    if verb == "ask":
        if not rest:
            print("fk profile ask MODEL --why WORDS")
            return 2
        why = rest[rest.index("--why") + 1] if "--why" in rest and rest.index("--why") + 1 < len(rest) else "a job needs it"
        return ask(rest[0], why)
    if verb == "check":
        f = check()
        for kind, text in f:
            print(f"{kind.upper()}: {text}")
        print("NEXT: " + ("re-read the price page, then set rechecked in tokens/prices.json" if f else "nothing to do"))
        return 3 if f else 0
    if verb == "helper":
        print(HELPER_HEADER)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
