# Version: 1.0.0 · 2027-01-02
"""The watchers, timers, menus and ready programs a new computer gets (manifest.yaml, `scope: machine`).

Owner, 2 January 2027: a new user gets the same programs, hooks, loops and watchers as this computer. Until then the
watchers were set up by hand on one computer, and the list of gaps called each of them "by design".

Each item says how it is switched on and off. A timer names the one place its data lives (`timer: module:NAME`).
What was offered once is written down, so an update adds only what is new and never brings back what a person took out.
"""
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

from .. import proc as fkproc

ROOT = Path(__file__).resolve().parents[2]


def row(item, ok, why):
    return {"id": item["id"], "ok": ok, "why": why, "scope": item["scope"]}


# ------------------------------------------------------------------------------------- does it belong on this computer
def fan_control(home):
    from ..thermal.buildguard import STATUS
    return "" if Path(STATUS).is_file() else "only with Gorilla TPFanControl, which writes the temperatures it keeps"


def windows11(home):
    return "" if sys.platform == "win32" and sys.getwindowsversion().build >= 22000 else "only on Windows 11"


def claude(home):
    return "" if (home / ".claude" / "settings.json").is_file() else "Claude Code is not here"


def ready_made(home):
    from ..desk import readybin
    return "" if readybin.system() else "no ready programs are made for this kind of computer"


def size_made(home):
    from ..desk import readybin
    on = readybin.system()
    return "" if on and readybin.file_of("gorilla-size", on) in readybin.expected(on) else "not made for this system"


NEEDS = {f.__name__: f for f in (fan_control, windows11, claude, ready_made, size_made)}


def not_here(item, home, platform=None):
    """-> why this item does not belong on this computer, or ""."""
    system = platform or ("linux" if sys.platform.startswith("linux") else sys.platform)
    if system not in item["systems"]:
        return f"not for this system ({', '.join(item['systems'])})"
    return NEEDS[item["needs"]](Path(home)) if item.get("needs") else ""


# ------------------------------------------------------------------------------------------------- is it in place
def job_of(item):
    module, name = item["timer"].split(":")
    return dict(getattr(importlib.import_module(module), name))


def timer(item, home):
    from ..zero import schedule
    ok, why = schedule.scheduled(job=job_of(item))
    return row(item, ok, why)


def watchdog(item, home):
    from ..watchdog import install
    return row(item, install.installed(), "starts with the computer" if install.installed() else "not started with the computer")


def programs(item, home):
    from ..desk import readybin
    lost = [Path(f).stem for f in readybin.expected(readybin.system()) if not readybin.program(Path(f).stem)]
    lost += [f"collection {s['name']}" for s in readybin.collections() if not (ROOT / "toolbox" / s["name"]).is_dir()]
    return row(item, not lost, "missing: " + ", ".join(lost) if lost else "every ready program and tool collection is here")


def size_menu(item, home):
    from ..desk import size_install
    ok = size_install.integrated()
    return row(item, ok, "Gorilla Size and Gorilla Trash " + ("are set up" if ok else "are not set up"))


def ownership_menu(item, home):
    from ..desk import ownership
    ok = ownership.in_explorer()
    return row(item, ok, "the right-click entry is " + ("there" if ok else "missing"))


def bin_menu(item, home):
    from ..desk import recyclebin
    ok = recyclebin.in_explorer()
    return row(item, ok, "the right-click entry is " + ("there" if ok else "missing"))


def icons_menu(item, home):
    """The entry counts only when the program it starts exists: one that pointed to a folder long gone looked fine."""
    from ..gaps import system
    try:
        runs = system.entry_runs(system.FIX_ICONS)
    except OSError:
        return row(item, False, "the right-click entry is missing")
    ok = any(Path(p).is_file() for p in runs.split('"') if p.lower().endswith(".cmd"))
    return row(item, ok, "the right-click entry is there" if ok else "the right-click entry starts a program that is gone")


def fast_hook(item, home):
    from ..hookd import switch
    try:
        found = switch.chosen_rust(json.loads((Path(home) / ".claude" / "settings.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        found = None
    return row(item, bool(found), "the hooks run through the fast program" if found else "the hooks start Python for each call")


def voice(item, home):
    from ..voice import hook
    d = hook.data()
    env = None if Path(home) == Path.home() else {}
    bare = [a for a, w in d["wiring"].items() if hook.agent_home(w, env, home).is_dir() and not hook.hooked(a, d, env, home)]
    return row(item, not bare, "no voice for: " + ", ".join(bare) if bare else "every AI helper here can speak when it ends")


def text_input_guard(item, home):
    r = fkproc.run(["schtasks", "/Query", "/TN", "\\W11T\\TextInputHost guard"], capture_output=True, text=True) \
        if sys.platform == "win32" else None
    ok = r is not None and r.returncode == 0
    return row(item, ok, "the guard timer is " + ("there" if ok else "missing"))


def own_process(item, home):
    code, text = command(["-m", "fieldkit", "win11", "run", "explorer-separate", "check"], home)
    return row(item, text.startswith("ON"), text if code == 0 else "could not be read")


CHECKS = (own_process, timer, watchdog, programs, size_menu, ownership_menu, bin_menu, icons_menu, fast_hook, voice, text_input_guard)


# --------------------------------------------------------------------------------------------------- what was offered
def mark_file():
    """In the person's own folder, not in Fieldkit's: an update or a new install of Fieldkit still knows the answer."""
    return Path.home() / ".fieldkit" / "portable.json"


def mark():
    """-> {"offered": what this computer was offered once, "removed": what the person took out by name}, or {} when it
    was never asked."""
    try:
        d = json.loads(mark_file().read_text(encoding="utf-8"))
        return {k: list(d[k]) for k in ("offered", "removed")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def remember(offered, removed=()):
    from ..core import heldfile
    path = mark_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps({"offered": sorted(offered), "removed": sorted(removed)}, indent=1) + "\n", encoding="utf-8")
    heldfile.replace_quiet(part, path)


# ------------------------------------------------------------------------------------------------- on and off
def command(words, home):
    """One Fieldkit command, without a window. -> (exit code, its last line)"""
    env = dict(os.environ, FIELDKIT_AUTO_UPDATE="off")
    if Path(home) != Path.home():
        env.update(HOME=str(home), USERPROFILE=str(home), FIELDKIT_CLAUDE_HOME=str(Path(home) / ".claude"))
    r = fkproc.run([sys.executable, *words], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                   cwd=str(ROOT))
    return r.returncode, ((r.stdout or r.stderr).strip().splitlines() or [""])[-1][:140]


def _timer_on(item):
    from ..capture.switch import python_exe
    from ..core import settings
    from ..zero import schedule
    root = settings.state_root()
    steps = schedule.plan(python=python_exe(), root=root, state=root / "state" / "coordination", job=job_of(item))
    return schedule.apply(steps, say=lambda *_: None), "timer written"


def _end_round(job):
    """The program this timer started ends; the timer stays. (On a Mac it goes with the timer.)"""
    end = {"win32": ["schtasks", "/End", "/TN", job["task"]], "darwin": None}.get(
        sys.platform, ["systemctl", "--user", "stop", f"{job['unit']}.service"])
    if end:
        fkproc.run(end, capture_output=True, text=True)


def _timer_off(item):
    """The timer goes, and the round it started ends with it: the person asked for it to be gone."""
    from ..zero import schedule
    job = job_of(item)
    plan = schedule.remove_plan(job=job)
    written = any(step[0] == "rm" and step[1].exists() for step in plan)     # also when the system does not answer
    if not written and not schedule.scheduled(job=job)[0]:
        return 0, "was not there"
    _end_round(job)
    return schedule.apply(plan, say=lambda *_: None), "timer removed"


def rest(items):
    """Before an installer moves Fieldkit's folder: Windows does not move a folder while a program runs in it. Every timer
    stays and starts its program again at its next time. -> what ended"""
    from ..zero import schedule
    jobs = [job_of(it) for it in items if it.get("timer")]
    there = [j for j in jobs if schedule.scheduled(job=j)[0]]
    for job in there:
        _end_round(job)
    return [j["task"] for j in there] + stop_ours()


def switch_on(item, home):
    return command(item["turn_on"], home) if item.get("turn_on") else _timer_on(item)


def switch_off(item, home):
    if item.get("turn_off"):
        return command(item["turn_off"], home)
    return _timer_off(item) if item.get("timer") else (0, "nothing to take out")


def skipped(names=(), only_new=False):
    """What `apply` leaves alone: what the person took out, and in an update everything that was offered before.
    An item asked for by name is never left alone."""
    was = mark()
    return set(was.get("removed", ())) | set(was.get("offered", ()) if only_new else ()) if not names else set()


def apply(items, home=None, say=lambda *_: None, names=(), only_new=False):
    """Every item (or those named) that belongs here and is not in place. -> [(id, exit code, last line)]"""
    home = Path(home or Path.home())
    leave, was, out = skipped(names, only_new), mark(), []
    chosen = [it for it in items if it["id"] not in leave and (not names or it["id"] in names)]
    for it in chosen:
        if not_here(it, home) or CHECK[it["check"]](it, home)["ok"]:
            continue
        say(f"  {it['what']}")
        out.append((it["id"], *switch_on(it, home)))
    ids = {it["id"] for it in chosen}
    remember(ids | set(was.get("offered", ())), set(was.get("removed", ())) - ids)
    return out


def remove(items, home=None, names=()):
    """Take the items out, the last one first. Those named stay out at the next update; all of them (an uninstall)
    forgets the answer too, so a later install asks again. -> [(id, exit code, last line)]"""
    home = Path(home or Path.home())
    chosen = [it for it in reversed(items) if (not names or it["id"] in names) and not not_here(it, home)]
    out = [(it["id"], *switch_off(it, home)) for it in chosen]
    was = mark()
    if names:
        remember(set(was.get("offered", ())) | set(names), set(was.get("removed", ())) | set(names))
    else:
        mark_file().unlink(missing_ok=True)
    return out


def stop_ours():
    """The two programs of ours that stand without a timer: the heat guard and the hook server. Each is ended by the
    number it wrote itself, and only when that number still is a Fieldkit program. -> what ended"""
    from ..hookd import client
    from ..thermal import keeper
    pids = {"the heat guard": (keeper.state() or {}).get("pid")}
    try:
        pids["the hook server"] = json.loads((Path(client.home()) / "stats.json").read_text(encoding="utf-8")).get("pid")
    except (OSError, ValueError):
        pass
    return [name for name, pid in pids.items() if pid and _end(int(pid))]


def _end(pid):
    import psutil
    try:
        p = psutil.Process(pid)
        if "fieldkit" not in " ".join(p.cmdline()):
            return False
        p.terminate()
        p.wait(10)
        return True
    except (psutil.Error, subprocess.SubprocessError):
        return False


CHECK = {f.__name__: f for f in CHECKS}
