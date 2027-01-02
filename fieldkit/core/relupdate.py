# Version: 1.0.0 · updated 26-12-13-15-00
"""fk update for a Fieldkit that came from a release, not from git (P59, owner order 2026-12-13).

Until now `fk update` was `fieldkit sync --apply`, which moves a git checkout. A person who set Fieldkit up with
install.sh / install.ps1 (a folder with no .git) never got a fix. This module is the missing path; `sync.run` calls
`row()` for such a folder, so the one short command works for both kinds, on Windows and Linux.

    fk update                      newest release into this folder (the folder `fieldkit` runs from)
    python -m fieldkit.core.relupdate undo FOLDER BACKUP    what `fk undo` runs: put the files back

Door statement (every channel is a door). The channel is GitHub (Microsoft, US jurisdiction). The machine asks it
for ONE thing: the newest release of the repository named in release_update.yaml, and downloads two files of that
release: fieldkit-vX.zip and SHA256SUMS-vX.txt. Nothing about the person or the machine is sent (a plain GET with a
generic client name, no token, no identifier). What is let through, in order, each step refusing and changing nothing:
  1. the release is NEWER than the folder (never an older one, never a replay);
  2. both files come from an allowed GitHub host over https;
  3. the zip's SHA-256 equals its line in SHA256SUMS (a tampered or damaged download stops here);
  4. the zip is Fieldkit's: one top folder, no entry outside it, fieldkit/core/doctor.py in it, and the version
     inside equals the release's;
  5. only then are files written, and each file that is replaced or dropped is MOVED to <folder>/.update-backup/,
     never deleted; the person's own folders (.venv, state, local, INSTALLED.txt) are never touched;
  6. afterwards the new version must load from the folder, else everything is put back and the update says FAILED.
Residual: GitHub could serve a forged zip AND a forged sums file together; signed releases checked against a key kept
off GitHub would close that and are not set up (the same residual as fieldkit sync).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse


from fieldkit import proc as fkproc
from fieldkit.core import nowindow
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).with_name("release_update.yaml")
MAX_BYTES = 300 * 1024 * 1024
AGENT = "fieldkit-update"                      # generic: no version, no machine, no person


class Refused(RuntimeError):
    """The update stops here; nothing in the folder was changed."""


def cfg():
    return load_yaml(CONFIG.read_text(encoding="utf-8"))


def version_of(root):
    """The version a folder holds, read from its fieldkit/__init__.py without importing it."""
    try:
        text = (Path(root) / "fieldkit" / "__init__.py").read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else ""


def vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", v.split("+")[0].split("-")[0]))


def packaged(root=ROOT):
    """`root` is the folder where Python keeps ALL its packages, not a folder of Fieldkit's own (a wheel runs there)."""
    root = Path(root)
    return root.name.lower() in ("site-packages", "dist-packages") or any(root.glob("fieldkit-*.dist-info"))


def kind(root=ROOT):
    """'git' (sync moves it), 'release' (this module moves it) or '' (not a Fieldkit folder).
    2026-12-24: a wheel's root counted as a release folder. The next release would have moved every other package of that
    Python into the backup: 9,272 files counted on one computer, pip among them."""
    root = Path(root)
    if (root / ".git").exists():
        return "git"
    if packaged(root):
        return ""
    return "release" if (root / "fieldkit" / "core" / "doctor.py").is_file() else ""


def _allowed(url, hosts, local_ok):
    u = urlparse(url)
    if u.scheme == "file":
        return local_ok
    return u.scheme == "https" and (u.hostname or "") in hosts


def _get(url, hosts, local_ok, limit=MAX_BYTES):
    if not _allowed(url, hosts, local_ok):
        raise Refused(f"refused: {url} is not an https address of GitHub")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/octet-stream, application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:       # redirects stay on GitHub's own hosts (checked below)
        final = getattr(r, "geturl", lambda: url)()
        if not _allowed(final, hosts, local_ok):
            raise Refused(f"refused: the download moved to {final}")
        data = r.read(limit + 1)
    if len(data) > limit:
        raise Refused("refused: the download is larger than the limit")
    return data


def latest(env=None):
    """-> {"tag", "version", "assets": {name: url}} of the newest release. FIELDKIT_RELEASES_URL replaces the address
    (a file:// feed for tests and offline mirrors, as FIELDKIT_ZIP_URL does for the setup scripts)."""
    env = os.environ if env is None else env
    c = cfg()
    override = env.get("FIELDKIT_RELEASES_URL")
    url = override or c["api"].format(repo=c["repo"])
    try:
        row = json.loads(_get(url, c["hosts"], bool(override), limit=5_000_000))
        tag = row["tag_name"]
        assets = {a["name"]: a["browser_download_url"] for a in row.get("assets", [])}
    except Refused:
        raise
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused(f"could not read the newest release: {str(e)[:100]}") from e
    if not re.fullmatch(r"v\d+(\.\d+)*", tag):
        raise Refused(f"the newest release has an odd name: {tag[:30]!r}")
    return {"tag": tag, "version": tag[1:], "assets": assets, "local": bool(override)}


def parse_sums(text):
    out = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line.strip())
        if not m:
            raise Refused(f"SHA256SUMS: cannot read the line {line[:60]!r}")
        out[m.group(2)] = m.group(1).lower()
    return out


def verify_download(data, sums_text, name):
    """The zip's bytes against SHA256SUMS. Raises Refused on a missing line or a different hash."""
    sums = parse_sums(sums_text)
    want = sums.get(name)
    if not want:
        raise Refused(f"refused: {name} has no line in SHA256SUMS")
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise Refused(f"refused: the download does not match SHA256SUMS ({got[:12]}..., expected {want[:12]}...)")
    return got


def read_zip(path, version):
    """-> {relpath: bytes} of a Fieldkit zip (top folder removed). Raises Refused on anything that is not one."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        raise Refused(f"refused: not a readable zip ({str(e)[:60]})") from e
    files, tops = {}, set()
    with z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            parts = name.split("/")
            if name.startswith("/") or ".." in parts or (parts and re.fullmatch(r"[A-Za-z]:", parts[0])):
                raise Refused(f"refused: the zip has an entry outside its folder: {name[:60]}")
            tops.add(parts[0])
            if name.endswith("/"):
                continue
            files["/".join(parts[1:])] = z.read(info)
    if len(tops) != 1:
        raise Refused(f"refused: the zip has {len(tops)} top folders, a Fieldkit zip has one")
    if "fieldkit/core/doctor.py" not in files or "fieldkit/__init__.py" not in files:
        raise Refused("refused: the zip is not Fieldkit")
    m = re.search(rb'^__version__\s*=\s*"([^"]+)"', files["fieldkit/__init__.py"], re.M)
    if not m or m.group(1).decode() != version:
        raise Refused(f"refused: the zip holds version {m.group(1).decode() if m else '?'}, the release says {version}")
    return files


def _sha(b):
    return hashlib.sha256(b).hexdigest()


#: what a tool collection wrote down to undo a change of this computer: the person's, not the package's (an update that
#: took it left the Windows 11 typing guard without a way back: new-user test, 2 January 2027)
UNDO_OF_A_TOOL = re.compile(r"toolbox/.+/backups(/|$)")


def _kept(rel, keep):
    return rel.split("/")[0] in keep or bool(UNDO_OF_A_TOOL.match(rel))


def _old_files(root, keep):
    """The files of the folder that an update may replace: the previous update's manifest, else everything not kept."""
    out = {}
    for dirpath, dirs, names in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        dirs[:] = [d for d in dirs if d != "__pycache__" and not _kept(f"{'' if rel_dir == '.' else rel_dir + '/'}{d}", keep)]
        for n in names:
            rel = n if rel_dir == "." else f"{rel_dir}/{n}"
            if not _kept(rel, keep) and not n.endswith(".pyc"):
                out[rel] = None
    return out


def _move(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


def _python(root):
    for p in (root / ".venv" / "Scripts" / "python.exe", root / ".venv" / "bin" / "python"):
        if p.is_file():
            return str(p)
    return sys.executable


def _loads(root, version, run=fkproc.run):
    r = run([_python(root), "-c", "import fieldkit,sys;sys.stdout.write(fieldkit.__version__)"], cwd=str(root),
            capture_output=True, text=True, timeout=120)
    return r.returncode == 0 and (r.stdout or "").strip() == version


def apply(root, rel, run=fkproc.run, env=None):
    """Download, check and put the release `rel` into `root`. -> {"ok", "from", "to", "backup", "line"}.
    Raises Refused before any file is touched; a failure after that puts everything back."""
    env = os.environ if env is None else env
    root, c = Path(root), cfg()
    old, new = version_of(root), rel["version"]
    if not old or vkey(new) <= vkey(old):
        raise Refused(f"refused: {new} is not newer than {old or 'this folder'}")
    zname, sname = c["archive"].format(version=new), c["sums"].format(version=new)
    for n in (zname, sname):
        if n not in rel["assets"]:
            raise Refused(f"refused: the release {rel['tag']} has no {n}")
    data = _get(rel["assets"][zname], c["hosts"], rel["local"])
    sums = _get(rel["assets"][sname], c["hosts"], rel["local"], limit=1_000_000).decode("utf-8", "replace")
    verify_download(data, sums, zname)
    with tempfile.TemporaryDirectory(prefix="fieldkit-update-") as tmp:
        zp = Path(tmp) / zname
        zp.write_bytes(data)
        files = read_zip(zp, new)
    keep = set(c["keep"])
    files = {r: b for r, b in files.items() if not _kept(r, keep)}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = root / c["backup_dir"] / f"{old}-to-{new}-{stamp}"
    manifest_path = root / "state" / "release-manifest.json"
    try:
        known = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    before = _old_files(root, keep)
    done = {"replaced": [], "removed": [], "added": []}
    try:
        for rel_path in sorted(set(before) | set(files)):
            target = root / rel_path
            exists = target.is_file()
            if rel_path in files and exists and target.read_bytes() == files[rel_path]:
                continue
            if exists:                                          # the old file is kept, never deleted
                _move(target, bdir / rel_path)
                done["replaced" if rel_path in files else "removed"].append(rel_path)
            elif rel_path not in files:
                continue
            if rel_path in files:
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp_name = target.with_name(target.name + ".fk-new")
                tmp_name.write_bytes(files[rel_path])
                os.replace(tmp_name, target)
                if not exists:
                    done["added"].append(rel_path)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps({r: _sha(b) for r, b in files.items()}, indent=0), encoding="utf-8")
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / "index.json").write_text(json.dumps({"from": old, "to": new, "manifest_before": known, **done},
                                                    indent=1), encoding="utf-8")
        pack = set(c["packaging"])
        if (pack & (set(done["replaced"]) | set(done["added"]))) and (root / ".venv").is_dir() \
                and env.get("FIELDKIT_SKIP_PIP") != "1":
            r = run(nowindow.pip("install", "--no-deps", "-q", "-e", str(root), python=_python(root)),
                    capture_output=True, text=True, timeout=600)
            if r.returncode:
                raise Refused("setting the new copy up failed: " + (r.stderr or "").strip()[-100:])
        if not _loads(root, new, run):
            raise Refused(f"the new version {new} does not load from {root}")
    except (Refused, OSError, subprocess.SubprocessError) as e:
        _restore(root, bdir, done, known)
        raise Refused(f"FAILED and put back: {str(e)[:150]}; the folder is on {old} again") from e
    _journal(root, bdir.name, old, new)
    return {"ok": True, "from": old, "to": new, "backup": bdir.name, **{k: len(v) for k, v in done.items()},
            "line": f"Fieldkit {old} -> {new}. Undo: fk undo (the old files are in {c['backup_dir']}/{bdir.name})"}


def _restore(root, bdir, done, known):
    for rel_path in done["added"]:
        t = root / rel_path
        if t.is_file():
            _move(t, bdir / "_dropped" / rel_path)
    for rel_path in done["replaced"] + done["removed"]:
        src = bdir / rel_path
        if src.is_file():
            _move(src, root / rel_path)
    mp = root / "state" / "release-manifest.json"
    if known:
        mp.write_text(json.dumps(known), encoding="utf-8")
    elif mp.is_file():
        mp.unlink()


def undo(root, backup):
    """-> (ok, text). Put the files of BACKUP back, only when the folder is still on the version it brought."""
    root, c = Path(root), cfg()
    bdir = root / c["backup_dir"] / backup
    try:
        idx = json.loads((bdir / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, f"no backup {backup}; nothing was changed"
    here = version_of(root)
    if here != idx["to"]:
        return False, f"changed since: the folder is on {here}, not on {idx['to']}; nothing was changed"
    _restore(root, bdir, idx, idx.get("manifest_before") or {})
    return True, f"back on {idx['from']}"


def _journal(root, backup, old, new):
    """A person's own update is journaled (fk undo puts it back); the session hook's background run has no terminal."""
    try:
        if not sys.stdin.isatty():
            return
        from ..method import undo as journal
        journal.record_command("setting", f"you updated Fieldkit {old} -> {new}",
                               [sys.executable, "-m", "fieldkit.core.relupdate", "undo", str(root), backup])
    except Exception:  # noqa: BLE001 - the journal never breaks the update
        pass


def row(do_apply=False, root=ROOT, fetch=True, run=fkproc.run):
    """The sync row for a release folder, or None when `root` is not one (a git checkout is sync's own row)."""
    if kind(root) != "release":
        return None
    here = version_of(root)
    base = {"repo": str(root), "ok": True}
    if not fetch:
        return dict(base, verdict="SKIPPED", why=f"release folder on {here}; --no-fetch asked, GitHub not asked")
    try:
        rel = latest()
        if vkey(rel["version"]) <= vkey(here):
            return dict(base, verdict="LEVEL", why=f"release folder on {here}, the newest release is {rel['tag']}")
        if not do_apply:
            return dict(base, ok=False, verdict="BEHIND", why=f"release folder on {here}, {rel['tag']} is out: fk update")
        res = apply(root, rel, run=run)
        return dict(base, verdict="UPDATED", why=res["line"])
    except Refused as e:
        return dict(base, ok=False, verdict="REFUSED", why=str(e)[:200])
    except (OSError, subprocess.SubprocessError) as e:
        return dict(base, ok=False, verdict="UNKNOWN", why=f"GitHub could not be reached: {str(e)[:100]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["undo"] and len(sys.argv) == 4:
        ok, text = undo(sys.argv[2], sys.argv[3])
        print(text)
        raise SystemExit(0 if ok else 3)
    raise SystemExit("python -m fieldkit.core.relupdate undo FOLDER BACKUP (what fk undo runs after fk update)")
