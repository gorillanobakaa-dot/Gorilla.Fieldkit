"""fieldkit software: find out what programs are installed on this computer (or another one). P79 wave 1.

    fieldkit software find NAME [--on PEER] [--json]    installed? where, which version, which probe found it
    fieldkit software where NAME [--on PEER]            the path only
    fieldkit software version NAME [--on PEER]          the version only
    fieldkit software list [--on PEER] [--json]         everything the package managers and app folders list
    fieldkit software audit [--json]                    the list saved with a date; what changed since the last audit
    fieldkit software install|upgrade|uninstall NAME [--apply]   dry run by default; --apply runs it, then verifies
    fieldkit software start NAME [--apply]              open the program (dry run shows the path)
    fieldkit software verify NAME[--gone]              really there (or really gone, --gone) after a change?
    fieldkit software leftovers NAME                    folders a removed program left behind (read only)
    fieldkit software debloat light|moderate|super [--apply]   Windows preinstalled apps by tier (preview by default)

Short names: `fk has NAME` (is it here?), `fk sw`. The answer of `find` is ONE fixed line a small model can read:
`installed: yes|no | where: ... | version: ... | found by: ...`. The probes are data (probes.yaml): per system family
(Windows, Linux, macOS back to 10.6), cheapest first, the first hit stops. Nothing here installs, removes or changes a
program (wave 2 and 3 merge lifecycle, app and the debloat tools into this one command).
Not the same as `fieldkit installed`: that one tells whether Fieldkit's OWN copy is up to date.
Exit: 0 answered, 1 error, 2 bad usage, 3 not installed (find|where|version).
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

from . import probe


def audit_dir() -> Path:
    from ..core.settings import state_root
    return Path(state_root()) / "software"


def diff(old: list[dict], new: list[dict]) -> dict:
    """-> {added, removed, changed} between two lists, by (name, source)."""
    key = lambda r: (r["name"].lower(), r["source"])  # noqa: E731
    o, n = {key(r): r for r in old}, {key(r): r for r in new}
    return {"added": [n[k] for k in sorted(n.keys() - o.keys())], "removed": [o[k] for k in sorted(o.keys() - n.keys())],
            "changed": [{"name": n[k]["name"], "source": k[1], "from": o[k]["version"], "to": n[k]["version"]}
                        for k in sorted(n.keys() & o.keys()) if o[k]["version"] != n[k]["version"]]}


def audit(env=None, folder: Path | None = None, now=None) -> dict:
    """Save today's list (one dated file) and return the difference since the previous audit."""
    folder = folder or audit_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.datetime.now()).strftime("%Y-%m-%d-%H%M%S")
    unread = []
    rows = probe.listing(env, unread)
    previous = sorted(folder.glob("audit-*.json"))
    last = json.loads(previous[-1].read_text(encoding="utf-8")) if previous else None
    if last:            # a source that could not be read lost nothing: its rows stay as they were
        rows += [r for r in last["programs"] if r["source"] in unread]
    f = folder / f"audit-{stamp}.json"
    f.write_text(json.dumps({"at": stamp, "os": (env.fam if env else probe.family()), "programs": rows, "unread": unread}, indent=1), encoding="utf-8")
    d = diff(last["programs"], rows) if last else None
    return {"file": str(f), "count": len(rows), "unread": unread, "since": last["at"] if last else None, "diff": d}


def remote(peer: str, name: str, arg: str | None):
    """Ask another computer through the fixed link probe `software` (read-only, no command is sent)."""
    from ..peers import link
    r = link.call({"verb": "probe", "name": name, "arg": arg}, device=peer)
    if not r.get("ok"):
        return None, r.get("error", "no answer")
    return r, ""


DEBLOAT_TIERS = ("light", "moderate", "super")


def debloat_argv(tier: str, apply: bool) -> list:
    """The win11 app-debloat module call: preview (-WhatIf) by default, apply only with --apply."""
    return [sys.executable, "-m", "fieldkit", "win11", "run", "app-debloat", "apply" if apply else "preview",
            "--tier", tier]


def debloat(tier, apply=False, on=None, platform=None, run=None) -> int:
    """G15.10: the debloat presets inside the one software tool (the old name win11-app-debloat stays)."""
    if on:
        print("FAIL: debloat runs on the computer itself. NEXT: run it there")
        return 2
    if tier not in DEBLOAT_TIERS:
        print("FAIL: give a tier: light, moderate or super. NEXT: fieldkit software debloat light")
        return 2
    if (platform or sys.platform) != "win32":
        print("not-this-platform: debloat presets remove Windows 11 preinstalled apps; nothing to do here. "
              "NEXT: fieldkit software list")
        return 0
    argv = debloat_argv(tier, apply)
    print(("RUN: " if apply else "PREVIEW (add --apply): ") + " ".join(argv[1:]))
    if run is None:
        from .. import proc
        run = proc.call
    code = run(argv)
    print(("PASS" if code == 0 else f"FAIL (exit {code})") + f": debloat {tier} " + ("applied" if apply else "previewed"))
    return 0 if code == 0 else (3 if code == 3 else 1)


def _listed(unread):
    """-> (the word before the count, the exit code)."""
    if unread:
        return f"NOT FULLY LISTED, no answer from {', '.join(unread)}", 3
    return "PASS", 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["programs"]:
        from ..desk import programs
        return programs.main(argv[1:])
    ap = argparse.ArgumentParser(prog="fieldkit software", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("action", choices=["find", "where", "version", "list", "audit", "install", "upgrade", "uninstall",
                                       "verify", "leftovers", "start", "programs", "debloat"])
    ap.add_argument("name", nargs="?", help="the program (every action except list and audit)")
    ap.add_argument("--gone", action="store_true", help="verify: the program must be absent (after uninstall)")
    ap.add_argument("--on", metavar="PEER", help="another computer of the household (fieldkit peers link devices)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--apply", action="store_true", help="really run install/upgrade/uninstall (default: show the command only)")
    a = ap.parse_args(argv)
    if a.action in ("install", "upgrade", "uninstall"):
        if a.on:
            print("FAIL: change a program on the computer itself. NEXT: run it there")
            return 2
        from . import actions
        p = actions.plan(a.action, a.name or "")
        if not p["ok"]:
            print(f"FAIL: {p['error']}. NEXT: fieldkit software find {a.name or 'git'}")
            return 2
        if a.json:
            print(json.dumps(p, indent=1))
        print(("RUN: " if a.apply else "DRY RUN (add --apply): ") + " ".join(p["argv"]))
        if p["undo"]:
            print(f"undo: fieldkit software {p['undo']} {p['name']} --apply")
        if not a.apply:
            return 0
        code = actions.run(p)
        print(("PASS" if code == 0 else f"FAIL (exit {code})") + f": {a.action} {p['name']} with {p['manager']}")
        if code != 0:
            return 1
        v = actions.verify(a.action, p["name"])
        print(("PASS" if v["ok"] else "FAIL") + ": verified: " + v["line"])
        return 0 if v["ok"] else 3
    if a.action == "debloat":
        return debloat(a.name, a.apply, a.on)
    if a.action == "start":
        r = probe.find(a.name or "", want_version=False) if a.name and probe.NAME_OK.match(a.name) and not a.on else None
        if not r or not r["installed"] or not r.get("where"):
            print("FAIL: not installed here, or no name. NEXT: fieldkit software find " + (a.name or "git"))
            return 3
        print(("RUN: " if a.apply else "DRY RUN (add --apply): ") + r["where"])
        if a.apply:
            from .. import proc
            proc.Popen([r["where"]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       **({} if sys.platform == "win32" else {"start_new_session": True}))
            print("PASS: started " + a.name)
        return 0
    if a.action in ("verify", "leftovers"):
        from . import actions
        if a.on or not probe.NAME_OK.match(a.name or ""):
            print(f"FAIL: give one program name; run it on the computer itself. NEXT: fieldkit software {a.action} git")
            return 2
        if a.action == "verify":
            v = actions.verify("uninstall" if a.gone else "install", a.name)
            print(json.dumps(v, indent=1) if a.json else ("PASS: " if v["ok"] else "FAIL: ") + v["line"])
            return 0 if v["ok"] else 3
        rows = actions.leftovers(a.name)
        if a.json:
            print(json.dumps(rows, indent=1))
        else:
            for r in rows:
                print(r)
            nxt = f'. NEXT: fieldkit size recycle "{rows[0]}"' if rows else ""
            print(f"{len(rows)} leftover folder(s){nxt}")
        return 3 if rows else 0
    if a.action in ("find", "where", "version") and not (a.name and probe.NAME_OK.match(a.name)):
        print("FAIL: give one program name (letters, digits, spaces, . _ + - and parentheses). NEXT: fieldkit software find git")
        return 2
    if a.on:
        if a.action == "audit":
            print("FAIL: audit saves a list on this computer; run `fieldkit software audit` there. NEXT: fieldkit software list --on " + a.on)
            return 2
        r, err = remote(a.on, "software-list" if a.action == "list" else "software", a.name)
        if r is None:
            print(f"FAIL: {a.on} did not answer ({err}). NEXT: fieldkit peers link doctor")
            return 1
        data = r.get("data")
        if a.json:
            print(json.dumps(data, indent=1))
        elif a.action == "list":
            print(r.get("text") or "")
        elif a.action == "find":
            print(probe.answer_line(data))
        else:
            print((data["where"] if a.action == "where" else data["version"]) or ("not found" if not data["installed"] else "-"))
        return 0 if (a.action == "list" or data.get("installed")) else 3
    if a.action in ("find", "where", "version"):
        r = probe.find(a.name)
        if a.json:
            print(json.dumps(r, indent=1))
        elif a.action == "find":
            print(probe.answer_line(r))
        else:
            print((r["where"] if a.action == "where" else r["version"]) or ("not found" if not r["installed"] else "-"))
        if not r["installed"] and not a.json:
            print(f"NEXT: {r.get('get') or 'fieldkit software list'}")
        return 0 if r["installed"] else 3
    if a.action == "list":
        unread = []
        rows = probe.listing(failed=unread)
        if a.json:
            print(json.dumps(rows, indent=1))
        else:
            for r in rows:
                print(f"{r['name']:<40} {r['version']:<18} {r['source']}")
            print(f"{_listed(unread)[0]}: {len(rows)} programs listed")
        return _listed(unread)[1]
    res = audit()
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        d = res["diff"]
        print(f"{_listed(res['unread'])[0]}: {res['count']} programs saved to {res['file']}")
        if d is None:
            print("first audit: nothing to compare with yet")
        else:
            print(f"since {res['since']}: {len(d['added'])} added, {len(d['removed'])} removed, {len(d['changed'])} changed")
            for r in d["added"]:
                print(f"  + {r['name']} {r['version']} ({r['source']})")
            for r in d["removed"]:
                print(f"  - {r['name']} {r['version']} ({r['source']})")
            for r in d["changed"]:
                print(f"  ~ {r['name']} {r['from']} -> {r['to']}")
    print("NEXT: fieldkit software audit  (again later to see what changed)")
    return _listed(res["unread"])[1]


if __name__ == "__main__":
    sys.exit(main())
