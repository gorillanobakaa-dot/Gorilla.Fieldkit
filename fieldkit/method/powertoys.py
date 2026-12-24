"""PowerToys profiles (plan G14.65, idea I-67): installing PowerToys is not enough, so a named profile says which
modules are on. A profile is data (powertoys_profiles.yaml); apply shows a preview, saves the old settings first and
reads the file back; undo puts the saved settings back exactly.

    fieldkit powertoys profile list            the profiles, one plain line each
    fieldkit powertoys profile show NAME               what NAME would change on this computer (writes nothing)
    fieldkit powertoys profile apply NAME [--apply]    without --apply: the preview only; with it: backup, write, read back
    fieldkit powertoys profile undo                    put back the settings saved before the last apply

Windows (PowerToys's own settings file). Elsewhere: not-this-platform, exit 0.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

PROFILES = Path(__file__).with_name("powertoys_profiles.yaml")


def norm(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def profiles():
    return (load_yaml(PROFILES.read_text(encoding="utf-8")) or {}).get("profiles") or {}


def settings_dir(env=None):
    env = os.environ if env is None else env
    if env.get("FIELDKIT_POWERTOYS_SETTINGS"):
        return Path(env["FIELDKIT_POWERTOYS_SETTINGS"])
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "Microsoft" / "PowerToys"
    return None


def home(env=None):
    env = os.environ if env is None else env
    return Path(env.get("FIELDKIT_POWERTOYS_HOME") or Path.home() / ".fieldkit" / "powertoys")


def _load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plan(profile, current):
    """-> {"change": [(key, from, to)], "same": [key], "missing": [name]} against the settings' `enabled` map."""
    enabled = current.get("enabled") or {}
    by_norm = {norm(k): k for k in enabled}
    out = {"change": [], "same": [], "missing": []}
    for want, names in ((True, profile.get("enable") or []), (False, profile.get("disable") or [])):
        for n in names:
            key = by_norm.get(norm(n))
            if key is None:
                out["missing"].append(n)
            elif bool(enabled[key]) == want:
                out["same"].append(key)
            else:
                out["change"].append((key, bool(enabled[key]), want))
    return out


def _result(**kw):
    return kw


def show(name, env=None):
    profs = profiles()
    if name not in profs:
        return _result(rc=2, status="unknown-profile", message=f"no profile {name!r}; the profiles are: {', '.join(profs)}")
    d = settings_dir(env)
    f = d / "settings.json" if d else None
    if not f or not f.is_file():
        return _result(rc=3, status="no-settings", message="PowerToys has no settings file here yet; start PowerToys once, "
                                                          "then run this again")
    p = plan(profs[name], _load(f))
    return _result(rc=0, status="preview", profile=name, plain=profs[name].get("plain"), file=str(f), **p)


def apply(name, do_apply=False, env=None, now=None):
    r = show(name, env)
    if r["rc"] != 0 or not do_apply:
        return r
    if not r["change"]:
        return {**r, "status": "nothing-to-change"}
    f = Path(r["file"])
    cur = _load(f)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    bdir = home(env) / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    backup = bdir / f"settings-{stamp}-{name}.json"
    shutil.copy2(f, backup)                                    # the old settings first, before the first change
    for key, _old, new in r["change"]:
        cur["enabled"][key] = new
    tmp = f.with_name(f.name + ".fk-tmp")
    tmp.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    os.replace(tmp, f)
    back = _load(f).get("enabled") or {}                       # verify the artefact, not the call
    bad = [k for k, _o, new in r["change"] if bool(back.get(k)) != new]
    if bad:
        shutil.copy2(backup, f)
        return {**r, "rc": 1, "status": "write-failed", "message": f"did not read back for {bad}; the old settings are back"}
    return {**r, "status": "applied", "backup": str(backup)}


def undo(env=None):
    d = settings_dir(env)
    bdir = home(env) / "backups"
    saved = sorted(bdir.glob("settings-*.json")) if bdir.is_dir() else []
    if not d or not saved:
        return _result(rc=3, status="nothing-to-undo", message="no PowerToys change by fieldkit to undo")
    last = saved[-1]
    shutil.copy2(last, d / "settings.json")
    last.rename(last.with_suffix(".undone"))                   # one undo per saved copy; the copy is kept
    return _result(rc=0, status="undone", message=f"put back the settings saved in {last.name}", restored=str(last))


def _say(r):
    if r["status"] in ("preview", "applied", "nothing-to-change"):
        print(f"{r['profile']}: {r.get('plain')}")
        for k, a, b in r["change"]:
            print(f"  {k}: {'on' if a else 'off'} -> {'on' if b else 'off'}")
        if r["missing"]:
            print(f"  not in this PowerToys: {', '.join(r['missing'])}")
        if r["status"] == "preview":
            print(f"NEXT: fieldkit powertoys profile apply {r['profile']} --apply" if r["change"] else "  already like this profile")
        elif r["status"] == "applied":
            print(f"  applied; old settings saved in {r['backup']}\nNEXT: fieldkit powertoys profile undo puts them back")
    else:
        print(r.get("message") or r["status"])


def main(argv=None, prog="fieldkit powertoys"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="group", required=True)
    pp = sub.add_parser("profile", help="list | show NAME | apply NAME [--apply] | undo")
    pp.add_argument("action", choices=["list", "show", "apply", "undo"])
    pp.add_argument("name", nargs="?", default="", help="show, apply: the profile")
    pp.add_argument("--apply", action="store_true", help="apply: really write (without: the preview only)")
    pp.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    verb, name = a.action, a.name
    if settings_dir() is None and verb != "list":
        print(json.dumps({"status": "not-this-platform"}) if a.json else
              "not-this-platform: PowerToys runs on Windows only")
        return 0
    if verb == "list":
        profs = profiles()
        if a.json:
            print(json.dumps({"profiles": {k: v.get("plain") for k, v in profs.items()}}))
        else:
            for k, v in profs.items():
                print(f"  {k:<14} {v.get('plain')}")
            print("NEXT: fieldkit powertoys profile show NAME")
        return 0
    if verb in ("show", "apply") and not name:
        print(f"fieldkit powertoys profile {verb} NAME   (names: {', '.join(profiles())})")
        return 2
    r = show(name) if verb == "show" else apply(name, a.apply) if verb == "apply" else undo()
    if a.json:
        print(json.dumps(r, default=list))
    else:
        _say(r)
    return r["rc"] if r["rc"] in (0, 1, 2, 3) else 1
