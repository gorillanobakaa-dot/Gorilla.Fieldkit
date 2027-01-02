"""The ready-made gorilla-audit programs that come with Fieldkit (audit_bin/), for a computer without Rust.

A release builds them itself, from its own sources, and puts them into its zip: `python -m fieldkit.desk.auditbin BUILT`
(.github/workflows/release.yml). They are never committed: every change of the crate would add about 9 MB to the repository.

The same as findbin.py (it does the work; this file only names the other crate, folder and programs):
.github/workflows/audit-binaries.yml builds them, `fieldkit emerge run gorilla-audit-packaged` brings them here.

A copy made with git has none of them. The first command that needs the program takes it once from the newest published
release (`bring`), compared with the release's SHA256SUMS, and keeps it in the person's own folder for every copy here."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sys
import time
from functools import partial
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core import heldfile
from fieldkit.desk import findbin

ROOT = findbin.ROOT
CRATE = "rust/gorilla-audit"
WORKFLOW = "audit-binaries"
FOLDER = Path(__file__).with_name("audit_bin")
PROGRAMS = ("windows-x64/gorilla-audit.exe", "linux-x64/gorilla-audit", "macos-x64/gorilla-audit",
            "macos-arm64/gorilla-audit")

AGAIN = 3600                              # seconds before a failed fetch is tried again

sha256 = findbin.sha256
manifest = findbin.manifest
fingerprint = partial(findbin.fingerprint, crate=CRATE)
here = partial(findbin.here, programs=PROGRAMS)
store = partial(findbin.store, crate=CRATE, programs=PROGRAMS)

def packaged(folder: Path = FOLDER, root: Path = ROOT, name: str | None = None) -> tuple[Path | None, str]:
    """(the program for this computer, "") when its hash and its sources match, else (None, why not)."""
    return findbin.packaged(folder, root, here() if name is None else name, CRATE)

def fetch(ctx=None, run: str = "", src: str = "") -> dict:
    """Emerge stage: take the programs of one successful audit-binaries run built from this checkout's sources."""
    return findbin.fetch(ctx, run, src, WORKFLOW, CRATE, PROGRAMS, "audit_bin")

def kept_in(env=None) -> Path:
    """The person's own folder for the program a release brought: outside every checkout, so ten copies share one."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_READY_DIR"):
        return Path(env["FIELDKIT_READY_DIR"])
    base = env.get("LOCALAPPDATA") if sys.platform == "win32" else env.get("XDG_DATA_HOME")
    return Path(base or Path.home() / ".local" / "share") / "Fieldkit" / "ready"

def kept(folder: Path | None = None) -> Path | None:
    """The program `bring` put here, when its hash is still the one of the release."""
    folder = folder or kept_in()
    known = manifest(folder).get("files") or {}
    return next((folder / n for n, want in known.items() if (folder / n).is_file() and sha256(folder / n) == want), None)

def old(exe: Path, folder: Path | None = None, own: str = "") -> bool:
    """True for a program a release brought (`bring`) when that release is older than this copy of Fieldkit."""
    from fieldkit.core import relupdate
    folder = folder or kept_in()
    if folder not in Path(exe).parents:
        return False
    return relupdate.vkey(manifest(folder).get("version", "0")) < relupdate.vkey(own or relupdate.version_of(ROOT) or "0")

def bring(folder: Path | None = None, now=time.time, say=print) -> tuple[Path | None, str]:
    """Take this computer's program out of the newest release: (path, "") or (None, why not). One try an hour: a
    computer with no network must not wait again at each command."""
    from fieldkit.core import relupdate
    folder, name = folder or kept_in(), here()
    if not name:
        return None, "no ready program is made for this kind of computer"
    tried = folder / "tried.txt"
    with contextlib.suppress(OSError):
        if -60 < now() - tried.stat().st_mtime < AGAIN:      # a file just written can be some ms ahead of the clock
            return None, f"the last try, less than an hour ago, said: {tried.read_text(encoding='utf-8')}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        new, have = relupdate.latest(), kept(folder)
        if have and manifest(folder).get("version") == new["version"]:       # nothing newer is out: ask again in an hour
            tried.write_text("this is the newest release", encoding="utf-8")
            return have, ""
        say("Fetching the ready program of the newest Fieldkit release, once (about 29 MB) ...")
        _keep(folder, name, _from_release(relupdate, new, name), new["version"])
        tried.unlink(missing_ok=True)
        return folder / name, ""
    except (relupdate.Refused, OSError, ValueError) as e:
        with contextlib.suppress(OSError):
            tried.write_text(str(e)[:300], encoding="utf-8")
        return None, str(e)[:300]

def release_files(relupdate, new: dict) -> dict:
    """-> {path: bytes} of a release's zip. Refused when it differs from its published sum."""
    c = relupdate.cfg()
    zipped, sums = (c[k].format(version=new["version"]) for k in ("archive", "sums"))
    lost = [n for n in (zipped, sums) if n not in new["assets"]]
    if lost:
        raise relupdate.Refused(f"the release {new['tag']} has no {lost[0]}")
    get = partial(relupdate._get, hosts=c["hosts"], local_ok=new["local"])
    listed, data = get(new["assets"][sums], limit=1_000_000), get(new["assets"][zipped])
    relupdate.verify_download(data, listed.decode("utf-8"), zipped)
    return relupdate.read_zip(io.BytesIO(data), new["version"])

def _from_release(relupdate, new: dict, name: str) -> bytes:
    """-> the program. Refused when the zip or the program differs from its published sum."""
    files = release_files(relupdate, new)
    known = json.loads(files.get("fieldkit/desk/audit_bin/manifest.json", b"{}")).get("files") or {}
    program = files.get(f"fieldkit/desk/audit_bin/{name}", b"")
    if not program or hashlib.sha256(program).hexdigest() != known.get(name):
        raise relupdate.Refused(f"the release {new['tag']} holds no sound program for this computer")
    return program

def _keep(folder: Path, name: str, data: bytes, version: str) -> None:
    """The program first, its manifest last, each swapped in whole: a run cut in the middle leaves nothing that counts."""
    listed = json.dumps({"version": version, "files": {name: hashlib.sha256(data).hexdigest()}}, indent=1) + "\n"
    for to, body in ((folder / name, data), (folder / "manifest.json", listed.encode())):
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_name(f"{to.name}.{os.getpid()}.part")
        part.write_bytes(body)
        part.chmod(0o755)
        if heldfile.replace_quiet(part, to) == "parked":     # it runs right now: the old program and its manifest stay
            raise OSError(f"{to.name} is in use; the newer one is taken at a later command")

def into_tree(built: Path, root: Path = ROOT, run: str = "") -> str:
    """The programs just built (one folder per system) join the files of this checkout; the git tree that holds all of
    them, for `git archive`. Nothing is committed. Raises when one program is missing: a release never ships without."""
    folder = Path(root) / "fieldkit" / "desk" / "audit_bin"
    done = store(Path(built), folder, root, run)
    if not done["ok"]:
        raise SystemExit(f"audit programs: {done['detail']}")
    git = partial(fkproc.run, cwd=root, capture_output=True, text=True, check=True)
    where = folder.relative_to(root).as_posix()
    git(["git", "add", "-f", "--", where])
    git(["git", "update-index", "--chmod=+x", "--", *(f"{where}/{name}" for name in PROGRAMS)])
    return git(["git", "write-tree"]).stdout.strip()


if __name__ == "__main__":
    print(into_tree(Path(sys.argv[1]), run=" ".join(sys.argv[2:])))
