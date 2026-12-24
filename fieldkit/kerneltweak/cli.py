"""fieldkit kerneltweak: the kernel scripts that set values, as one tool (G9.3).

kernel_config_injector.py (a change-set of .config flags) and universal_freedom_installer.py (patched sources copied
into a tree) did the same job with other values: put known values into a kernel source tree. Their values are data in
tweaks.yaml; this tool previews, applies, undoes and verifies them on any tree, on Windows and Linux. The other kernel
scripts (namer, make_patches, self-test, verify_patches, the rebuild, the README audit) do more than set values and run
their own file, as before. Every old card id is an alias in ids.yaml (zero-loss capture).

  fieldkit kerneltweak list | show ID
  fieldkit kerneltweak config TREE --preview|--apply|--undo|--verify
  fieldkit kerneltweak install-files TREE --preview|--apply|--undo|--verify [--source DIR]
  fieldkit kerneltweak tb-debian-kernel-kernel-config-injector TREE        (an old id: does what the script did)
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from .. import proc
from ..core import settings

HERE = Path(__file__).resolve().parent
MODES = ("preview", "apply", "undo", "verify")


def tweaks():
    return {t["id"]: t for t in settings.read_file(HERE / "tweaks.yaml")["tweaks"]}


def ids():
    return settings.read_file(HERE / "ids.yaml")["ids"]


def source_dir():
    """The debian-kernel scripts and patched sources: kernel.project of fieldkit.local.json, else toolbox/."""
    p = (settings.local_settings().get("kernel") or {}).get("project")
    cands = [Path(p)] if p else []
    cands.append(settings.state_root() / "toolbox" / "debian-kernel")
    for c in cands:                                     # the first that holds the patched sources
        if (c / "kernel_config_injector.py").is_file() and (c / "reg.c").is_file():
            return c
    return next((c for c in cands if c.is_dir()), cands[-1])


def journal(tree, tweak):
    key = hashlib.sha256(str(Path(tree).resolve()).encode()).hexdigest()[:12]
    return settings.state_root() / "state" / "kerneltweak" / f"{tweak}-{key}.json"


# -- .config ----------------------------------------------------------------------------------------------------------

def kline(flag, value):
    return f"# {flag} is not set\n" if value == "n" else f"{flag}={value}\n"


def kconfig_plan(lines, flags):
    """(new lines, changed flags, appended flags) - the injector's own rule, unchanged."""
    out, seen, changed, added = [], set(), [], []
    for line in lines:
        hit = next((f for f in flags if line.startswith(f"{f}=") or line.startswith(f"# {f} is not set")), None)
        if hit:
            new = kline(hit, flags[hit])
            if new != line:
                changed.append(hit)
            out.append(new)
            seen.add(hit)
        else:
            out.append(line)
    for f, v in flags.items():
        if f not in seen:
            out.append(kline(f, v))
            added.append(f)
    return out, changed, added


def do_kconfig(t, tree, mode):
    cfg = Path(tree) / t["file"]
    if not cfg.is_file():
        return 1, {"error": f"no .config in {tree}: configure the tree first"}
    text = cfg.read_text(encoding="utf-8", errors="surrogateescape")
    lines = text.splitlines(keepends=True)
    new, changed, added = kconfig_plan(lines, t["flags"])
    rep = {"tweak": t["id"], "tree": str(tree), "flags": len(t["flags"]), "differ": changed, "missing": added}
    jp = journal(tree, t["id"])
    if mode == "preview":
        return 0, rep
    if mode == "verify":
        return (0 if not changed and not added else 3), rep
    if mode == "apply":
        if changed or added:
            jp.parent.mkdir(parents=True, exist_ok=True)
            jp.write_text(json.dumps({"file": str(cfg), "before": text}), encoding="utf-8")
            cfg.write_text("".join(new), encoding="utf-8", errors="surrogateescape")
        rep["next"] = t.get("next", "").replace("TREE", str(tree))
        rep["phantom_mivybridge"] = any("CONFIG_MIVYBRIDGE" in x for x in new)
        return 0, rep
    if not jp.is_file():
        return 3, dict(rep, refused="no journal of an apply on this tree: nothing to undo")
    j = json.loads(jp.read_text(encoding="utf-8"))
    Path(j["file"]).write_text(j["before"], encoding="utf-8", errors="surrogateescape")
    jp.unlink()
    return 0, dict(rep, restored=j["file"])


# -- patched files ----------------------------------------------------------------------------------------------------

def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None


def _copy_all(rows, src, tree, rep):
    lost = [r["file"] for r in rows if r["state"] == "no-source"]
    if lost:
        return 3, dict(rep, refused=f"nothing was copied, these files are not in {src}: {', '.join(lost)}")
    done = []
    for r in rows:
        if r["state"] != "differs":
            continue
        d = Path(tree) / r["dest"]
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists() and not Path(str(d) + ".orig_backup").exists():
            shutil.copy2(d, str(d) + ".orig_backup")          # the installer's own backup rule
        shutil.copy2(src / r["file"], d)
        done.append(r["dest"])
    return 0, dict(rep, copied=done)


def do_files(t, tree, mode, source=None):
    src = Path(source) if source else source_dir()
    rows = []
    for name, rel in sorted(t["files"].items()):
        s, d = src / name, Path(tree) / rel
        rows.append({"file": name, "dest": rel, "source": s.is_file(),
                     "state": "no-source" if not s.is_file() else ("in-place" if _sha(s) == _sha(d) else "differs")})
    rep = {"tweak": t["id"], "tree": str(tree), "source": str(src), "files": rows}
    if mode == "preview":
        return 0, rep
    if mode == "verify":
        return (0 if all(r["state"] == "in-place" for r in rows) else 3), rep
    if mode == "apply":
        return _copy_all(rows, src, tree, rep)
    restored = []
    for r in rows:
        d = Path(tree) / r["dest"]
        b = Path(str(d) + ".orig_backup")
        if b.is_file():
            shutil.copy2(b, d)
            restored.append(r["dest"])
    return (0 if restored else 3), dict(rep, restored=restored)


def run(tweak, tree, mode, source=None):
    t = tweaks()[tweak]
    if t["kind"] == "kconfig":
        return do_kconfig(t, tree, mode)
    return do_files(t, tree, mode, source)


def overlay(cards):
    """An old kernel script card starts the tool; one that set values also previews, undoes and verifies."""
    known = None
    out = []
    for card in cards:
        cid = str(card.get("id", ""))
        if cid.startswith(("tb-debian-kernel-", "debian-kernel/")):
            known = ids() if known is None else known
            old = known.get(cid)
            if old:
                start = ["python", "-m", "fieldkit", "kerneltweak", cid]
                card = dict(card, entry=start)
                if old["op"] == "apply":
                    card["modes"] = {m: start + [f"--{m}"] for m in ("preview", "undo", "verify")}
        out.append(card)
    return out


def script_argv(old, rest):
    f = source_dir() / old["file"]
    if f.suffix == ".sh":
        return ["bash", str(f)] + rest
    return [sys.executable, str(f)] + rest


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit kerneltweak", description=__doc__.split("\n\n")[0])
    ap.add_argument("what", help="list, show, a tweak id or an old card id")
    ap.add_argument("tree", nargs="?", help="the kernel source tree (show: the id)")
    g = ap.add_mutually_exclusive_group()
    for m in MODES:
        g.add_argument(f"--{m}", action="store_true")
    ap.add_argument("--source", help="install-files: the folder of patched sources (default kernel.project)")
    ap.add_argument("--json", action="store_true")
    a, rest = ap.parse_known_args(argv)
    out = lambda d: print(json.dumps(d, indent=1, default=str))  # noqa: E731
    tw, known = tweaks(), ids()

    if a.what == "list":
        rows = [{"id": k, "title": v["title"], "values": len(v.get("flags") or v.get("files") or {})}
                for k, v in tw.items()]
        aliases = {k: v["op"] for k, v in known.items()}
        if a.json:
            out({"tweaks": rows, "aliases": aliases})
        else:
            for r in rows:
                print(f"  {r['id']:14} {r['values']:4} value(s)  {r['title']}")
            print(f"{len(rows)} tweak(s); {len(aliases)} old id(s) as aliases "
                  f"({sum(1 for v in aliases.values() if v == 'run')} run as they are)")
            print("NEXT: fieldkit kerneltweak config TREE --preview")
        return 0
    if a.what == "show":
        k = a.tree or ""
        if k in tw:
            out(tw[k])
        elif k in known:
            out(dict(known[k], id=k))
        else:
            print(f"unknown id: {k}\nNEXT: fieldkit kerneltweak list")
            return 2
        return 0

    tweak, mode = a.what, next((m for m in MODES if getattr(a, m)), None)
    if tweak in known:
        old = known[tweak]
        if old["op"] == "run":
            if mode in ("preview", "undo", "verify"):
                print(f"{tweak} runs its own script ({old['why']}); it has no {mode} of its own\n"
                      f"NEXT: read {old['file']} before running fieldkit kerneltweak {tweak}")
                return 3
            return proc.call(script_argv(old, ([a.tree] if a.tree else []) + rest))
        tweak, mode = old["tweak"], mode or old["op"]
    if tweak not in tw:
        print(f"unknown id: {a.what}\nNEXT: fieldkit kerneltweak list")
        return 2
    if rest:
        print(f"unknown arguments: {' '.join(rest)}\nNEXT: fieldkit kerneltweak --help")
        return 2
    if not a.tree or not Path(a.tree).is_dir():
        print(f"no kernel source tree given (or not a folder): {a.tree}\nNEXT: fieldkit kerneltweak {tweak} TREE --preview")
        return 2
    rc, rep = run(tweak, a.tree, mode or "preview", a.source)
    if a.json:
        out(rep)
    else:
        if "error" in rep:
            print(rep["error"])
        elif "flags" in rep and isinstance(rep["flags"], int):
            print(f"{tweak} on {a.tree}: {rep['flags']} flag(s); {len(rep['differ'])} differ, "
                  f"{len(rep['missing'])} missing")
            for f in (rep["differ"] + rep["missing"])[:40]:
                print(f"  {f} -> {tw[tweak]['flags'][f]}")
        else:
            for r in rep["files"]:
                print(f"  {r['state']:9} {r['file']:24} -> {r['dest']}")
        for k in ("refused", "restored", "copied", "next"):
            if rep.get(k):
                print(f"  {k}: {rep[k]}")
        nxt = {"preview": "--apply", "apply": "--verify", "undo": "--verify", "verify": "--preview"}[mode or "preview"]
        print(f"{tweak}: {mode or 'preview'} -> exit {rc}\nNEXT: fieldkit kerneltweak {tweak} {a.tree} {nxt}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
