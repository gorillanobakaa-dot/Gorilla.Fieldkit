"""G9.10: the programs installed on this computer become tools, found and carded in their harness.

PowerToys, Sysinternals and the other command-line programs on a computer are invisible to a model until a card names
them. This module only FINDS and DESCRIBES: the data (names, jobs, safety) is `programs.yaml`, public; where a program
sits on THIS computer is written to this computer's `local/tools.yaml`, git-ignored, never published.

    fieldkit programs find [--json]            the programs found, by harness (reads PATH and known folders; changes nothing)
    fieldkit programs find NAME [--on PEER]    is NAME installed on this computer (or another)? where, version, which probe
    fieldkit programs list [--on PEER]         everything the package managers and app folders list
    fieldkit programs audit                    that list saved with a date, and what changed since the last audit
    fieldkit programs cards [--apply]          write their cards to local/tools.yaml (without --apply: show what would change)

A card has: entry (the found program), safety (unknown means irreversible), platforms with platforms_why, and its
harness domain. The block in local/tools.yaml between the two marker lines is rewritten whole each time; nothing else in
the file is touched. No program is started to learn what it is.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import yaml
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("programs.yaml")
BEGIN = "# BEGIN programs (written by `fieldkit programs cards`; do not edit by hand)"
END = "# END programs"
SYSTEM = {"win32": "windows", "linux": "linux", "darwin": "darwin"}


def data() -> dict:
    return load_yaml(DATA.read_text(encoding="utf-8")) or {}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:56]


def _is_program(path: Path) -> bool:
    if path.suffix.lower() == ".exe":
        return True
    return os.name != "nt" and os.access(path, os.X_OK) and not path.suffix


def _listing(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in folder.iterdir() if p.is_file() and _is_program(p))
    except OSError:
        return []


def _key(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def family_dirs() -> list[str]:
    return [os.path.expandvars(d) for fam in data().get("families", {}).values() for d in fam.get("dirs", [])]


def scan_dirs() -> list[Path]:
    """Folders to read: PATH, the scoop and winget link folders, and the known family folders. Order kept, no repeats."""
    found = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    home = Path.home()
    found += [str(home / "scoop" / "shims"), str(home / ".local" / "bin")]
    found.append(os.path.expandvars("%LOCALAPPDATA%/Microsoft/WinGet/Links"))   # not a folder elsewhere: skipped
    found += family_dirs()
    out, seen = [], set()
    for p in found:
        if _key(p) not in seen and Path(p).is_dir():
            seen.add(_key(p))
            out.append(Path(p))
    return out


def _skipped(folder: Path, rules: list[str]) -> bool:
    text = "/" + str(folder).replace("\\", "/").lower().strip("/") + "/"
    for r in rules:
        r = r.lower()
        if r.startswith("="):
            if text == r[1:] + "/":
                return True
        elif r.endswith("/"):
            if r in text:
                return True
        elif text.endswith(r + "/"):
            return True
    return False


def find(dirs: list[Path] | None = None) -> list[dict]:
    """Every program found: {name, path, title, domain, safety, family}. A name is listed once (the first folder wins)."""
    d = data()
    families, known = d.get("families", {}), d.get("known", {})
    fam_of = {exe.lower(): (fname, fam, meta or {}) for fname, fam in families.items() for exe, meta in fam["exes"].items()}
    in_family_dirs = {_key(x) for x in family_dirs()}
    skip_names = {n.lower() for n in d.get("skip_names", [])}
    default_domain = "windows" if os.name == "nt" else "fieldkit"
    result: dict[str, dict] = {}
    for folder in (dirs if dirs is not None else scan_dirs()):
        family_folder = _key(folder) in in_family_dirs
        for path in _listing(folder):
            name = path.stem
            low = name.lower()
            if low in result or low in skip_names:
                continue
            fam = fam_of.get(low)
            if fam is None and low.endswith("64") and low[:-2] in fam_of:
                continue                                   # the 64-bit copy of a program already described
            if fam is None and (family_folder or _skipped(folder, d.get("skip_path_parts", []))):
                continue                                   # a family folder lists only its own programs
            rec = {"name": name, "path": str(path), "family": None, "safety": "irreversible", "domain": default_domain,
                   "title": f"{name} (installed program, not described yet)"}
            if low in known:
                k = known[low]
                rec.update(title=k["title"], domain=k.get("domain", default_domain), safety=k.get("safety", "irreversible"))
            if fam:
                fname, family, meta = fam
                rec.update(family=fname, domain=family.get("domain", default_domain), safety=meta.get("safety", "irreversible"),
                           title=f"{family['title']}: {meta.get('title', name)}")
            result[low] = rec
    return sorted(result.values(), key=lambda r: (r["domain"], r["name"].lower()))


def missing(found: list[dict]) -> list[dict]:
    """The programs of a family for this system that are NOT here: described all the same, with how to get them, so a model
    that reads the card knows the tool exists and what to ask the owner to confirm."""
    system = SYSTEM.get(sys.platform, sys.platform)
    have = {r["name"].lower() for r in found}
    out = []
    for fname, fam in data().get("families", {}).items():
        if system not in (fam.get("platforms") or [system]):
            continue
        for exe, meta in fam["exes"].items():
            if exe.lower() in have:
                continue
            out.append({"name": exe, "path": None, "family": fname, "domain": fam.get("domain", "windows"),
                        "safety": (meta or {}).get("safety", "irreversible"), "install": fam.get("install", ""),
                        "title": f"{fam['title']}: {(meta or {}).get('title', exe)}"})
    return sorted(out, key=lambda r: (r["family"], r["name"].lower()))


def card(rec: dict) -> dict:
    """The tools.yaml entry of one found program."""
    system = SYSTEM.get(sys.platform, sys.platform)
    safety = rec["safety"] if rec["safety"] in ("read-only", "reversible") else "irreversible"
    c = {"id": "prog-" + _slug(rec["name"]), "title": rec["title"], "harness": "desk", "domain": rec["domain"],
         "entry": [rec["path"] or rec["name"]], "platforms": [system],
         "platforms_why": f"an installed {system} program: this card describes the copy found on this {system} computer",
         "effects": ["reads-files"] if safety == "read-only" else ["reads-files", "writes-files", "processes"],
         "safety": safety, "output": "third-party", "reviewed_by": "model",
         "notes": ("safety read from programs.yaml" if safety == "read-only" else
                   "safety unknown, so irreversible, until a person has read the program's own help")}
    if rec["path"]:
        c["path"] = rec["path"]
    else:                                                   # not installed here: say how to get it, as a step to confirm
        c["installed"] = False
        c["notes"] = ("not installed on this computer. To get it: " + (rec.get("install") or "ask the owner") +
                      ". Installing is a confirmed action: ask the owner first.")
    if rec.get("family"):
        c["family"] = rec["family"]
    return c


def render(cards: list[dict]) -> str:
    body = yaml.safe_dump({"tools": cards}, sort_keys=False, allow_unicode=True, width=200)
    return BEGIN + "\n" + "\n".join(body.splitlines()[1:]) + "\n" + END + "\n"


def merge(existing: str, cards: list[dict]) -> str:
    """local/tools.yaml with the programs block replaced (or appended); the rest is kept as it is."""
    block = render(cards)
    if not re.search(r"^tools:", existing, re.M):            # the block continues a `tools:` list, so the file needs one
        existing = "tools:\n" + existing if not existing.strip() else existing.rstrip("\n") + "\ntools:\n"
    if BEGIN in existing and END in existing:
        pre, rest = existing.split(BEGIN, 1)
        return pre + block + rest.split(END, 1)[1].lstrip("\n")
    sep = "" if not existing or existing.endswith("\n") else "\n"
    return existing + sep + ("\n" if existing else "") + block


def local_tools() -> Path:
    root = os.environ.get("FIELDKIT_LOCAL") or str(Path(__file__).resolve().parents[2] / "local")
    return Path(root) / "tools.yaml"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fieldkit programs", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["find", "cards", "list", "audit"])
    ap.add_argument("name", nargs="?", help="find NAME: is this program installed? (see fieldkit software)")
    ap.add_argument("--on", metavar="PEER", help="find NAME / list: ask another computer of the household")
    ap.add_argument("--apply", action="store_true", help="cards: write local/tools.yaml (default: only show)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action in ("list", "audit") or (a.action == "find" and (a.name or a.on)):   # P79: the one software tool answers
        from ..software import cli as software_cli
        return software_cli.main([a.action] + ([a.name] if a.name else []) + (["--on", a.on] if a.on else [])
                                 + (["--json"] if a.json else []))
    recs = find()
    if a.action == "find":
        if a.json:
            print(json.dumps(recs, indent=1))
        else:
            for r in recs:
                print(f"{r['domain']:<10} {r['safety']:<12} {r['name']:<28} {r['title']}")
            by: dict[str, int] = {}
            for r in recs:
                by[r["domain"]] = by.get(r["domain"], 0) + 1
            print(f"PASS: {len(recs)} programs found ({', '.join(f'{k} {v}' for k, v in sorted(by.items())) or 'none'})")
        print("NEXT: fieldkit programs cards --apply")
        return 0
    target = local_tools()
    cards = [card(r) for r in recs + missing(recs)]
    if not a.apply:
        print(f"PASS: {len(cards)} cards would be written to {target} (not written; add --apply)")
        return 0
    old = target.read_text(encoding="utf-8") if target.exists() else ""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(merge(old, cards), encoding="utf-8")
    print(f"PASS: {len(cards)} cards written to {target}")
    print("NEXT: fieldkit tools check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
