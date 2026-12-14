"""Debian kernel build: the pieces, as tested functions, plus pipeline stages.

Imported from the owner's debian-kernel project (kernel_build_namer.py,
kernel_config_injector.py, the CI workflow) and made reusable:

- localversion(): the 64-character uname guard. Debian and uname cap the
  release string at 64; the running kernel was once 63/64. Tags are dropped
  from the end, never the brand prefix or the timestamp.
- apply_fragment() / verify_fragment(): set CONFIG_ options, then prove they
  survived `make olddefconfig`. CI once built a different kernel from every
  local build because the injector was skipped; olddefconfig also silently
  drops options whose dependencies are off. Verify the artefact.
- fragment_from_injector(): read MANDATORY_FLAGS out of an existing
  kernel_config_injector.py with the ast module (never executing it), so the
  audited change-set is imported, not retyped.
- sha256 check of the tarball against kernel.org's sha256sums.asc.
- Pipeline stages (deps, fetch, extract, patch, config, build, collect) for
  build/pipelines/debian-kernel.yaml. Stages that need Debian say so; on
  Windows the pipeline can still be planned and dry-run.

The change-set itself (which options) is the project's data, not Fieldkit's.
"""
import ast
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
from fieldkit import proc as fkproc
import tarfile
import urllib.request
from pathlib import Path

from ..core import settings

UNAME_LIMIT = 64
DEFAULT_PREFIX = ("unleashed", "gorilla")
# Build-Depends of `make bindeb-pkg` on current kernels, plus what the owner's
# CI needed in practice (libdw-dev was missing and failed every run).
BUILD_DEPS = ["build-essential", "bc", "bison", "flex", "libssl-dev", "libelf-dev", "libdw-dev",
              "libncurses-dev", "dwarves", "cpio", "rsync", "kmod", "dpkg-dev", "debhelper",
              "python3", "zstd", "libzstd-dev", "xz-utils", "curl",
              "rpm"]          # rpmbuild, for the RPM packages made from the same build (stage_rpm, 2026-10-10)


# -- naming ------------------------------------------------------------------
def slug(s):
    s = s.lower().replace("_", "-").replace(" ", "-")
    s = re.sub(r"[^a-z0-9.-]", "", s)
    return re.sub(r"-{2,}", "-", s).strip("-")


def localversion(base, tags, prefix=DEFAULT_PREFIX, year_digits=2, now=None, limit=UNAME_LIMIT):
    """-> {'localversion', 'uname', 'length', 'dropped'}; raises ValueError if nothing fits."""
    now = now or datetime.datetime.now()
    ts = now.strftime("%y.%m.%d--%H.%M" if year_digits == 2 else "%Y.%m.%d--%H.%M")
    base = slug(base)
    tags = [slug(t) for t in tags if slug(t) and slug(t) != base]
    pre = [t for t in tags if t in prefix] or list(prefix)
    feats = [t for t in tags if t not in prefix]
    dropped = []

    def assemble(fs):
        return "-" + ".".join(pre) + (("-" + "-".join(fs)) if fs else "") + "-" + ts

    lv = assemble(feats)
    while len(base) + len(lv) > limit and feats:
        dropped.append(feats.pop())
        lv = assemble(feats)
    if len(base) + len(lv) > limit:
        raise ValueError(f"cannot fit prefix+timestamp in {limit} chars ({len(base) + len(lv)})")
    return {"localversion": lv, "uname": base + lv, "length": len(base) + len(lv), "dropped": dropped}


# -- config fragments ----------------------------------------------------------
def _line(flag, value):
    return f"# {flag} is not set\n" if value == "n" else f"{flag}={value}\n"


def load_fragment(path):
    """A fragment is YAML/JSON {flags: {CONFIG_X: y|n|m|"str"|123}} or a .config-style file."""
    path = Path(path)
    if path.suffix.lower() in (".yaml", ".yml", ".json"):
        data = settings.read_file(path) or {}
        flags = data.get("flags", data)
    else:
        flags = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^(CONFIG_\w+)=(.*)$", line.strip())
            n = re.match(r"^# (CONFIG_\w+) is not set$", line.strip())
            if m:
                flags[m.group(1)] = m.group(2)
            elif n:
                flags[n.group(1)] = "n"
    bad = [k for k in flags if not re.fullmatch(r"CONFIG_[A-Za-z0-9_]+", str(k))]   # e.g. CONFIG_DVB_STV090x
    if bad:
        raise ValueError(f"{path}: not CONFIG_ symbols: {bad[:5]}")
    return {k: (v if isinstance(v, str) else ("y" if v is True else "n" if v is False else str(v)))
            for k, v in flags.items()}


def fragment_from_injector(py_path):
    """Extract MANDATORY_FLAGS from a kernel_config_injector.py without running it."""
    tree = ast.parse(Path(py_path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "MANDATORY_FLAGS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError(f"{py_path}: no MANDATORY_FLAGS assignment found")


def apply_fragment(config_path, flags):
    """Set every flag in a .config. Idempotent. -> {'changed', 'added', 'total'}."""
    config_path = Path(config_path)
    if not config_path.is_file():
        raise FileNotFoundError(f"{config_path}: configure the tree first (no .config)")
    changed, added, out, seen = [], [], [], set()
    for line in config_path.read_text(encoding="utf-8").splitlines(keepends=True):
        m = re.match(r"^(?:# )?(CONFIG_\w+)(?:=| is not set)", line)
        flag = m.group(1) if m else None
        if flag in flags:
            new = _line(flag, flags[flag])
            if new != line:
                changed.append(flag)
            out.append(new)
            seen.add(flag)
        else:
            out.append(line)
    for flag, value in flags.items():
        if flag not in seen:
            out.append(_line(flag, value))
            added.append(flag)
    config_path.write_text("".join(out), encoding="utf-8")
    return {"changed": changed, "added": added, "total": len(flags)}


def verify_fragment(config_path, flags):
    """After olddefconfig: which requested flags did not survive? -> list of (flag, wanted, got)."""
    have = {}
    for line in Path(config_path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(CONFIG_\w+)=(.*)$", line)
        n = re.match(r"^# (CONFIG_\w+) is not set$", line)
        if m:
            have[m.group(1)] = m.group(2)
        elif n:
            have[n.group(1)] = "n"
    missing = []
    for flag, want in flags.items():
        got = have.get(flag, "n")          # absent = not set
        if got != want:
            missing.append((flag, want, got))
    return missing


# -- source ----------------------------------------------------------------------
def tarball_url(version):
    major = version.split(".")[0]
    return f"https://cdn.kernel.org/pub/linux/kernel/v{major}.x/linux-{version}.tar.xz"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sha256(sums_text, filename):
    for line in sums_text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == filename and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            return parts[0]
    return None


# -- pipeline stages (called by the engine with a Context) ----------------------
def _v(ctx, key):
    return ctx.vars[key]


def stage_deps(ctx, packages=None):
    packages = packages or BUILD_DEPS
    if not shutil.which("dpkg-query"):
        return {"ok": False, "detail": "dpkg-query not found: this stage needs Debian/Ubuntu"}
    missing = []
    for p in packages:
        r = fkproc.run(["dpkg-query", "-W", "-f=${Status}", p], capture_output=True, text=True)
        if "install ok installed" not in r.stdout:
            missing.append(p)
    return {"ok": not missing, "missing": missing,
            "detail": ("all present" if not missing else "sudo apt-get install -y " + " ".join(missing))}


PROVENANCE = "linux-{version}.provenance.json"


def _provenance(work, version, data):
    p = Path(work) / PROVENANCE.format(version=version)
    p.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return p


def provenance(work, version):
    """Where the source of `version` came from, as fetch recorded it, or None."""
    p = Path(work) / PROVENANCE.format(version=version)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def _from_vault(version, work, vault_base=None):
    """The tarball from the Fieldkit vault (a pristine copy, read-only, its sha256 checked against kernel.org's when it
    was stored) -> a stage result, or None when the vault has no copy of this version. A copy that no longer matches
    its record is a refusal, never a fallback: someone changed the pristine (2026-10-10, the maintainer's rule: the
    vault "never gets touched")."""
    from ..buildh import vault
    try:
        check = vault.verify("kernel", version, vault_base)
    except (FileNotFoundError, ValueError, KeyError, OSError):
        return None
    if not check["intact"]:
        return {"ok": False, "detail": f"the vault copy of linux-{version} is damaged, refusing it: "
                                       f"{'; '.join(check['problems'])[:200]}. Restore it from kernel.org: "
                                       f"fieldkit build-harness vault fetch kernel"}
    meta = json.loads((Path(check["vault"]) / "vault.json").read_text(encoding="utf-8"))
    src = Path(check["vault"]) / meta["file"]
    dest = Path(work) / f"linux-{version}.tar.xz"
    if not dest.is_file() or sha256_file(dest) != meta["sha256"]:
        shutil.copyfile(src, dest)
        os.chmod(dest, 0o644)                    # the vault's copy is read-only; the working copy need not be
    _provenance(work, version, {"source": "vault", "vault": str(check["vault"]), "sha256": meta["sha256"],
                                "url": meta.get("tarball")})
    return {"ok": True, "detail": f"linux-{version}.tar.xz from the vault, sha256 {meta['sha256'][:16]}... "
                                  f"(checked against kernel.org's when it was stored, and again now)",
            "sha256": meta["sha256"]}


def stage_fetch(ctx, mirror="", opener=None, vault_base=None):
    """The pristine source: the vault's copy when it has one (see _from_vault); else kernel.org's tarball checked
    against kernel.org's sha256sums.asc, or, ONLY when asked with
    --var mirror=<git URL> because kernel.org cannot be reached, the release tag from a git mirror.

    2026-10-10: the cloud machine that migrated 7.2.9 could not reach kernel.org; the source came from the git mirror
    github.com/gregkh/linux by hand. This makes that path a step: the mirror is never used silently, the tag's commit
    is recorded in linux-<version>.provenance.json with "sha256": "not verified", and the stage says so. A later run
    that can reach kernel.org verifies the tarball and overwrites the record. The signature on sha256sums.asc is not
    checked (no keyring is assumed); the checksum list is fetched over HTTPS from kernel.org."""
    version, work = _v(ctx, "version"), Path(_v(ctx, "workdir"))
    work.mkdir(parents=True, exist_ok=True)
    from_vault = _from_vault(version, work, vault_base)          # the vault first: pristine, nothing downloaded
    if from_vault is not None:
        return from_vault
    name = f"linux-{version}.tar.xz"
    dest = work / name
    url = tarball_url(version)
    sums_url = url.rsplit("/", 1)[0] + "/sha256sums.asc"
    opener = opener or (lambda u: urllib.request.urlopen(u, timeout=60))
    try:
        sums = opener(sums_url).read().decode("utf-8", "replace")
        if not dest.is_file():
            with opener(url) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f)
    except OSError as e:                                   # URLError, HTTPError, a proxy's 403: kernel.org unreachable
        if not mirror:
            return {"ok": False, "detail": f"kernel.org unreachable ({str(e)[:120]}). Allow cdn.kernel.org, or take the "
                                           f"release tag from a git mirror: --var mirror=https://github.com/gregkh/linux "
                                           f"(the sha256 then stays unverified until kernel.org is reachable)"}
        return _fetch_mirror(ctx, mirror, version, work, f"kernel.org unreachable: {str(e)[:120]}")
    want = expected_sha256(sums, name)
    got = sha256_file(dest)
    if want is None:
        return {"ok": False, "detail": f"{name} not listed in {sums_url}"}
    if want != got:
        dest.rename(dest.with_suffix(".xz.bad"))
        return {"ok": False, "detail": f"sha256 mismatch: expected {want}, got {got}; file moved aside"}
    _provenance(work, version, {"source": "kernel.org", "url": url, "sha256": got, "sums": sums_url})
    return {"ok": True, "detail": f"{name} sha256 verified", "sha256": got}


def _fetch_mirror(ctx, mirror, version, work, why):
    """git fetch --depth 1 <mirror> tag v<version>; git archive into <workdir>/linux-<version>."""
    repo, tag, src = work / "mirror.git", f"v{version}", work / f"linux-{version}"
    git = lambda *a: fkproc.run(["git", "-c", "core.autocrlf=false", *a], capture_output=True, text=True)
    if not (repo / "HEAD").is_file():
        r = git("init", "-q", "--bare", str(repo))
        if r.returncode:
            return {"ok": False, "detail": f"git init failed: {r.stderr.strip()[:200]}"}
    r = git("-C", str(repo), "fetch", "-q", "--depth", "1", mirror, f"refs/tags/{tag}:refs/tags/{tag}")
    if r.returncode:
        return {"ok": False, "detail": f"{why}; the mirror has no tag {tag} or cannot be reached: {r.stderr.strip()[:200]}"}
    commit = git("-C", str(repo), "rev-parse", f"{tag}^{{commit}}").stdout.strip()
    if not (src / "Makefile").is_file():
        src.mkdir(parents=True, exist_ok=True)
        arc = fkproc.run(["git", "-C", str(repo), "archive", tag], capture_output=True)
        if arc.returncode:
            return {"ok": False, "detail": f"git archive {tag} failed: {arc.stderr.decode('utf-8', 'replace')[:200]}"}
        import io
        with tarfile.open(fileobj=io.BytesIO(arc.stdout)) as t:
            t.extractall(src, filter="data")
    _provenance(work, version, {"source": "git mirror", "mirror": mirror, "tag": tag, "commit": commit,
                                "sha256": "not verified", "why": why})
    return {"ok": (src / "Makefile").is_file(), "unverified": True, "commit": commit,
            "detail": f"UNVERIFIED: {tag} ({commit[:12]}) from {mirror}; {why}. The kernel.org sha256 is not checked "
                      f"until a run can reach kernel.org"}


def verify_fetch(ctx):
    """fetch is done when the source is there AND its provenance is recorded (a kernel.org tarball, or a mirror tag
    that says it is unverified)."""
    version, work = _v(ctx, "version"), Path(_v(ctx, "workdir"))
    pv = provenance(work, version)
    if not pv:
        return {"ok": False, "detail": "no provenance record: run the fetch stage"}
    if pv["source"] in ("kernel.org", "vault"):
        ok = (work / f"linux-{version}.tar.xz").is_file()
        return {"ok": ok, "detail": f"{pv['source']} tarball, sha256 {pv['sha256'][:16]}..."}
    ok = (work / f"linux-{version}" / "Makefile").is_file()
    return {"ok": ok, "detail": f"git mirror {pv['tag']} ({pv['commit'][:12]}), sha256 NOT verified"}


def stage_extract(ctx):
    version, work = _v(ctx, "version"), Path(_v(ctx, "workdir"))
    src = work / f"linux-{version}"
    if (src / "Makefile").is_file():
        pv = provenance(work, version) or {}
        return {"ok": True, "detail": "already extracted" + (" (from the git mirror, sha256 not verified)"
                                                             if pv.get("source") == "git mirror" else "")}
    with tarfile.open(work / f"linux-{version}.tar.xz") as t:
        t.extractall(work, filter="data")
    return {"ok": (src / "Makefile").is_file(), "detail": str(src)}


def stage_config(ctx, base_config=None, fragment=None, injector=None):
    src = Path(_v(ctx, "src"))
    if base_config:
        shutil.copyfile(base_config, src / ".config")
    elif not (src / ".config").is_file():
        return {"ok": False, "detail": "no base_config given and no .config in the tree"}
    flags = {}
    if fragment:
        flags.update(load_fragment(fragment))
    if injector:
        flags.update(fragment_from_injector(injector))
    applied = apply_fragment(src / ".config", flags)
    # olddefconfig makes the host tools (fixdep, conf) that linux-headers ships. They must be built with the build's
    # HOSTCFLAGS (-ffile-prefix-map): made without, fixdep carried the build folder and the repro stage's second
    # build, which makes it afresh in another folder, differed (debian-kernel run 49231446241, G15.6).
    r = ctx.runner.run(["make", "-C", str(src), "olddefconfig"], env=build_env(src), name="olddefconfig")
    if not r.ok:
        return {"ok": False, "detail": "olddefconfig failed", "log": r.log}
    missing = verify_fragment(src / ".config", flags)
    return {"ok": not missing, "applied": applied, "log": r.log,
            "missing_after_olddefconfig": missing[:50],
            "detail": ("config change-set verified" if not missing else
                       f"{len(missing)} option(s) missing after olddefconfig: config change-set not present")}


def verify_patched(ctx):
    """After the patches stage: every file the project's registry names is, in the tree, byte for byte the project's
    shipped copy (2026-10-10: the stage had no check and ran "unverified")."""
    from . import kmigrate
    src, project = Path(_v(ctx, "src")), Path(_v(ctx, "project"))
    regs = kmigrate.registry(project)
    differ = [name for name, dest in regs
              if not (src / dest).is_file() or (src / dest).read_bytes() != (project / name).read_bytes()]
    return {"ok": bool(regs) and not differ,
            "detail": f"{len(regs) - len(differ)}/{len(regs)} registry files in the tree are the shipped copies"
                      + (f"; differ: {differ[:5]}" if differ else "")}


def verify_config(ctx, fragment=None, injector=None):
    flags = {}
    if fragment:
        flags.update(load_fragment(fragment))
    if injector:
        flags.update(fragment_from_injector(injector))
    missing = verify_fragment(Path(_v(ctx, "src")) / ".config", flags)
    return {"ok": not missing, "detail": f"{len(flags) - len(missing)}/{len(flags)} options as requested"}


BUILD_STAMP = ".fieldkit-build.json"


DATE_SHIM = """#!/bin/sh
# fieldkit (kernel.build_env): `date` at the build's SOURCE_DATE_EPOCH, in UTC and the C locale, so the packagers'
# changelog dates (mkdebian's `date -R`, mkspec's `date +...`) are the same in every build of one tree. A date the
# caller names itself (-d, -r, -s) is left alone.
case " $* " in *" -d"*|*" --date"*|*" -r"*|*" --reference"*|*" -s"*|*" --set"*) exec {real} "$@";; esac
if [ -n "$SOURCE_DATE_EPOCH" ]; then TZ=UTC LC_ALL=C exec {real} -d "@$SOURCE_DATE_EPOCH" "$@"; fi
exec {real} "$@"
"""


def _date_shim():
    """A folder holding the `date` shim, for the front of PATH; None where there is no POSIX `date`."""
    import tempfile
    real = shutil.which("date")
    if os.name == "nt" or not real or Path(real).name != "date":
        return None
    if Path(real).parent.name.startswith("fieldkit-date-shim"):
        return Path(real).parent
    d = Path(tempfile.gettempdir()) / f"fieldkit-date-shim-{hashlib.sha256(real.encode()).hexdigest()[:8]}"
    d.mkdir(exist_ok=True)
    f = d / "date"
    body = DATE_SHIM.replace("{real}", real)
    if not f.is_file() or f.read_text(encoding="utf-8") != body:
        f.write_text(body, encoding="utf-8")
        f.chmod(0o755)
    return d


def source_date(src):
    """The source's own date: the top Makefile's time, kept from the kernel.org tarball. Everything the build makes,
    and every file a patch changed, is newer; dpkg-deb clamps those to this, so both builds pack the same times."""
    mk = Path(src, "Makefile")
    return int(mk.stat().st_mtime) if mk.is_file() else None


def build_env(src, kcflags="-O3 -pipe", now=None):
    """The environment every packaging of one build uses. The kernel stamps its build number, time, user and host
    into the image; left to make, the .deb and the .rpm of the same tree differed in 69 bytes (#1 vs #2 and two
    times, 2026-10-10) and the image carried the build machine's user and host name. Fixed once per build, in
    <src>/.fieldkit-build.json, and read back by every later stage.

    2026-10-11, the reproduction proof (stage_repro): a second build from a clean copy elsewhere gave the same kernel
    and modules but packages that differed in three places, each fixed here. The changelog date (`date -R`): `date`
    answers SOURCE_DATE_EPOCH. Host tools made before the build (fixdep, by the config stage) kept their own file
    times: SOURCE_DATE_EPOCH is the source's date, older than anything built, so dpkg-deb clamps every built file to
    it. objtool, shipped in linux-headers, carried the build folder in its debug information: host tools are built
    with -ffile-prefix-map=<tree>=. (GCC leaves that option out of what it records)."""
    stamp = Path(src) / BUILD_STAMP
    if stamp.is_file():
        fixed = json.loads(stamp.read_text(encoding="utf-8"))
    else:
        when = (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%a %b %d %H:%M:%S UTC %Y")
        fixed = {"KBUILD_BUILD_TIMESTAMP": when, "KBUILD_BUILD_VERSION": "1",
                 "KBUILD_BUILD_USER": "gorilla", "KBUILD_BUILD_HOST": "fieldkit"}
        if source_date(src):
            fixed["SOURCE_DATE_EPOCH"] = str(source_date(src))
        stamp.write_text(json.dumps(fixed, indent=1), encoding="utf-8")
    if "SOURCE_DATE_EPOCH" not in fixed:            # a stamp from before 2026-10-11, or no Makefile: the stamp's time
        fixed["SOURCE_DATE_EPOCH"] = str(source_date(src) or int(datetime.datetime.strptime(
            fixed["KBUILD_BUILD_TIMESTAMP"], "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=datetime.timezone.utc).timestamp()))
    # Nothing of the person or machine that builds goes into the packages (2026-10-10: the RPM's changelog carried the
    # builder's git user.name and e-mail, and its build host the machine's hostname; the .deb's maintainer comes from
    # DEBEMAIL when the person has it set). The packagers read these; each is pinned to the build's stamp.
    ident = f"{fixed['KBUILD_BUILD_USER']}@{fixed['KBUILD_BUILD_HOST']}"
    env = {**fixed, "KCFLAGS": kcflags,
           "HOSTCFLAGS": (os.environ.get("HOSTCFLAGS", "") + f" -ffile-prefix-map={Path(src).resolve()}=.").strip(),
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",          # mkspec asks git for user.name/email
           "DEBEMAIL": ident, "DEBFULLNAME": fixed["KBUILD_BUILD_USER"], "EMAIL": ident, "NAME": fixed["KBUILD_BUILD_USER"],
           "RPMOPTS": f"--define '_buildhost {fixed['KBUILD_BUILD_HOST']}'"}
    shim = _date_shim()
    if shim:
        env["PATH"] = str(shim) + os.pathsep + os.environ.get("PATH", "")
    return env


def _ccache_make_args(which=None):
    """Return kernel `make` compiler-cache overrides (`CC`/`HOSTCC`) when ccache or sccache is installed."""
    w = which or shutil.which
    for tool in ("ccache", "sccache"):
        if w(tool):
            return [f"CC={tool} gcc", f"HOSTCC={tool} gcc"]
    return []


def stage_build(ctx, tags=("gorilla",), jobs=None, kcflags="-O3 -pipe"):
    src, version = Path(_v(ctx, "src")), _v(ctx, "version")
    name = localversion(version, list(tags))
    (src / BUILD_STAMP).unlink(missing_ok=True)                  # a new build gets a new stamp
    cmd = ["make", "-C", str(src), f"LOCALVERSION={name['localversion']}", f"-j{jobs or ctx.host['cpus']}",
           *_ccache_make_args(), "bindeb-pkg", f"KDEB_PKGVERSION={version}"]
    r = ctx.runner.run(cmd, env=build_env(src, kcflags), name="bindeb-pkg")
    return {"ok": r.ok, "uname": name["uname"], "log": r.log, "detail": f"uname {name['uname']} ({name['length']}/64)"}


def stage_rpm(ctx, jobs=None, kcflags="-O3 -pipe"):
    """RPM packages of the kernel the build stage just compiled (2026-10-10: "a final binary nicely packaged for
    debian, rpm and all that"). The release string is read from the built tree, never made again: a second
    localversion() call carries a new timestamp, and make would rebuild everything under another name. The stage
    passes only when the RPMs carry exactly the release of the .deb packages."""
    src, version = Path(_v(ctx, "src")), _v(ctx, "version")
    if not shutil.which("rpmbuild"):
        return {"ok": False, "detail": "rpmbuild not found: sudo apt-get install -y rpm (Debian/Ubuntu), "
                                       "or dnf install rpm-build (Fedora)"}
    rel_file = src / "include" / "config" / "kernel.release"
    if not rel_file.is_file():
        return {"ok": False, "detail": f"no {rel_file}: run the build stage first"}
    release = rel_file.read_text(encoding="utf-8").strip()
    if not release.startswith(version):
        return {"ok": False, "detail": f"the built tree is {release}, not {version}"}
    cmd = ["make", "-C", str(src), f"LOCALVERSION={release[len(version):]}", f"-j{jobs or ctx.host['cpus']}",
           *_ccache_make_args(), "binrpm-pkg"]
    env = build_env(src, kcflags)
    # binrpm-pkg re-links with KBUILD_BUILD_VERSION = .version + 1 (scripts/build-version), overriding the build's
    # own number: set the counter so the RPM's kernel carries the .deb's number (2026-10-10: #1 vs #3)
    (src / ".version").write_text(f"{int(env['KBUILD_BUILD_VERSION']) - 1}\n", encoding="ascii")
    r = ctx.runner.run(cmd, env=env, name="binrpm-pkg")   # the build's own stamp: the same image as the .deb
    after = rel_file.read_text(encoding="utf-8").strip()
    rpms = sorted(p.name for p in (src / "rpmbuild" / "RPMS").rglob("*.rpm"))
    kernel_rpms = [n for n in rpms if n.startswith("kernel-") and release.replace("-", "_") in n]
    ok = r.ok and after == release and bool(kernel_rpms)
    return {"ok": ok, "rpms": rpms, "log": r.log, "release": after,
            "detail": (f"{len(rpms)} RPM(s) for {release}" if ok else
                       f"binrpm-pkg {'failed' if not r.ok else 'made no kernel RPM for ' + release}"
                       + (f"; the release changed to {after}" if after != release else ""))}


# Left out of the copy to save the disk: what the build made (mrproper removes the rest). None of these patterns
# matches a file of the kernel source; a name like 'debian' or 'vmlinux' does, below the top (scripts/package/debian,
# arch/x86/kernel/vmlinux.lds.S), so those are skipped at the top of the tree only.
REPRO_SKIP = ("*.o", "*.ko", "*.a", ".*.cmd", ".tmp_*", "*.mod.c", "*.order", "*.symvers")
REPRO_SKIP_TOP = {"debian", "rpmbuild", ".git", "vmlinux", "vmlinux.a", "vmlinux.o", "System.map"}


def _repro_ignore(top):
    pat = shutil.ignore_patterns(*REPRO_SKIP)

    def ignore(d, names):
        out = set(pat(d, names))
        if Path(d) == Path(top):
            out |= {n for n in names if n in REPRO_SKIP_TOP}
        return out
    return ignore


def _debs(folder, release):
    return {p.name: p for p in Path(folder).glob("*.deb") if release in p.name}


def stage_repro(ctx, jobs=None, kcflags="-O3 -pipe"):
    """The binary proven, not only the source (2026-10-11): the packages built AGAIN from a clean copy of the same
    patched, configured tree, in another folder, another time zone and locale, and compared byte for byte with the
    build's. The copy gets the first build's .config, its stamp (time, user, host, number) and its release name, and
    nothing else: `make mrproper` removes every file the first build made. Identical, or the report names the
    package, the file inside it and the cause (fieldkit/build/repro.py). The RPMs are not built again: the rpm stage
    already holds them to the .deb's kernel."""
    from . import repro
    src, version, work = Path(_v(ctx, "src")), _v(ctx, "version"), Path(_v(ctx, "workdir"))
    rel_file, stamp, config = src / "include" / "config" / "kernel.release", src / BUILD_STAMP, src / ".config"
    if not (rel_file.is_file() and stamp.is_file() and config.is_file()):
        return {"ok": False, "detail": f"no finished build in {src}: run the build stage first"}
    release = rel_file.read_text(encoding="utf-8").strip()
    first = {**_debs(work, release), **_debs(_v(ctx, "output"), release)} if ctx.vars.get("output") else \
        _debs(work, release)
    if not first:
        return {"ok": False, "detail": f"no .deb packages of {release} in {work} or the output folder"}
    base = work / "repro"
    if base.exists():
        shutil.rmtree(base)                    # only ever this stage's own earlier copy
    other = base / f"again-linux-{version}"
    base.mkdir(parents=True)
    shutil.copytree(src, other, symlinks=True, ignore=_repro_ignore(src))
    r = ctx.runner.run(["make", "-C", str(other), "mrproper"], name="repro-mrproper")
    if not r.ok:
        return {"ok": False, "detail": "make mrproper failed in the copy", "log": r.log}
    shutil.copy2(config, other / ".config")
    shutil.copy2(stamp, other / BUILD_STAMP)
    env = {**build_env(other, kcflags), "TZ": "Pacific/Kiritimati", "LC_ALL": "C", "LANG": "C"}
    cmd = ["make", "-C", str(other), f"LOCALVERSION={release[len(version):]}", f"-j{jobs or ctx.host['cpus']}",
           "bindeb-pkg", f"KDEB_PKGVERSION={version}"]
    r = ctx.runner.run(cmd, env=env, name="repro-bindeb-pkg")
    again = (other / "include" / "config" / "kernel.release")
    if not r.ok or not again.is_file() or again.read_text(encoding="utf-8").strip() != release:
        return {"ok": False, "log": r.log, "kept": str(base),
                "detail": "the second build failed" if not r.ok else "the second build made another release name"}
    second = _debs(base, release)
    results, findings = [], []
    for name in sorted(set(first) | set(second)):
        a, b = first.get(name), second.get(name)
        if not a or not b:
            results.append({"package": name, "identical": False, "why": "made by only one of the two builds"})
            continue
        sa, sb = repro.sha256(a), repro.sha256(b)
        results.append({"package": name, "sha256": sa, "second_sha256": sb, "identical": sa == sb})
        if sa != sb:
            findings += [f for d in repro.compare(a, b, roots=[src, other])["differ"] for f in d["findings"]]
    ok = bool(results) and all(x["identical"] for x in results)
    if ok:
        shutil.rmtree(base, ignore_errors=True)
    data = {"ok": ok, "release": release, "results": results, "findings": findings[:30],
            "kept": None if ok else str(base), "second_build": str(other),
            "detail": (f"reproduced: {len(results)} package(s) of {release}, byte for byte identical when built again "
                       "from a clean copy elsewhere" if ok else
                       f"NOT reproduced: {sum(not x['identical'] for x in results)} of {len(results)} package(s) "
                       "differ; " + "; ".join(f"{f['where']}: {f['what']}" for f in findings[:3])
                       + f" (second build kept in {base})")}
    (work / "repro.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def verify_repro(ctx):
    from . import repro
    work = Path(_v(ctx, "workdir"))
    try:
        data = json.loads((work / "repro.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "detail": "not reproduced yet"}
    for x in data.get("results", []):
        for folder in (work, Path(ctx.vars.get("output") or work)):
            p = folder / x["package"]
            if p.is_file() and x.get("sha256") and repro.sha256(p) != x["sha256"]:
                return {"ok": False, "detail": f"{x['package']} changed since it was reproduced"}
    return {"ok": bool(data.get("ok")), "detail": data.get("detail", "")}


def stage_collect(ctx):
    work, out = Path(_v(ctx, "workdir")), Path(_v(ctx, "output"))
    out.mkdir(parents=True, exist_ok=True)
    moved = []
    for p in work.glob("*.deb"):
        shutil.move(str(p), out / p.name)
        moved.append(p.name)
    for p in (Path(_v(ctx, "src")) / "rpmbuild" / "RPMS").rglob("*.rpm"):
        shutil.move(str(p), out / p.name)
        moved.append(p.name)
    images = [p.name for p in out.glob("linux-image*.deb")]           # what is in the output, not only this run's move
    return {"ok": bool(images), "moved": moved, "rpms": sorted(p.name for p in out.glob("*.rpm")),
            "detail": f"{len(moved)} package(s); install only linux-image and linux-headers, never linux-libc-dev"}
