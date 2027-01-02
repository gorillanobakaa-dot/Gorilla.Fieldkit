"""The ready programs and tool collections every new computer gets with Fieldkit (ready_programs.json is the list).

Owner, 2 January 2027: a friend installed Fieldkit and Gorilla Trash was not there. The programs were built only on the
owner's computer, and the collections came only to a person who typed `fieldkit gather` and had the GitHub program.

    python -m fieldkit.desk.readybin build SYSTEM TARGET OUT   one system's programs (.github/workflows/ready-binaries.yml)
    python -m fieldkit.desk.readybin gather                    the public collections into toolbox/, each looked through
    python -m fieldkit.desk.readybin pack BUILT [RUN]          put programs and collections into the release's files
    python -m fieldkit.desk.readybin check ZIP                 exit 3 names everything a release zip lacks
    python -m fieldkit.desk.readybin bring                     a copy made with git takes them from the newest release

They are never committed: a release builds them from source and puts them into its zip."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import zipfile
from functools import lru_cache, partial
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.desk import findbin

ROOT = findbin.ROOT
LIST = Path(__file__).with_name("ready_programs.json")
FOLDER = Path(__file__).with_name("ready_bin")
WHERE = "fieldkit/desk/ready_bin"


@lru_cache(maxsize=1)
def listed() -> dict:
    return json.loads(LIST.read_text(encoding="utf-8"))


def system(name: str = "", machine: str = "") -> str:
    """"windows-x64" and so on, or "" when nothing is made for this kind of computer."""
    return findbin.here(name, machine, tuple(listed()["systems"]))


def file_of(name: str, on: str) -> str:
    return f"{on}/{name}" + (".exe" if on.startswith("windows") else "")


def expected(on: str = "") -> list[str]:
    """Every file ready_bin must hold, for one system or for all."""
    return [file_of(p["name"], s) for s in listed()["systems"] if on in ("", s) for p in listed()["programs"]
            if s in p.get("systems", listed()["systems"])]


def brought() -> Path:
    """Where `bring` keeps the programs of a release: the person's own folder, one for every copy here."""
    from fieldkit.desk import auditbin
    return auditbin.kept_in().with_name(auditbin.kept_in().name + "-programs")


def program(name: str) -> Path | None:
    """The ready program for this computer when its SHA-256 is the listed one, else None. Packaged first, then brought."""
    on = system()
    file = file_of(name, on) if on else ""
    for folder in (FOLDER, brought()):
        want, path = (findbin.manifest(folder).get("files") or {}).get(file), folder / file
        if want and path.is_file() and findbin.sha256(path) == want:
            if sys.platform != "win32" and not os.access(path, os.X_OK):
                path.chmod(path.stat().st_mode | 0o755)        # some unzip tools drop the permission to run
            return path
    return None


def collections() -> list[dict]:
    """The public sources of imports.yaml that travel in the package (never the person's own local/imports.yaml)."""
    from fieldkit import gather
    return [s for s in gather.load_manifest(private=False) if s["name"] not in listed()["collections_left_out"]]


# ---------------------------------------------------------------------------------------------- making a release
def newest_source(repo: str, to: Path, run=fkproc.run) -> Path:
    """The source of the newest version tag of another public repository."""
    if not to.is_dir():
        tags = run(["git", "ls-remote", "--tags", "--refs", "--sort=-v:refname", repo, "v*"], capture_output=True, text=True,
                   check=True).stdout.split()
        run(["git", "clone", "-q", "--depth", "1", "--branch", tags[1].split("/")[-1], repo, str(to)], check=True)
    return to


def build(on: str, target: str, out: Path, root: Path = ROOT, run=fkproc.run) -> list[str]:
    """Compile every program of one system from vendored or dependency-free source, offline, start each once."""
    made, out = [], Path(out).resolve()
    for p in listed()["programs"]:
        file = file_of(p["name"], on)
        if file not in expected(on):
            continue
        src = root / p["crate"] if p.get("crate") else newest_source(p["repo"], out.with_name("ready-sources") / p["repo"].split("/")[-1])
        run(["cargo", "build", "--release", "--offline", "--locked", "--target", target], cwd=src, check=True)
        (out / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "target" / target / "release" / Path(file).name, out / file)
        made.append(file)
    return made


def start_each(out: Path, on: str, before: tuple = (), run=fkproc.run) -> list[str]:
    """-> the programs that do not start (a lost library, a processor command an old computer lacks)."""
    bad = []
    for p in listed()["programs"]:
        file = file_of(p["name"], on)
        if file in expected(on):
            r = run([*before, str(Path(out).resolve() / file), *p["try"]], capture_output=True, text=True)
            bad += [] if r.returncode in (0, 2) and (r.stdout + r.stderr).strip() else [f"{file}: exit {r.returncode}"]
    return bad


def _store(built: Path, folder: Path, about: str) -> None:
    lost = [f for f in expected() if not (built / f).is_file()]
    if lost:
        raise SystemExit(f"ready programs: missing in the build: {', '.join(lost)}")
    for file in expected():
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(built / file, folder / file)
    (folder / "manifest.json").write_text(
        json.dumps({"built_by": about, "files": {f: findbin.sha256(folder / f) for f in expected()}}, indent=1) + "\n",
        encoding="utf-8", newline="\n")


def unseen(folder: Path, findings=None) -> dict:
    """{"collection/file:line": sum} of every line the privacy scan names and nobody has looked at yet. A line counts
    as looked at only when its exact text stands in ready_programs.json: a changed or new one is named again."""
    from fieldkit.core import privacy
    seen, new = set(listed()["lines_looked_at"]["sums"]), {}
    for file, found in (privacy.scan_path(folder) if findings is None else findings).items():
        if Path(file).name == "PROVENANCE.json":            # it records where the collection came from, by design
            continue
        lines = Path(file).read_bytes().decode("utf-8", "replace").splitlines()
        for one in found:
            n = one.get("line") or 0
            text = lines[n - 1].strip() if 0 < n <= len(lines) else ""
            told = hashlib.sha256(text.encode()).hexdigest()[:16] if text else "the whole file"
            if told not in seen:
                new[f"{folder.name}/{Path(file).relative_to(folder).as_posix()}:{n}"] = told
    return new


def _gathered() -> None:
    """Every public collection into toolbox/. A source that fails, or holds something personal, stops the release."""
    from fieldkit import gather
    for src in collections():
        bad = gather.gather_one(src)["compile_errors"] or unseen(gather.TOOLBOX / src["name"])
        if bad:
            raise SystemExit(f"{src['name']}: not packed: {bad}")
        for left in (gather.TOOLBOX / src["name"]).rglob("__pycache__"):
            shutil.rmtree(left)


def pack(built: Path, root: Path = ROOT, about: str = "", gathered=_gathered) -> None:
    """Programs and collections join the files `git archive` packs. Nothing is committed."""
    _store(Path(built), root / WHERE, about)
    gathered()
    git = partial(fkproc.run, cwd=root, capture_output=True, text=True, check=True)
    git(["git", "add", "-f", "--", WHERE, "toolbox"])
    git(["git", "update-index", "--chmod=+x", "--", *(f"{WHERE}/{f}" for f in expected())])


def missing(path: Path) -> list[str]:
    """What a release zip lacks: a program of any system (or one with another SHA-256), a collection."""
    with zipfile.ZipFile(path) as z:
        names = {n.split("/", 1)[1]: n for n in z.namelist() if "/" in n}
        known = json.loads(z.read(names[f"{WHERE}/manifest.json"])) if f"{WHERE}/manifest.json" in names else {}
        bad = []
        for file in expected():
            at = names.get(f"{WHERE}/{file}")
            if not at or hashlib.sha256(z.read(at)).hexdigest() != (known.get("files") or {}).get(file):
                bad.append(f"program {file}")
        bad += [f"collection {s['name']}" for s in collections() if f"toolbox/{s['name']}/PROVENANCE.json" not in names]
        others = ("find_bin/windows-x64/fieldkit-find.exe", "audit_bin/windows-x64/gorilla-audit.exe")
        return bad + [f"program {n}" for n in others if f"fieldkit/desk/{n}" not in names]


# --------------------------------------------------------------------------------------------- a copy made with git
def bring(root: Path = ROOT, say=print) -> list[str]:
    """A copy made with git holds neither programs nor collections: take what is missing out of the newest release, in
    one download. -> what was added. Raises relupdate.Refused or OSError."""
    from fieldkit.core import relupdate
    from fieldkit.desk import auditbin
    on = system()
    need = [p["name"] for p in listed()["programs"] if on and file_of(p["name"], on) in expected(on) and not program(p["name"])]
    lost = [s["name"] for s in collections() if not (root / "toolbox" / s["name"]).is_dir()]
    if not need and not lost:
        return []
    say("Fetching the ready programs and tool collections of the newest Fieldkit release, once ...")
    new = relupdate.latest()
    files = auditbin.release_files(relupdate, new)
    known = json.loads(files.get(f"{WHERE}/manifest.json", b"{}")).get("files") or {}
    done = _put_programs({file_of(n, on): files.get(f"{WHERE}/{file_of(n, on)}", b"") for n in need}, known, new)
    return done + [n for n in lost if _put_collection(root, n, files)]


def _put_programs(wanted: dict, known: dict, new: dict) -> list[str]:
    from fieldkit.core import heldfile, relupdate
    folder = brought()
    have = findbin.manifest(folder).get("files") or {}
    for file, data in wanted.items():
        if not data or hashlib.sha256(data).hexdigest() != known.get(file):
            raise relupdate.Refused(f"the release {new['tag']} holds no sound {file}")
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        part = (folder / file).with_name(f"{Path(file).name}.{os.getpid()}.part")
        part.write_bytes(data)
        part.chmod(0o755)
        if heldfile.replace_quiet(part, folder / file) != "parked":      # parked: it runs now; the next call swaps it
            have[file] = known[file]
    if wanted:
        (folder / "manifest.json").write_text(json.dumps({"version": new["version"], "files": have}, indent=1) + "\n", encoding="utf-8")
    return [Path(f).stem for f in wanted]


def _put_collection(root: Path, name: str, files: dict) -> bool:
    mine = {rel: data for rel, data in files.items() if rel.startswith(f"toolbox/{name}/")}
    for rel, data in mine.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    return bool(mine)


def _built(on: str, target: str, out: str) -> list[str]:
    print("\n".join(build(on, target, Path(out))))
    if on == "macos-x64":                     # does not start on an arm64 Mac without Rosetta: GitHub's machine has none
        return []
    old = start_each(Path(out), on, ("qemu-x86_64", "-cpu", "Nehalem")) if on == "linux-x64" else []
    return start_each(Path(out), on) + old


def _brought_here() -> list[str]:
    from fieldkit.core import relupdate
    try:
        print("added: " + (", ".join(bring()) or "nothing, all of it is here"))
    except (relupdate.Refused, OSError) as e:
        return [str(e)[:300]]
    return []


#: verb -> (the fewest words after it, the most, what it does; a list it returns is what is missing)
VERBS = {"build": (3, 3, _built), "gather": (0, 0, _gathered), "bring": (0, 0, _brought_here),
         "pack": (1, 2, lambda built, about="": pack(Path(built), about=about)), "check": (1, 1, lambda z: missing(Path(z)))}


def main(argv: list[str]) -> int:
    verb, *rest = argv or [""]
    fewest, most, do = VERBS.get(verb, (1, 0, None))
    if not fewest <= len(rest) <= most:
        print(__doc__)
        return 2
    bad = do(*rest) or []
    for line in bad:
        print(f"MISSING {line}")
    return 3 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
