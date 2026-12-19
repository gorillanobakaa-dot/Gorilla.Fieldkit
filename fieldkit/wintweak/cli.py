"""fieldkit wintweak: every Windows tweak as one tool - preview, apply, undo, verify; the values are data.

    fieldkit wintweak list                        the tweaks and how many old card ids each one answers
    fieldkit wintweak show TWEAK|OLD-ID           the values, services and apps it sets (works on every system)
    fieldkit wintweak TWEAK --preview             what would change, changing nothing
    fieldkit wintweak TWEAK --apply|--undo|--verify [--months 6 --profile light ...]
    fieldkit wintweak OLD-ID [--preview|...]      an old card id (tb-windows-tweaks-..., tweaks-...): what it did

A `registry` tweak is done here from tweaks.yaml, with a backup written before the first change. A `script` tweak does
more than set values, so its module's own scripts run (gorillanobakaa-dot/windows.11.tweaks.optimisation: -WhatIf
preview, undo, check; Windows still asks before anything elevated). Changing things is Windows only: elsewhere list,
show and preview read the data, and the rest answers not-this-platform.
Exit 0 done, 3 findings / nothing changed / not-this-platform, 2 bad input, 1 failure.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from fieldkit import proc as fkproc

from ..core import settings
from ..win11 import run as win11
from . import data, engine

OPS = ("preview", "apply", "undo", "verify")


def repo_dir(repo=None):
    if repo or os.environ.get("FIELDKIT_WIN11"):
        return win11.repo_dir(repo)
    for name in ("windows-11-tweaks", "windows-tweaks"):
        folder = settings.ROOT / "toolbox" / name
        if folder.is_dir():
            return folder
    return win11.repo_dir()


def _found(path):
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not here: fieldkit gather --only windows-11-tweaks, or --repo PATH")
    return path


def script_argv(path, args, platform=None):
    """How a file of the framework is started. -Command for PowerShell, so that -Confirm:$false means false."""
    if (platform or sys.platform) != "win32":
        raise ValueError(f"not-this-platform: {path.name} runs on Windows")
    if path.suffix == ".py":
        return [sys.executable, str(path), *args]
    if path.suffix in (".cmd", ".bat"):
        return ["cmd", "/c", str(path), *args]
    line = " ".join(["&", win11._quote(path), *args]) + "; exit $LASTEXITCODE"
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", line]


def run_script(argv, elevate, op, runner, admin):
    """-> exit code for Fieldkit. The framework's 3, 4 and 6 all mean nothing was changed."""
    code, text = win11.execute(argv, elevate and not (win11.is_admin() if admin is None else admin), runner)
    print(text)
    if code == 0:
        return 0
    if op in ("apply", "undo") and code in win11.UNCHANGED:
        print(f"FIELDKIT: the script exited {code} - {win11.UNCHANGED[code]}. Nothing was changed.")
        return 3
    return 1


def show(tweak, params, registry, op):
    print(f"{tweak['id']}  [{tweak['engine']}]  {data.module(tweak)['title']}")
    rows = engine.plan(tweak, params, registry) if tweak.get("values") else []
    for r in rows:
        now = "" if not registry else ("  already so" if not r["change"] else
                                       f"  now: {r['current'][1] if r['current'] else '(not set)'}")
        print(f"  {r['key']}\\{r['name']} = {r['data']} ({r['type']}){now}")
    services = tweak.get("services") or {}
    for group, names in services.items():
        if params.get("profile") in (None, group) or group == "disable":
            print(f"  services disabled ({group}): {', '.join(names)}")
    for label, key in (("scheduled tasks disabled", "tasks"), ("apps removed (by tier, all listed)", "apps"),
                       ("also", "also")):
        if tweak.get(key):
            print(f"  {label}: {', '.join(tweak[key])}")
    if op == "preview" and not registry:
        print("not-this-platform: this is the data only; the current state is read on Windows")
    return 0


def native(tweak, op, params, repo, registry, runner, admin):
    """A registry tweak. -> exit code, or None when the module's own script has to do it."""
    is_admin = win11.is_admin() if admin is None else admin
    if op == "preview":
        return show(tweak, params, registry, op)
    if op == "verify":
        missing = engine.verify(tweak, params, registry)
        for r in missing:
            print(f"NOT SET  {r['key']}\\{r['name']} = {r['data']}")
        print(f"{tweak['id']}: {'not in place' if missing else 'in place'}")
        return 3 if missing else 0
    if op == "undo":
        if not engine.backups(tweak["id"]):
            if data.module(tweak).get("no_script"):
                print(f"{tweak['id']}: nothing to undo (no backup: it was never applied)")
                return 0
            return None                                 # applied by the old script: its own backups undo it
        r = engine.undo(tweak, registry, original=bool(params.get("original")))
        print(f"restored {len(r['restored'])} value(s) from {r['backups']} backup(s)")
        for e in r["refused"]:
            print(f"REFUSED  a backup names {e['key']}\\{e['name']}, which this tweak never sets")
        return 3 if r["refused"] else 0
    must = [v for v in tweak["values"] if v["key"].startswith("HKLM") and not v.get("admin_only")]
    if must and not is_admin and data.module(tweak).get("no_script"):
        print(f"FAILED: {tweak['id']} writes machine policy and needs administrator: run it from an elevated terminal")
        return 1
    if must and not is_admin:
        return None                                   # the module's script elevates and waits
    r = engine.apply(tweak, params, registry, admin=is_admin)
    for x in r["changed"]:
        print(f"set      {x['key']}\\{x['name']} = {x['data']}")
    for x in r["skipped"]:
        print(f"skipped  {x['key']}\\{x['name']} (needs administrator)")
    print(f"backup: {r['backup']}" if r["changed"] else "nothing to change")
    left = [x for x in engine.verify(tweak, params, registry) if is_admin or not x["admin_only"]]
    return 1 if left else 0


def module_op(tweak, op, params, repo, runner, admin):
    """The module's own script for one operation."""
    m = data.module(tweak)
    action = "check" if op == "verify" else op
    argv, elevate = win11.command(m, action, params, repo)
    _found(Path(argv[5]))
    args = argv[6:] + (["-Original"] if op == "undo" and params.get("original") else [])
    if params.get("remove_system_install"):
        args.append("-RemoveSystemInstall")
        elevate = op == "apply"
    return run_script(script_argv(Path(argv[5]), args, "win32"), elevate, op, runner, admin)


def perform(tweak, op, params, repo=None, registry=None, runner=fkproc.run, admin=None, platform=None, calls=None,
            folder=None):
    """One operation on one tweak. calls: the exact scripts and arguments an old launcher ran."""
    platform = platform or sys.platform
    if platform != "win32":
        if op == "preview":
            return show(tweak, params, None, op)
        print(f"not-this-platform: {op} changes or reads Windows; here: fieldkit wintweak show {tweak['id']}")
        return 3
    if tweak["engine"] == "registry" and not any(params.get(p) for p in tweak.get("script_when") or []):
        registry = registry or engine.WindowsRegistry()
        code = native(tweak, op, params, repo, registry, runner, admin)
        if code is not None:
            return code
    elif calls:
        worst = 0
        for script, *args in calls:
            path = _found(repo_dir(repo) / folder / script)
            elevate = bool(data.module(tweak).get("admin")) and op in ("apply", "undo")
            elevate = elevate or (op == "apply" and "-RemoveSystemInstall" in args)
            worst = max(worst, run_script(script_argv(path, args, platform), elevate, op, runner, admin))
        return worst
    return module_op(tweak, op, params, repo_dir(repo), runner, admin)


def run_old(old_id, op, params, repo=None, **kw):
    """An old card id: its own operation, or the one asked for."""
    old = data.ids()[old_id]
    params = {**(old.get("params") or {}), **params}
    tweak = data.tweaks().get(old.get("tweak"))
    if old["op"] != "run":
        same = op in (None, old["op"])
        return perform(tweak, op or old["op"], params, repo, calls=old.get("calls") if same else None,
                       folder=Path(old["file"]).parent if old.get("file") else None, **kw)
    if op:
        print(f"REFUSED: {old_id} is a {old['file']} with no {op} of its own; run it without --{op}")
        return 2
    platform = kw.get("platform") or sys.platform
    if platform != "win32":
        print(f"not-this-platform: {old['file']} runs on Windows")
        return 3
    root = repo_dir(repo)
    calls = old.get("calls") or [[Path(old["file"]).name]]
    worst = 0
    for script, *args in calls:
        path = _found(root / Path(old["file"]).parent / script)
        elevate = bool(tweak and data.module(tweak).get("admin")) and script == "Test-RoundTrip.ps1"
        worst = max(worst, run_script(script_argv(path, args, platform), elevate, "run", kw.get("runner", fkproc.run),
                                      kw.get("admin")))
    return worst


def _param_specs():
    specs = {}
    for t in data.tweaks().values():
        for p in data.module(t).get("params") or []:
            specs.setdefault(p["name"], p)
    specs["remove_system_install"] = {"switch": True, "help": "copilot: also the machine-wide install"}
    specs["original"] = {"switch": True, "help": "undo back to the state before the first apply"}
    return specs


def main(argv=None, prog="fieldkit wintweak"):
    raw = sys.argv[1:] if argv is None else list(argv)
    if raw[:1] == ["win11"]:
        from ..win11 import cli as win11_cli
        return win11_cli.main(raw[1:])
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="list, show, a tweak id or an old card id")
    ap.add_argument("id", nargs="?", help="show: the tweak or old card id")
    ops = ap.add_mutually_exclusive_group()
    for op in OPS:
        ops.add_argument(f"--{op}", dest="op", action="store_const", const=op)
    specs = _param_specs()
    for name, spec in sorted(specs.items()):
        extra = {"action": "store_true"} if spec.get("switch") else {}
        if spec.get("choices"):
            extra["choices"] = [str(c) for c in spec["choices"]]
        ap.add_argument("--" + name.replace("_", "-"), dest=name, help=spec["help"], **extra)
    ap.add_argument("--repo", help="the tweaks framework's folder (default: Fieldkit's toolbox copy)")
    ap.add_argument("--json", action="store_true", help="list: machine-readable")
    a = ap.parse_args(argv)
    params = {n: getattr(a, n) for n in specs if getattr(a, n) not in (None, False)}
    tweaks, old = data.tweaks(), data.ids()
    try:
        if a.what == "list":
            rows = [{"id": t["id"], "engine": t["engine"], "title": data.module(t)["title"],
                     "old_ids": sum(1 for o in old.values() if o.get("tweak") == t["id"])} for t in tweaks.values()]
            other = sum(1 for o in old.values() if not o.get("tweak"))
            if a.json:
                print(json.dumps({"ok": True, "tweaks": rows, "old_ids": len(old), "no_tweak": other}))
            else:
                for r in rows:
                    print(f"{r['id']:20} {r['engine']:8} {r['old_ids']:3} old ids  {r['title']}")
                print(f"{len(old)} old ids; {other} of them are diagnostics and checks that belong to no tweak")
                print("NEXT: fieldkit wintweak TWEAK --preview")
            return 0
        target = a.id if a.what == "show" else a.what
        if target in tweaks:
            if a.what == "show" or not a.op:
                return show(tweaks[target], params, None, "show")
            return perform(tweaks[target], a.op, params, a.repo)
        if target in old:
            if a.what != "show":
                return run_old(target, a.op, params, a.repo)
            print(json.dumps(old[target], indent=1))
            return show(tweaks[old[target]["tweak"]], old[target].get("params") or {}, None, "show") \
                if old[target].get("tweak") else 0
        print(f"REFUSED: {target!r} is no tweak and no old card id: fieldkit wintweak list")
        return 2
    except (ValueError, FileNotFoundError) as e:
        print(f"REFUSED: {e}")
        return 2
    except PermissionError as e:
        print(f"FAILED: {e} (needs administrator; --undo puts back what was already set)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
