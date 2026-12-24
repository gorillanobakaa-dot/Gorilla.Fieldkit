"""The ready-made fieldkit-find programs that come with Fieldkit (find_bin/), for a computer without Rust.

.github/workflows/find-binaries.yml builds them; `fieldkit emerge run fieldkit-find-packaged` brings them
here and writes find_bin/manifest.json: the fingerprint of the Rust sources they were built from and a SHA-256 of each.
A program is used only when both still match, and tests/test_desk_findbin.py fails when the sources changed."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit import proc as fkproc

ROOT = Path(__file__).resolve().parents[2]
CRATE = "rust/fieldkit-find"
FOLDER = Path(__file__).with_name("find_bin")
EXE = "fieldkit-find.exe" if sys.platform == "win32" else "fieldkit-find"
PROGRAMS = ("windows-x64/fieldkit-find.exe", "linux-x64/fieldkit-find", "macos-x64/fieldkit-find",
            "macos-arm64/fieldkit-find")

def fingerprint(root: Path = ROOT, crate: str = CRATE) -> str:
    """One SHA-256 over what the program is built from; line endings do not count. The data it carries inside itself
    (words.yaml, read with include_str!) is part of it: new words need new programs."""
    crate = Path(root) / crate
    out = hashlib.sha256()
    for path in [crate / "Cargo.toml", crate / "Cargo.lock", *sorted(crate.glob("*.yaml")),
                 *sorted((crate / "src").rglob("*.rs"))]:
        out.update(path.relative_to(crate).as_posix().encode() + b"\0")
        out.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return out.hexdigest()

def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def here(system: str = "", machine: str = "", programs: tuple = PROGRAMS) -> str:
    """The program for this computer, or "" when none is made for it. Windows on ARM runs the x64 one."""
    system, machine = system or sys.platform, (machine or platform.machine()).lower()
    x64, arm = machine in ("amd64", "x86_64"), machine in ("arm64", "aarch64")
    if system == "win32" and (x64 or arm):
        return programs[0]
    if system.startswith("linux") and x64:
        return programs[1]
    if system == "darwin" and (x64 or arm):
        return programs[2] if x64 else programs[3]
    return ""

def manifest(folder: Path = FOLDER) -> dict:
    try:
        return json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def packaged(folder: Path = FOLDER, root: Path = ROOT, name: str | None = None, crate: str = CRATE) -> tuple[Path | None, str]:
    """(the program for this computer, "") when its hash and its sources match, else (None, why not)."""
    name = here() if name is None else name
    if not name:
        return None, "no ready program is made for this kind of computer"
    known, path = manifest(folder), Path(folder) / name
    if name not in (known.get("files") or {}) or not path.is_file():
        return None, "no ready program came with this copy of Fieldkit"
    if sha256(path) != known["files"][name]:
        return None, f"the ready program is damaged or was changed ({path}); download Fieldkit again"
    # a wheel carries no Rust sources (E10 test 1): with none to compare, the hash above is the check
    if (Path(root) / crate / "Cargo.toml").is_file() and known.get("source") != fingerprint(root, crate):
        return None, "the ready program was built from other sources than this copy has"
    if sys.platform != "win32" and not os.access(path, os.X_OK):
        try:                                                  # some unzip tools drop the permission to run
            path.chmod(path.stat().st_mode | 0o755)
        except OSError:
            return None, f"this computer may not run {path}: chmod +x it"
    return path, ""

def store(downloaded: Path, folder: Path = FOLDER, root: Path = ROOT, run: str = "", crate: str = CRATE,
          programs: tuple = PROGRAMS) -> dict:
    """Copy the four programs out of the downloaded artifacts (one folder per name) and write the manifest."""
    missing = [name for name in programs if not (Path(downloaded) / name).is_file()]
    if missing:
        return {"ok": False, "detail": f"missing in the download: {', '.join(missing)}"}
    files = {}
    for name in programs:
        to = Path(folder) / name
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(downloaded) / name, to)
        files[name] = sha256(to)
    (Path(folder) / "manifest.json").write_text(
        json.dumps({"source": fingerprint(root, crate), "built_by": run, "files": files}, indent=1) + "\n",
        encoding="utf-8", newline="\n")
    return {"ok": True, "detail": ", ".join(f"{n} {(Path(folder) / n).stat().st_size} bytes" for n in programs)}

def matching_run(root: Path, workflow: str = "find-binaries", crate: str = CRATE) -> str:
    """The newest find-binaries run built from this checkout's sources that succeeded or still goes, or "": nobody has to look
    up its number. A run of a commit this checkout does not have is passed over (git cannot compare it).
    When gh itself fails (not signed in, no network) the answer is "!" and gh's own words: that is not "no run"."""
    seen = fkproc.run(["gh", "run", "list", "--workflow", f"{workflow}.yml", "--limit", "50", "--json",
                       "databaseId,headSha,status,conclusion"], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if seen.returncode != 0:
        return "!" + ((seen.stderr or seen.stdout or "").strip().splitlines() or ["gh failed"])[0][:200]
    runs = [r for r in (json.loads(seen.stdout) if seen.returncode == 0 else [])
            if r["status"] != "completed" or r["conclusion"] == "success"]
    trees = fkproc.run(["git", "cat-file", "--batch-check"], cwd=root, capture_output=True, text=True, encoding="utf-8",
                       input="".join(f"{sha}:{crate}\n" for sha in ["HEAD", *(r["headSha"] for r in runs)])).stdout.splitlines()
    same = [str(r["databaseId"]) for r, tree in zip(runs, trees[1:]) if tree == trees[0] and " tree " in tree]
    return same[0] if same else ""

def _finished_run(run: str, root: Path) -> tuple[dict | None, str]:
    """-> (what GitHub says about the run once it has ended, "") or (None, why not)."""
    view = ["gh", "run", "view", run, "--json", "status,conclusion,headSha,workflowName,url"]
    ask = {"cwd": root, "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    seen = fkproc.run(view, **ask, timeout=120)  # waiter: one question to GitHub
    if seen.returncode == 0 and json.loads(seen.stdout)["status"] != "completed":
        try:
            fkproc.run(["gh", "run", "watch", run], **ask, timeout=3600)  # waiter: the run on GitHub goes on
        except subprocess.TimeoutExpired:
            return None, f"run {run} still works on GitHub after an hour: run this again, it goes on waiting"
        seen = fkproc.run(view, **ask, timeout=120)  # waiter: one question to GitHub
    return (json.loads(seen.stdout), "") if seen.returncode == 0 else (None, seen.stderr.strip()[-300:])


def fetch(ctx=None, run: str = "", src: str = "", workflow: str = "find-binaries", crate: str = CRATE,
          programs: tuple = PROGRAMS, folder_name: str = "find_bin") -> dict:
    """Emerge stage: take the programs of one successful find-binaries run whose sources are this checkout's.
    Without a run it finds that run itself. A run that is still going is waited for first."""
    root = Path(src or ROOT)
    run = run or matching_run(root, workflow, crate)
    if run.startswith("!"):
        return {"ok": False, "detail": f"GitHub could not be asked for the {workflow} runs (gh said: {run[1:]}); "
                                       "run this where gh is signed in (gh auth status)"}
    if not run.isdigit():
        return {"ok": False, "detail": f"no {workflow} run was built from these sources: push the branch (the run starts "
                                       "by itself), then run this again"}
    about, why = _finished_run(run, root)
    if not about:
        return {"ok": False, "detail": why}
    if about["workflowName"] != workflow or about["conclusion"] != "success":
        return {"ok": False, "detail": f"not a successful {workflow} run: {about['url']}"}
    same = fkproc.run(["git", "diff", "--quiet", about["headSha"], "--", crate], cwd=root, timeout=60)  # waiter: a local git diff the caller waits for
    if same.returncode != 0:
        return {"ok": False, "detail": f"that run was built from other sources than these ({about['headSha'][:10]})"}
    with tempfile.TemporaryDirectory(prefix="find-bin-") as download:
        got = fkproc.run(["gh", "run", "download", run, "--dir", download], cwd=root, capture_output=True, text=True,
                         encoding="utf-8", timeout=600)
        if got.returncode != 0:
            return {"ok": False, "detail": got.stderr.strip()[-300:]}
        return store(Path(download), root / "fieldkit" / "desk" / folder_name, root, about["url"], crate, programs)
