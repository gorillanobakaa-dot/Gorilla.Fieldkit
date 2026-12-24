"""The build loop: our gate -> the owner's preflight -> the owner's build stage under watch -> every stop recorded,
fixed when the fix is known, handed back with its signature when it is not -> package -> build-verify.

Owner's order (2026-10-01): "I do not start the compile. You start it, monitor it in real time, log, fix
automatically, and for every stop write a deterministic tool and add it to the harness." So:

  * nothing starts while our build gate fails (compile.gate), and nothing starts while the owner's preflight reports
    a blocker that is not BUILD-DEPENDENT (a check that can only pass once an objdir exists: package manifest, l10n
    resources, bundled extensions, objdir-vs-CLOBBER). Those four are the only reasons `--force` is ever passed on,
    and each one is named in the journal;
  * the owner's stage runs exactly as the owner runs it (their script, their env, their thermal governor), its
    output is streamed to a log under state/, and a heartbeat line is printed so a watcher sees progress;
  * a non-zero exit is matched against STOPS. A known stop runs its fix and the build is retried (at most RETRIES);
    an unknown stop ends the loop with the first error lines and the owner's own triage output, for a person or a
    stronger model to turn into the next entry of STOPS. The same stop never costs a second investigation.
"""
import json
import os
import re
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import task

from .ownercheck import BUILD_DEPENDENT, post_build  # noqa: E402

RETRIES = 4
SURFACE_CAP = 80       # processor cap while the only proven sensor is a surface/skin reading, not the die
HEARTBEAT_S = 300
ERROR_LINE = re.compile(r"^\s*\d*:?\d*\.?\d*\s*(?:E|ERROR|error)\b|error:|Error:|FAILED|fatal error|: error |\bError \d+\b", re.I)


def _owner_root(t):
    from .ownercheck import _owner_root
    return _owner_root(t)


def _env():
    env = dict(os.environ)
    for marker in ("CLAUDECODE", "CODEX_SANDBOX", "GEMINI_CLI", "OPENCODE"):
        env.pop(marker, None)                               # the owner's stage strips these too; mozbuild goes quiet otherwise
    return env


TELEMETRY_LINE = re.compile(r"Telemetry -> (logs[/\\]thermal-[\w.-]+\.csv)")
DEAD_SAMPLES, DEAD_PERF, HARD_CEILING_C = 36, 50.0, 95.0   # 3 min at the owner's 5 s interval


def thermal_verdict(csv_path):
    """Read the owner's telemetry CSV: -> None when fine, else the reason the build must stop. The owner's stage has
    the same guard; this one is Fieldkit's own, in case the stage's thread is the thing that died."""
    try:
        rows = [l.split(",") for l in Path(csv_path).read_text(encoding="utf-8", errors="replace").splitlines()[1:]]
    except OSError:
        return None
    temps = [(float(r[1]), float(r[2])) for r in rows if len(r) >= 3 and r[1] and r[2]]
    if not temps:
        return None
    if temps[-1][0] >= HARD_CEILING_C:
        return f"temperature {temps[-1][0]:.1f} C at or above the hard ceiling {HARD_CEILING_C:.0f} C"
    tail = temps[-DEAD_SAMPLES:]
    if len(tail) == DEAD_SAMPLES and all(p > DEAD_PERF for _, p in tail) and len({t for t, _ in temps}) == 1:
        return f"temperature source stuck at {tail[-1][0]:.2f} C since the start, {DEAD_SAMPLES} busy samples: not a live sensor"
    return None


def _stream(cmd, cwd, log_path, say, watch_thermal=True, governor=None, env=None, eta=None):
    """Run `cmd`, append its output to log_path, print a heartbeat, watch the owner's telemetry CSV and kill the
    process tree on a thermal verdict (2026-10-02: a stuck sensor and a flag nobody acted on cooked the laptop).
    -> (rc, lines)."""
    lines, last_beat, started, csv_path, last_check = [], time.time(), time.time(), None, time.time()
    with open(log_path, "a", encoding="utf-8", newline="\n") as lf:
        lf.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} $ {' '.join(cmd)}\n")
        proc = fkproc.Popen(cmd, cwd=str(cwd), env={**_env(), **(env or {})}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        if governor is not None:                         # the thermald: moves the cap, kills this tree on its verdict
            governor.kill = lambda why, p=proc: fkproc.kill_tree(p.pid)
            governor.start()
        for line in proc.stdout:
            lf.write(line)
            lines.append(line.rstrip("\n"))
            m = TELEMETRY_LINE.search(line)
            if m:
                csv_path = Path(cwd) / m.group(1)
            now = time.time()
            if watch_thermal and csv_path and now - last_check >= 30:
                last_check = now
                why = thermal_verdict(csv_path)
                if why:
                    say(f"  THERMAL WATCHDOG: {why} - killing the build")
                    lines.append(f"FIELDKIT THERMAL WATCHDOG: {why}")
                    fkproc.kill_tree(proc.pid)
            if now - last_beat >= HEARTBEAT_S:
                say(f"  ... {int((now - started) // 60)} min, {len(lines)} lines, last: {line.strip()[:110]}")
                if eta is not None:                  # owner 2026-10-18: an ETA from measurements, every heartbeat
                    try:
                        say("      " + eta(now - started))
                    except Exception:  # noqa: BLE001 - an estimate never stops a build
                        pass
                last_beat = now
        rc = proc.wait()
        if governor is not None:
            governor.stop()
            governor.join(timeout=15)
    return rc, lines


def error_lines(lines, n=8):
    """The first n lines that look like errors, mach's ' E ' prefix included."""
    out = []
    for l in lines:
        if ERROR_LINE.search(l) and "0 errors" not in l and "error_" not in l.lower():
            out.append(l.strip()[:220])
            if len(out) >= n:
                break
    return out


# -- known stops and their fixes ------------------------------------------------------------------------------

def fix_clobber(t, root, say):
    """mach refused because the tree's CLOBBER changed: run the owner's clobber script the way the owner's stage
    runs builds (MozillaBuild bash, MOZILLABUILD set from Python, not from a Git Bash prefix)."""
    bash = Path(r"C:\mozilla-build\msys2\usr\bin\bash.exe")
    script = Path(root) / "state" / "clobber.sh"
    if not bash.is_file() or not script.is_file():
        return False, f"no {bash} or {script}"
    env = _env()
    env["MOZILLABUILD"] = r"C:\mozilla-build"
    from .compile import mozconfig_path
    env["MOZCONFIG"] = str(mozconfig_path(root))
    r = fkproc.run([str(bash), "-l", "/" + str(script).replace(":", "").replace("\\", "/")], cwd=str(root), env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    say(f"  clobber exit {r.returncode}: {(r.stdout or r.stderr).strip()[-200:]}")
    return r.returncode == 0, f"clobber exit {r.returncode}"


def fix_fluent(t, root, say, lines=()):
    """A Fluent file with a doubled or lost message: reconcile it against the owner's tree (fluent.step_dedupe)."""
    from . import fluent, verify as vf
    files = sorted({m.group(1) for l in lines for m in [re.search(r"([\w/.-]+\.ftl)", l)] if m})
    truth = vf._truth_root(t["meta"].get("harness_root") or "", t["workdir"])
    if not files or not truth:
        return False, "no .ftl named in the error, or no owner tree to reconcile against"
    done = []
    for rel in files:
        if (Path(t["workdir"]) / rel).is_file():
            r = fluent.step_dedupe(t, rel, str(truth))
            done.append(r.get("summary", rel))
    say("  " + "; ".join(done))
    return bool(done), "; ".join(done)


MISSING_TOOLCHAIN = re.compile(r"does not exist: .*?[/\\]\.mozbuild[/\\]([\w.-]+)[/\\]([\w.-]+)")
MOZBUILD_BASH = Path(r"C:\mozilla-build\msys2\usr\bin\bash.exe")


def toolchain_job(src, alias):
    """The toolchain job whose `toolchain-alias` is `alias`, from taskcluster/kinds/toolchain/*.yml, or None."""
    import glob
    for yml in glob.glob(str(Path(src) / "taskcluster" / "kinds" / "toolchain" / "*.yml")):
        job = None
        for line in Path(yml).read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^([\w.-]+):\s*$", line)
            if m:
                job = m.group(1)
            elif re.match(rf"^\s+toolchain-alias:\s*{re.escape(alias)}\s*$", line) and job:
                return job
    return None


def fix_toolchain(t, root, say, lines=()):
    """A moz.build lists a file under ~/.mozbuild/<toolchain>/ that is not there: a toolchain `mach bootstrap` would
    have fetched (Firefox 157 added two DLLs to winappsdk-x86_64-pc-windows-msvc). When the toolchain folder exists
    from an older bootstrap, `mach artifact toolchain` says done and changes nothing (23:18-23:26: five identical
    stops), so a folder that lacks the named file is moved aside first; success is that FILE existing afterwards."""
    text = "\n".join(lines)
    m = MISSING_TOOLCHAIN.search(text)
    if not m:
        return False, "no ~/.mozbuild/<toolchain>/<file> path in the error"
    alias, missing = m.group(1), m.group(2)
    src = Path(t["workdir"])
    job = toolchain_job(src, alias)
    if not job:
        return False, f"no toolchain job carries the alias {alias}"
    if not MOZBUILD_BASH.is_file():
        return False, f"no {MOZBUILD_BASH}"
    folder = Path.home() / ".mozbuild" / alias
    if folder.is_dir() and not (folder / missing).exists():
        stale = folder.with_name(f"{alias}.stale-{time.strftime('%Y%m%d-%H%M%S')}")
        folder.rename(stale)
        say(f"  ~/.mozbuild/{alias} is from an older bootstrap (no {missing}): moved to {stale.name}")
    env = _env()
    env["MOZILLABUILD"] = r"C:\mozilla-build"
    from .compile import mozconfig_path
    env["MOZCONFIG"] = str(mozconfig_path(root))
    # `mach artifact toolchain` unpacks into the CURRENT directory (the first run left the folder inside the source
    # tree, where the gate then saw an untracked folder): run it from ~/.mozbuild, where bootstrap puts toolchains
    msys = lambda p: "/" + str(p).replace(":", "").replace("\\", "/")
    r = fkproc.run([str(MOZBUILD_BASH), "-l", "-c",
                        f"cd {msys(folder.parent)} && {msys(src)}/mach artifact toolchain --from-build {job}"],
                       cwd=str(folder.parent), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600)
    have = (folder / missing).exists()
    say(f"  mach artifact toolchain --from-build {job}: exit {r.returncode}; ~/.mozbuild/{alias}/{missing} "
        f"{'present' if have else 'STILL MISSING: ' + (r.stdout or r.stderr).strip()[-160:]}")
    return have, f"toolchain {alias} via {job}: exit {r.returncode}, {missing} {'present' if have else 'missing'}"


def active_power_scheme():
    if sys.platform != "win32":                      # Linux: the power-profiles-daemon profile (powerprofilesctl)
        try:
            r = fkproc.run(["powerprofilesctl", "get"], capture_output=True, text=True, errors="replace")
        except OSError:
            return None, "no powerprofilesctl"
        name = (r.stdout or "").strip()
        return (name, name) if r.returncode == 0 and name else (None, (r.stderr or "no profile").strip()[:80])
    r = fkproc.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, errors="replace")
    m = re.search(r"GUID:\s*([0-9a-f-]{36})\s*\((.*?)\)", r.stdout or "")
    return (m.group(1), m.group(2)) if m else (None, (r.stdout or r.stderr).strip()[:80])


def restore_power_scheme(before, say):
    """The owner's stage switches to its build power scheme and restores on exit; when the stage crashes in its
    finally (it did, 2026-10-01: a flag named `_stop` shadowed Thread._stop) the laptop stays capped. The loop puts the
    scheme it found back whenever the stage left another one active."""
    guid, name = active_power_scheme()
    if before[0] and guid and guid != before[0]:
        if sys.platform == "win32":
            fkproc.run(["powercfg", "/setactive", before[0]], capture_output=True)
        else:
            fkproc.run(["powerprofilesctl", "set", before[0]], capture_output=True)
        now = active_power_scheme()
        say(f"  power scheme was left on '{name}': put back to '{before[1]}' -> now '{now[1]}'")
        return True
    return False


def fix_creep_include(t, root, say, lines=()):
    """A compile stop on a header from an excised component: remove the include and the self-contained uses, record
    the edit as hand-port steps (handedit.record) so the gate and the verifier judge it; leave anything else to a
    person, listed. -> (ok, what)."""
    from . import creepfix, handedit, firefox
    w = Path(t["workdir"])
    hr = t["meta"].get("harness_root")
    excised = set()
    if hr:
        excised.update(Path(x).parent.as_posix() for x in firefox.manifest_deletions(hr))
        excised.update(firefox.excised_symbols(hr))
    done, what = [], []
    for src, hdr in creepfix.missing_headers(lines):
        rel = creepfix.rel_to_tree(src, w)
        p = creepfix.inside_tree(rel, w)
        if p is None:
            what.append(f"{rel}: outside the working copy {w}: refused, nothing written")
            continue
        rel = p.relative_to(w.resolve()).as_posix()
        if not p.is_file() or not creepfix.excised_header(hdr, excised):
            what.append(f"{rel}: {hdr} is not from an excised component: a person decides")
            continue
        raw = p.read_text(encoding="utf-8", errors="replace")
        nl = "\r\n" if "\r\n" in raw else "\n"
        new, removed, leftover = creepfix.excise(raw.split(nl), hdr)
        if leftover or not creepfix.balanced(new):
            what.append(f"{rel}: uses of {hdr} at lines {leftover} are not self-contained: a person decides")
            continue
        p.write_text(nl.join(new), encoding="utf-8", newline="")
        ids = handedit.record(t["id"], [rel], f"excision creep: {hdr} belongs to a removed component; include and "
                                              f"{len(removed) - 1} self-contained use(s) excised by creepfix", group="creep")
        done.append(rel)
        what.append(f"{rel}: excised {hdr} + {len(removed) - 1} use(s) -> {ids}")
    say("  " + "; ".join(what)[:300])
    return bool(done) and len(done) == len(creepfix.missing_headers(lines)), "; ".join(what)


OBJ_MAGIC = (b"\x64\x86", b"\x4c\x01", b"\x00\x00\xff\xff", b"BC", b"!<ar", b"\x00asm")   # COFF x64/x86, anon COFF, bitcode, archive, wasm


def sweep_objects(objdir, say=print):
    """Delete object files a killed or reset build left half-written: zero bytes or no known header. mach rebuilds
    them; lld-link does not ("vp9itxfm.obj: unknown file type", 2026-10-02 07:56, a 0-byte object written at 07:37
    when the stage killed the tree mid-write). -> [paths removed]. ~1 s over 4,000 objects."""
    import os
    removed = []
    for dp, dn, fn in os.walk(str(objdir)):
        if "sccache" in dp or os.sep + ".git" in dp:
            continue
        for name in fn:
            if not name.endswith((".obj", ".o")):
                continue
            path = os.path.join(dp, name)
            try:
                size = os.path.getsize(path)
                with open(path, "rb") as fh:
                    head = fh.read(4)
            except OSError:
                continue
            if size == 0 or not any(head.startswith(m) for m in OBJ_MAGIC):
                os.remove(path)
                removed.append(path)
    if removed:
        say(f"  objdir sweep: removed {len(removed)} half-written object(s), e.g. {removed[0]}")
    return removed


def fix_corrupt_object(t, root, say, lines=()):
    from .compile import mozconfig_path, objdir as _objdir
    od = _objdir(mozconfig_path(root))
    if not od or not Path(od).is_dir():
        return False, "no objdir from the mozconfig"
    removed = sweep_objects(od, say)
    return True, f"removed {len(removed)} object(s) with no valid header; mach rebuilds them"


#: (regex over the stage output, name, fix or None). Order matters: first match wins.
JARMN_FILE = re.compile(r"The error occurred while processing the following file.*?\n\s*\n\s*(\S+moz\.build)", re.S)


def fix_jar_manifest(t, root, say, lines):
    """mozbuild refuses a jar.mn that exists in a directory whose moz.build no longer declares it (build 5, 02 Oct:
    the ml excision dropped `JAR_MANIFESTS += ["jar.mn"]`). The excision keeps: declare it again and empty the
    manifest (comment only), so nothing it listed is packaged. Recorded as a hand step."""
    from . import handedit
    m = JARMN_FILE.search("\n".join(lines))
    if not m:
        return False, "the moz.build path is not in the error text"
    mb = Path(m.group(1).replace("/", os.sep))
    w = Path(t["workdir"])
    try:
        rel = mb.resolve().relative_to(w.resolve()).as_posix()
    except ValueError:
        return False, f"{mb} is not inside the tree"
    jar = w / Path(rel).parent / "jar.mn"
    text = (w / rel).read_text(encoding="utf-8", errors="replace")
    if "JAR_MANIFESTS" not in text or re.search(r"^\s*#.*JAR_MANIFESTS", text, re.M):
        text = re.sub(r"^\s*#[^\n]*JAR_MANIFESTS[^\n]*\n", "", text, count=1, flags=re.M)
        text = text.rstrip("\n") + '\nJAR_MANIFESTS += ["jar.mn"]  # GORILLA: emptied, not dropped (mozbuild refuses an undeclared jar.mn)\n'
        (w / rel).write_text(text, encoding="utf-8")
    jar.write_text("# GORILLA excised: every entry (the directory's chrome content is not packaged).\n"
                   "# The file stays because mozbuild refuses a jar.mn that exists without a JAR_MANIFESTS declaration.\n", encoding="utf-8")
    ids = handedit.record(t["id"], [rel, (Path(rel).parent / "jar.mn").as_posix()],
                          "build stop jar-manifest-undeclared: declaration restored, manifest emptied")
    say(f"  {rel}: JAR_MANIFESTS declared again, jar.mn emptied ({len(ids)} hand step(s))")
    return True, f"{rel}: declared + emptied jar.mn"


def stale_resources(objdir, branding, say=print):
    """2026-10-03 build 17: newtab.ico was rebuilt with all its sizes, but the incremental build kept the 07:53
    firefox.exe.res (the .rc does not depend on the .ico), so firefox.exe embedded the old icon and the final check
    failed. Delete every compiled .res under the objdir that is older than the newest branding image. -> [removed]."""
    import glob
    b = Path(branding)
    if not b.is_dir():
        return []
    imgs = [f for ext in ("*.ico", "*.bmp", "*.png") for f in b.rglob(ext)]
    if not imgs:
        return []
    newest = max(f.stat().st_mtime for f in imgs)
    removed = []
    for res in glob.glob(str(Path(objdir) / "**" / "*.res"), recursive=True):
        try:
            if Path(res).stat().st_mtime < newest:
                Path(res).unlink()
                removed.append(res)
        except OSError:
            pass
    if removed:
        say(f"  stale resources: {len(removed)} compiled .res older than the branding images removed (they embed the icons)")
    return removed


def sweep_excised_dist(dist_bin, say):
    """Delete, under dist/bin, every path the proof's EXCISED_PACKAGED prefixes name. -> [removed]."""
    from .proof import EXCISED_PACKAGED
    import shutil
    removed = []
    for pre in EXCISED_PACKAGED:
        rel = pre.replace("chrome/toolkit/content/global/", "chrome/toolkit/content/global/").rstrip("/")
        # omni.ja entries live under dist/bin, browser/omni.ja entries under dist/bin/browser (2026-10-03: the
        # removed Alpenglow theme was packaged again from dist/bin/browser because only dist/bin was swept)
        for base in (Path(dist_bin), Path(dist_bin) / "browser"):
            p = base / rel
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
                removed.append(str(p.relative_to(dist_bin)).replace("\\", "/") + "/")
            elif p.is_file():
                p.unlink()
                removed.append(str(p.relative_to(dist_bin)).replace("\\", "/"))
    if removed:
        say(f"  dist/bin sweep: {len(removed)} stale excised path(s) removed before packaging: {removed[:3]}")
    return removed


def decided_absent(owner_root):
    """Every omni_absent prefix of the owner's enforced decisions -> sorted list (the package must hold none)."""
    try:
        from . import decisions
        reg = decisions.load(owner_root)
    except Exception:
        return []
    entries = reg.get("entries") or []
    out = set()
    for e in entries or []:
        if not isinstance(e, dict) or e.get("status") != "enforced":
            continue
        for c in e.get("verify") or []:
            if isinstance(c, dict) and isinstance(c.get("omni_absent"), list):
                out.update(str(x) for x in c["omni_absent"] if x)
    return sorted(out)


def sweep_decided_absent(dist_bin, prefixes, say):
    """Delete, under dist/bin and dist/bin/browser, every file or folder a decided-absent prefix names (a prefix may
    end inside a name: `chrome/browser/content/browser/blockedSite` covers blockedSite.js and blockedSite.xhtml).
    2026-10-09: the D-157-40 pages' files, dropped from their jar.mn, were still in dist/bin from earlier builds and
    were packaged; the decision failed after install. -> [removed]."""
    import shutil
    removed = []
    for pre in prefixes:
        rel = pre.rstrip("/")
        head, _, stem = rel.rpartition("/")
        for base in (Path(dist_bin), Path(dist_bin) / "browser"):
            parent = base / head if head else base
            if not parent.is_dir():
                continue
            for p in parent.iterdir():
                if not p.name.startswith(stem):
                    continue
                if pre.endswith("/") and not p.is_dir():
                    continue
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                    removed.append(str(p.relative_to(dist_bin)).replace("\\", "/") + "/")
                else:
                    p.unlink()
                    removed.append(str(p.relative_to(dist_bin)).replace("\\", "/"))
    if removed:
        say(f"  dist/bin sweep: {len(removed)} path(s) a decision declares absent removed before packaging: {removed[:3]}")
    return removed


def deleted_sources(workdir):
    """Every file the tree has deleted since its pristine root, by history (a file Gorilla added and later removed is
    in no pristine..HEAD diff), and that does not exist again. -> {basename: [paths]}"""
    w = str(workdir)
    root = fkproc.run(["git", "-C", w, "rev-list", "--max-parents=0", "HEAD"], capture_output=True, text=True).stdout.split()
    if not root:
        return {}
    out = fkproc.run(["git", "-C", w, "log", "--diff-filter=D", "--name-only", "--format=", f"{root[0]}..HEAD"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    gone = {}
    for rel in {l.strip() for l in out.splitlines() if l.strip()}:
        if not (Path(workdir) / rel).exists():
            gone.setdefault(Path(rel).name, []).append(rel)
    return gone


def installed_dests(objdir):
    """Every destination the build's install manifests (objdir/faster/install_dist_bin*) still install, as written in
    the manifest (relative to the manifest's base under dist/bin). Format: a version line, then type<US>dest<US>..."""
    dests = set()
    for m in Path(objdir, "faster").glob("install_dist_bin*"):
        try:
            for line in m.read_text(encoding="utf-8", errors="replace").splitlines()[1:]:
                parts = line.split("\x1f")
                if len(parts) >= 2 and parts[1]:
                    dests.add(parts[1].replace("\\", "/"))
        except OSError:
            continue
    return dests


OMNI_DIRS = {"chrome", "modules", "actors", "moz-src", "res"}


def sweep_deleted_dist(objdir, workdir, say=print):
    """Before packaging: remove from dist/bin every file the source tree deleted that no install manifest installs any
    more. A jar.mn entry removed with its file leaves the copy an earlier build installed, and the packager ships it
    (2026-10-08: the retired logo files of D-157-35 were back in omni.ja; sweep_excised_dist only knew a hand-kept
    list). Conservative: the file's name must be one the tree deleted AND its path must match no manifest entry.
    -> [removed, relative to dist/bin]"""
    gone = deleted_sources(workdir)
    dist = Path(objdir) / "dist" / "bin"
    if not gone or not dist.is_dir():
        return []
    dests = installed_dests(objdir)
    removed = []
    for name in gone:
        for f in dist.rglob(name):
            rel = f.relative_to(dist).as_posix()
            if not any(part in OMNI_DIRS for part in rel.split("/")[:-1]):
                continue                                  # only what the packager puts in omni.ja, never binaries
            if f.is_file() and not any(rel == d or rel.endswith("/" + d) for d in dests):
                f.unlink()
                removed.append(rel)
    if removed:
        say(f"  dist/bin sweep: {len(removed)} file(s) the tree deleted removed before packaging: {removed[:3]}")
    return removed


def fix_mozbuild_unsorted(t, root, say, lines):
    """mach: UnsortedError in a moz.build list -> the list sorted (comments kept with their entry), recorded, retried."""
    from . import handedit
    from .mozbuild_rules import unsorted_from_log, fix_unsorted_lists
    path = unsorted_from_log(lines)
    if not path:
        return False, "the moz.build path is not in the error text"
    w = Path(t["workdir"])
    try:
        rel = Path(path.replace("/", os.sep)).resolve().relative_to(w.resolve()).as_posix()
    except ValueError:
        return False, f"{path} is not inside the tree"
    fixed = fix_unsorted_lists(w / rel)
    if not fixed:
        return False, f"{rel}: no unsorted list found"
    handedit.record(t["id"], [rel], f"build stop mozbuild-unsorted: {', '.join(fixed)} sorted", kind="port")
    say(f"  {rel}: {', '.join(fixed)} sorted")
    return True, f"{rel}: {fixed}"


def fix_mozbuild_empty(t, root, say, lines):
    """mach: "Variable X assigned an empty value" -> the statement removed, recorded, retried."""
    from . import handedit
    from .mozbuild_rules import from_log, fix_empty_assignments
    path, var = from_log(lines)
    if not path:
        return False, "the moz.build path is not in the error text"
    w = Path(t["workdir"])
    try:
        rel = Path(path.replace("/", os.sep)).resolve().relative_to(w.resolve()).as_posix()
    except ValueError:
        return False, f"{path} is not inside the tree"
    fixed = fix_empty_assignments(w / rel)
    if not fixed:
        return False, f"{rel}: no empty assignment found for {var}"
    handedit.record(t["id"], [rel], f"build stop mozbuild-empty-assignment: {fixed} removed", kind="port")
    say(f"  {rel}: empty {fixed} assignment removed")
    return True, f"{rel}: {fixed}"


def fix_retry(t, root, say):
    say("  the stage was interrupted from the console (Ctrl+C / window closed): running it again")
    return True, "retry after a console interrupt"


def fix_thermal_cooldown(t, root, say, sleep=time.sleep):
    """2026-10-03 04:15: build 12 hit 79 C in 90 s because a 50%-CPU job ran beside it (idle was already 71 C), and
    the loop gave up with "no known fix". The cause is load and heat, not the tree: wait for the machine to go idle
    (other work finished), let it cool, then run the stage again. The governor still guards the retry."""
    busy = wait_for_idle(say, busy_max=20.0, timeout=3600, sleep=sleep)
    say(f"  thermal stop: machine at {busy if busy is None else round(busy)}% CPU; cooling for 5 minutes before the retry")
    sleep(300)
    return True, "retry after the machine went idle and cooled"


STOPS = [
    (r"lld-link: error: .*: unknown file type|error: .*\.obj: (file too small|invalid|corrupt)", "corrupt-object", fix_corrupt_object),
    (r"fatal error: '[^']+' file not found", "excision-creep-include", fix_creep_include),
    (r"\.mozbuild[/\\][\w.-]+[/\\].* does not exist|does not exist: .*\.mozbuild", "missing-toolchain", fix_toolchain),
    (r"Automatic clobber was not requested|clobber is required|requires a clobber|please clobber|CLOBBER file (was|has been) updated",
     "clobber-required", fix_clobber),
    (r"Refusing to start a build that cannot succeed", "owner-preflight-blocks", None),
    (r"duplicate\s+(message|term|attribute)|Duplicate (message|term)|is defined twice", "fluent-duplicate", fix_fluent),
    (r"Build failed with 3221225794|0xC0000142|STATUS_DLL_INIT_FAILED", "host-killed", None),   # the process tree was torn down from outside
    # 0xC000013A = STATUS_CONTROL_C_EXIT: a Ctrl+C / Ctrl+Break / console-window close reached the whole console
    # process group (2026-10-02, package stage: the build's console window was closed; the harness parent died with
    # it, silently). A retry is the right fix; the window is now hidden so there is nothing to close.
    (r"failed with 3221225786|0xC000013A|STATUS_CONTROL_C_EXIT", "console-interrupt", fix_retry),
    (r"A jar\.mn exists but it\s+is not referenced in the moz\.build file", "jar-manifest-undeclared", fix_jar_manifest),
    (r"Variable \w+ assigned an empty value", "mozbuild-empty-assignment", fix_mozbuild_empty),
    (r"UnsortedError|An attempt was made to add an unsorted sequence", "mozbuild-unsorted", fix_mozbuild_unsorted),
    (r"Cannot find the target C compiler|clang-cl STILL not on PATH", "clang-cl-missing", None),
    (r"No space left on device|not enough space|ENOSPC", "disk-full", None),
    (r"Temperature stayed above|THERMAL ABORT|THERMAL WATCHDOG|THERMAL GOVERNOR|temperature source went static|does not respond to load", "thermal", fix_thermal_cooldown),
]


def stop_guidance(fix, attempt, repeat):
    """Why the loop gives up on a stop, always followed by what to do next (an unknown stop used to print only
    "no known fix": the guidance was bound to the other branch of a conditional expression)."""
    if fix is None:
        why = "no known fix"
    elif repeat:
        why = "the same stop again after its fix: no progress"
    else:
        why = f"still stopping after {attempt - 1} fix attempt(s)"
    return f"  {why}; the signature and the first errors are in the journal; write the tool, add it to STOPS, run again"


def classify(lines):
    text = "\n".join(lines)
    for rx, name, fix in STOPS:
        if re.search(rx, text, re.I):
            return name, fix
    return "unknown", None


# -- the loop ---------------------------------------------------------------------------------------------------

def owner_preflight_ok(root, say):
    """-> (may start, force needed, blockers). May start only when every blocker is build-dependent."""
    from .ownercheck import parse, run_preflight
    rc, text = run_preflight(root)
    blockers = parse(text) if rc is not None else []
    stale = [b for b in blockers if post_build(b["name"])]
    hard = [b for b in blockers if b not in stale]
    for b in blockers:
        say(f"  owner preflight: {b['name']}: {b['detail'][:90]}" + ("  (needs an objdir: --force)" if b in stale else "  (HARD: no build)"))
    return not hard, bool(stale), blockers


def cpu_busy_percent(sample=2.0):
    """System-wide CPU use over `sample` seconds (Windows GetSystemTimes), or None where unavailable."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        FT = ctypes.c_ulonglong
        def times():
            i, kk, u = FT(), FT(), FT()
            k.GetSystemTimes(ctypes.byref(i), ctypes.byref(kk), ctypes.byref(u))
            return i.value, kk.value + u.value
        i0, t0 = times()
        time.sleep(sample)
        i1, t1 = times()
        return 100.0 * (1 - (i1 - i0) / max(1, t1 - t0))
    except Exception:
        return None


BUSY_MAX = 35.0          # above this % of processor use a load of our own shows nothing: the sensor cannot rise further


def wait_for_idle(say, busy_max=BUSY_MAX, timeout=600, sleep=time.sleep):
    """The proof loads the CPU and expects the sensor to rise; on a machine already busy (02 Oct 11:40: the test
    suite ran beside the gate) it cannot rise and the sensor reads as dead. Wait for the machine first, up to
    `timeout` s. -> busy percent at the end."""
    t0 = time.time()
    while True:
        busy = cpu_busy_percent()
        if busy is None or busy <= busy_max or time.time() - t0 > timeout:
            return busy
        say(f"  thermal proof: machine busy ({busy:.0f}% CPU) - waiting for it to settle before loading it")
        sleep(20)


PROOF_CAP = 60          # % max processor state while the sensor proof loads the cores (it runs before the governor)
PROOF_REUSE_S = 12 * 3600


def _proof_cache():
    """One proof per machine and boot, not per checkout: under task.STATE every new worktree re-stressed the CPU for
    ~24 s on its first guarded command (measured 2026-10-27)."""
    return Path(os.environ.get("FIELDKIT_THERMAL_PROOF") or Path.home() / ".fieldkit" / "thermal-proof.json")


def _boot_time():
    try:
        import psutil
        return int(psutil.boot_time())
    except Exception:
        return None


def _same_boot(a, b):
    """The boot time is the clock minus the uptime: rounding and a clock correction move it by a second or more, and an
    exact comparison then proved the sensor again, every core loaded, in the middle of the same boot."""
    return a == b or (a is not None and b is not None and abs(a - b) <= 60)


def _still_proven(prev, fns):
    """-> True when the saved proof of this boot still holds: the sensor reads, and the proof is under 12 h old or the
    computer is busy. A busy computer is never asked to rest for a new proof (2026-12-24: each guarded command waited 10
    minutes for an idle moment that never came, then loaded every core of a laptop already at 76 C, and the proof could
    not succeed). The proof is renewed by the first guarded command that finds the computer idle."""
    if not (prev and _same_boot(prev.get("boot"), _boot_time()) and prev.get("name") in fns and fns[prev["name"]]() is not None):
        return False
    return time.time() - prev.get("when", 0) < PROOF_REUSE_S or (cpu_busy_percent() or 0) > BUSY_MAX


START_MAX_C = 75.0       # a build or a proof never starts above this reading
COOL_WAIT_S = 1800


COOL_STEP_S = 2          # look at the reading every 2 s (it was 30 s: a cool-down was noticed half a minute late)

def cool_down(say, sleep=None, clock=None, read=None, proven=False):
    """2026-10-03 15:08: build 17 began its proof at 85 C, right after a reset. Wait (up to 30 min) until the hottest
    readable CPU source is under START_MAX_C (a NEW sensor proof loads every core). proven=True: the sensor was proven
    this boot and nothing heavy follows, so only the pause line of the thermal data (keeper.HOT_PAUSE, the owner's 90 C)
    holds work back. -> the last reading, or None when nothing reads."""
    sleep, clock = sleep or time.sleep, clock or time.time     # looked up now: a test that replaces them is obeyed
    from ..thermal import sensors, keeper
    limit = keeper.HOT_PAUSE if proven else START_MAX_C
    def hottest():
        vals = [v for _, f in sensors.PROVIDERS for v in [f()] if v is not None]
        return max(vals) if vals else None
    read = read or hottest
    t0, t = clock(), read()
    last = None
    while t is not None and t >= limit and clock() - t0 < COOL_WAIT_S:
        if last is None or clock() - last >= 30:
            say(f"  cooling: {t:.0f} C >= {limit:.0f} C before any load; waiting")
            last = clock()
        sleep(COOL_STEP_S)
        t = read()
    return t

def thermal_sensor(say, retry=True, plan_cap=True):
    """The first CPU sensor proven against load (fieldkit.thermal.sensors.best). -> (name, fn) or (None, None).
    2026-10-03 14:24: the proof itself (every core at 100%, uncapped, 80 s, a lagging surface sensor) reset the laptop.
    Now: a sensor proven this boot is reused for 12 h; a new proof runs with the processor capped and stops at a ceiling.
    plan_cap=False (the always-on governor and the guard, 2026-11-03 row 67): never run powercfg (no restore, no 60%/100% cap,
    no /setactive); the proof then relies on half the threads and the sensor ceiling alone."""
    from ..thermal import sensors, governor
    import json as _json
    if plan_cap:
        governor.restore_stale_cap(say)                  # a crash may have left the processor capped
    c = _proof_cache()
    try:
        prev = _json.loads(c.read_text(encoding="utf-8"))
    except Exception:
        prev = None
    fns = dict(sensors.PROVIDERS)
    reuse = _still_proven(prev, fns)
    if reuse:
        cool_down(say, proven=True)                        # nothing is loaded: only the owner's pause line holds work back
    else:
        cool_down(say)                                     # a new proof loads every core: never from an already hot laptop
    if reuse:
        name, fn, detail = prev["name"], fns[prev["name"]], prev["detail"] + " (proven earlier this boot; not re-stressed)"
        say(f"  thermal source: {name} - {detail[:200]}")
        surface = "[surface sensor]" in detail
        if surface:
            say(f"  only a surface sensor: the compile runs with the cap held at {SURFACE_CAP}% of base (no die reading on this machine)")
        return name, fn, surface
    busy = wait_for_idle(say)
    before = governor.read_cap() if plan_cap else None
    if plan_cap:
        governor.set_cap(PROOF_CAP)
    try:
        name, fn, detail = sensors.best(prove=True, settle=8, samples=6, interval=2.0)
        if name is None and retry:
            # one more try after a minute: a plateau from earlier load needs time to fall before a rise can show
            say(f"  thermal proof failed once (busy {busy if busy is None else round(busy)}%); waiting 60 s and proving again")
            time.sleep(60)
            name, fn, detail = sensors.best(prove=True, settle=8, samples=6, interval=2.0)
    finally:
        if plan_cap:
            governor.set_cap(before if before else 100)
    if name:
        try:
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_text(_json.dumps({"boot": _boot_time(), "when": time.time(), "name": name, "detail": detail}), encoding="utf-8")
        except OSError:
            pass
    say(f"  thermal source: {name or 'NONE'} - {detail[:200]}")
    surface = "[surface sensor]" in (detail or "")
    if surface:
        say(f"  only a surface sensor: the compile runs with the cap held at {SURFACE_CAP}% of base (no die reading on this machine)")
    return name, fn, surface


def refresh_lists(task_id, t, say=print, refresh=None, judge_rows=None, record=None):
    """D-157-42, at every build and by itself (2026-10-16: it was a runbook step a person had to remember, and the
    port meanwhile tried to carry the 157 lists onto 158): the security lists are taken fresh from Mozilla's
    repository (timebombs.refresh, pure data and later than the tree's, or nothing), recorded like any change, and
    the build goes on. When the fetch cannot be made (offline), the build goes on only if no list in the tree switches
    off within the six-week margin; otherwise it is refused. -> {"ok", "why", "written"}"""
    from . import timebombs as tb
    refresh = refresh or tb.refresh
    judge_rows = judge_rows or tb.rows
    try:
        res = refresh(t["workdir"], write=True)
    except Exception as e:  # noqa: BLE001 - offline, upstream unreachable: judged on the tree's own dates
        bad = [r for r in judge_rows(t["workdir"]) if not r["ok"]]
        if bad:
            return {"ok": False, "written": [], "why": f"lists-refresh could not fetch ({e}) and a list in the tree "
                                                       f"switches off within the margin: {bad[0]['evidence']}"}
        say(f"  [WARN] lists-refresh could not fetch ({e}); the tree's lists stay valid beyond the margin")
        return {"ok": True, "written": [], "why": ""}
    if not all(r["ok"] for r in res["rows"]):
        bad = next(r for r in res["rows"] if not r["ok"])
        return {"ok": False, "written": [], "why": f"lists-refresh refused the upstream lists: {bad['evidence']}"}
    if res["written"]:
        if record is None:
            from . import handedit
            record = lambda files, note: handedit.record(task_id, files, note, kind="privacy")
        record(res["written"], f"D-157-42: security lists refreshed before the build from {res['source']}")
        say(f"  [ok] lists-refresh: {', '.join(res['written'])} refreshed from {res['source']} and recorded")
    else:
        say(f"  [ok] lists-refresh: the tree's lists are already the freshest ({res['source']})")
    return {"ok": True, "written": res["written"], "why": ""}


def binary_gate(t):
    """binpatch.audit of the task's tree against its patch set. No patch set found = refused (fail closed), not a crash."""
    from . import binpatch
    from .ownercheck import patchset_owner
    ps = patchset_owner(t)
    pol_file = Path(ps) / "config" / "patch_policy.json" if ps else None
    if not pol_file or not pol_file.is_file():
        return {"ok": False, "rows": [], "why": "no patch set with config/patch_policy.json beside this task"}
    pol = json.loads(pol_file.read_text(encoding="utf-8"))
    return binpatch.audit(t["workdir"], Path(ps) / pol.get("patchset_root", "patches"), pol)


def run(task_id, force=False, say=print, stages=("build", "package")):
    """-> {"ok", "stops": [...], "log"}. `force` only allows build-dependent owner blockers through; a hard one stops."""
    from . import compile as cg
    t = task.load(task_id)
    root = _owner_root(t)
    if not root:
        return {"ok": False, "why": "no owner harness beside this task"}
    log_path = task.STATE / task_id / f"build-{time.strftime('%Y%m%d-%H%M%S')}.log"
    stops = []
    # what the power is, said up front; on battery the run goes on and the herald warns aloud (power.py, 2026-10-10)
    from . import power
    pw = power.row()
    say(f"  [{'WARN' if pw.get('on_battery') else 'ok'}] {pw['check']}: {pw['evidence']}")
    # the machine stays awake for as long as THIS process runs, wherever it was started (2026-10-17: the hold lived in
    # `window`; the window died at 01:01, packaging with it, and the laptop slept at 01:41 with nothing running)
    try:
        from .window import hold_awake
        say(f"  [ok] stay awake: held until this run (PID {os.getpid()}) exits (holder {hold_awake(os.getpid())['pid']}); "
            "a closed lid or Sleep still sleeps")
    except Exception as e:  # noqa: BLE001 - said, not hidden: the run goes on, the owner knows it is not held
        say(f"  [WARN] stay awake: could not hold the machine awake ({e}); keep it awake by hand")
    # the gate approved one tree: refreshing the lists afterwards changes it (2026-10-17: the restart after the dead
    # window fetched newer lists, recompiled and relinked, and the tree no longer matched the gate's). Refresh only
    # when no passed gate exists for the tree as it is now; the gate's run is the one that refreshes.
    from . import compile as _cg
    rec = _cg._record_path(task_id)
    gated = rec.is_file() and json.loads(rec.read_text(encoding="utf-8")).get("tree") == \
        fkproc.run(["git", "-C", t["workdir"], "rev-parse", "HEAD^{tree}"], capture_output=True, text=True).stdout.strip()
    if gated:
        say("  [ok] lists-refresh: skipped, the gate passed this exact tree (a refresh now would change what it approved)")
        lr = {"ok": True, "written": [], "why": ""}
    else:
        lr = refresh_lists(task_id, t, say)
    if not lr["ok"]:
        return {"ok": False, "why": lr["why"], "stops": stops}
    # every picture of the set in the tree, on EVERY platform (2026-10-16: binary-patches was a Linux preflight row;
    # the Windows build never asked it, and 28 pictures were missing from the 158 tree)
    bp = binary_gate(t)
    if not bp["ok"]:
        if bp.get("why"):
            return {"ok": False, "stops": stops, "why": bp["why"]}
        missing = [r["path"] for r in bp["rows"] if r["state"] in ("not-applied", "should-be-deleted")]
        return {"ok": False, "stops": stops,
                "why": f"{len(missing)} picture(s) of the set are not in the tree (first: {missing[:3]}); "
                       f"fieldkit build-harness binary-patches {task_id} --apply"}
    say(f"  [ok] binary-patches: every picture of the set is in the tree")
    if gated:
        # owner 2026-10-17: "when I built by hand everything was done in 90 minutes". The gate (which includes the
        # owner's preflight, compile.owner_rows) already passed for this exact tree (same git tree hash): a restart
        # does not repeat it (2026-10-17 morning: each restart re-ran 10-40 minutes of checks on an unchanged tree).
        say("  [ok] gate and owner preflight: already passed for this exact tree - not repeated")
        may, needs_force, blockers = True, True, []
    else:
        rows = cg.gate(task_id, harness_root=None, write=True)
        bad = [r for r in rows if not r["ok"]]
        stale = lambda r: r["check"].startswith("final checks passed") or (r["check"] == "every step is done" and "final-checks" in r["evidence"])
        if bad and any(stale(r) for r in bad):
            # a final re-check after the last change is missing: run it (a script step, no model; kind `retry`).
            # P9 (2026-11-11): before, this ran only when staleness was the ONLY failing row, so one other row (an
            # audit row) left the re-run to the owner (`unblock final-checks retry`, firefox-160-linux, ~6 hours idle)
            say("gate: final checks are stale - re-running them")
            task.unblock(task_id, "final-checks", "retry")
            task.advance(task_id)
            rows = cg.gate(task_id, harness_root=None, write=True)
            bad = [r for r in rows if not r["ok"]]
        repairable = lambda r: "JS file parses" in r["check"] or "UPPER_CASE member" in r["check"]
        if bad and all(repairable(r) for r in bad):
            # the two port failures of 02 Oct have a deterministic repair: run it once, then judge the gate again
            from . import repair
            say("gate: a JS module does not parse or reads a moved member - running repair")
            rep = repair.run(task_id, say=say)
            task.journal(task.load(task_id), "gate-repair", repaired=rep["repaired"][:10], refused=rep["refused"][:10])
            rows = cg.gate(task_id, harness_root=None, write=True)
            bad = [r for r in rows if not r["ok"]]
        if bad:
            say("BUILD GATE FAILED: " + "; ".join(f"{r['check']}: {r['evidence']}" for r in bad[:3]))
            return {"ok": False, "why": "build gate", "rows": rows}
        say("build gate passed")
        # before the compile, the browser as it will be (owner 2026-10-08: checks "to be run before or after the build ...
        # preferably both so we can catch the mistakes"): every about: page of a copy of the installed browser with the
        # tree's JS/CSS/Fluent changes since the last build; build-verify reads the built one after the compile
        from . import aboutpages
        pre = aboutpages.prebuild(t, task_id, say=lambda m: None)
        if pre is not None:
            for n in pre["notes"]:
                say("  pre-build: " + n)
            for r in pre["rows"]:
                say(f"  pre-build [{'ok' if r['ok'] else 'FAIL'}] {r['check']}: {r['evidence'][:200]}")
            if not pre["ok"]:
                task.journal(t, "build-refused", why=["pre-build about: pages failed"])
                return {"ok": False, "why": "pre-build about: pages", "rows": pre["rows"]}
        may, needs_force, blockers = owner_preflight_ok(root, say)
        if not may:
            return {"ok": False, "why": "the owner's preflight reports a blocker a build cannot resolve", "blockers": blockers}
        if needs_force and not force:
            # owner 2026-10-17: checks that need a finished build are build-verify's; they pass on by themselves
            # (each --force restart cost a full re-check)
            say("  owner preflight: only checks that need a finished build remain - passed on to build-verify")
    # 2026-10-13: no build while the fan control is not cooling (not running, not updating, BIOS/Smart/Manual mode)
    from ..thermal import buildguard
    fan_ok, fan_msg = buildguard.fan_check()
    say("  " + fan_msg)
    if not fan_ok:
        task.journal(t, "build-refused", why=[fan_msg])
        return {"ok": False, "why": fan_msg}
    # 2026-10-02: no build without a CPU sensor proven to move under load (the laptop reset with a blind governor)
    sensor_name, sensor, surface = thermal_sensor(say)
    if sensor is None:
        task.journal(t, "build-refused", why=["no CPU temperature source responds to load: see fieldkit thermal prove"])
        return {"ok": False, "why": "no CPU temperature source responds to load; the build would run blind (fieldkit thermal prove)"}
    task.journal(t, "build-start", head=cg._git(Path(t["workdir"]), "rev-parse", "HEAD"), log=str(log_path),
                 forced=[b["name"] for b in blockers] if needs_force else [], thermal_source=sensor_name)
    try:
        return _stages(t, task_id, root, stages, needs_force, sensor_name, sensor, surface, stops, log_path, say)
    except KeyboardInterrupt:
        task.journal(task.load(task_id), "interrupted", why=["console interrupt (Ctrl+C / Ctrl+Break / window closed) reached the harness"])
        say("INTERRUPTED from the console; journaled")
        return {"ok": False, "why": "interrupted from the console", "stops": stops, "log": str(log_path)}


def sccache_size(root, say=print, run=fkproc.run):
    """The cache size the mozconfig asks for, on the server that will serve the build. 2026-10-17: the mozconfig says
    SCCACHE_CACHE_SIZE="30G", but the server had started earlier at the 10 GiB default and a running server keeps its
    size. A server smaller than configured is stopped; the build starts it again with the mozconfig's size."""
    import re as _re
    from .compile import mozconfig_path
    moz = mozconfig_path(root)
    m = _re.search(r'SCCACHE_CACHE_SIZE\s*=\s*"?(\d+)\s*G', Path(moz).read_text(encoding="utf-8", errors="replace")) \
        if moz and Path(moz).is_file() else None
    exe = shutil.which("sccache") or str(Path.home() / ".mozbuild" / "sccache" / ("sccache.exe" if os.name == "nt" else "sccache"))
    if not m or not Path(exe).is_file():
        return None
    want = int(m.group(1))
    r = run([exe, "--show-stats"], capture_output=True, text=True)
    got = _re.search(r"Max cache size\s+([\d.]+)\s*GiB", r.stdout or "")
    if got and float(got.group(1)) + 0.5 < want:
        run([exe, "--stop-server"], capture_output=True, text=True)
        say(f"  sccache: server ran at {got.group(1)} GiB, the mozconfig asks {want} GiB - stopped; the build restarts it")
        return want
    say(f"  sccache: {got.group(1) if got else 'no server running'} GiB (mozconfig {want} GiB)")
    return want


def _stages(t, task_id, root, stages, needs_force, sensor_name, sensor, surface, stops, log_path, say):
    if "build" in stages:
        try:
            sccache_size(root, say)
        except Exception as e:  # noqa: BLE001 - never a reason to stop a build
            say(f"  sccache: size not checked ({e})")
    from . import compile as cg
    try:                                                   # icons are baked into firefox.exe by the .res
        from .compile import mozconfig_path as _mp, objdir as _od
        from . import icons as _icons
        _odir = _od(_mp(root))
        _moz = _mp(root)
        _brand = _icons.branding_dir(Path(_moz).read_text(encoding="utf-8", errors="replace")) if _moz and Path(_moz).is_file() else None
        if _odir and _brand:
            stale_resources(_odir, Path(t["workdir"]) / _brand, say)
    except Exception as _e:
        say(f"  stale resources: not checked ({_e})")
    for stage in stages:
        if stage == "package":
            # a jar.mn that loses entries leaves the files it once installed in dist/bin, and the packager ships
            # them (build 8, 02 Oct: 26 ML modules in omni.ja with an empty ml/jar.mn). Sweep the excised prefixes.
            from .compile import mozconfig_path, objdir as _objdir
            od = _objdir(mozconfig_path(root))
            if od:
                swept = sweep_excised_dist(Path(od) / "dist" / "bin", say) + sweep_deleted_dist(od, t["workdir"], say)
                owner = _owner_root(t)
                if owner:
                    swept += sweep_decided_absent(Path(od) / "dist" / "bin", decided_absent(owner), say)
                if swept:
                    task.journal(t, "dist-sweep", removed=swept[:20])
            # the installer's outer icon lives in a vendored 7-Zip stub consumed at package time: brand it first
            from . import icons
            ok, text = icons.brand_installer_stub(root, say)
            say(f"  installer stub icon: {'ok' if ok else 'NOT branded' if ok is False else 'tool missing'}")
            task.journal(t, "installer-stub", ok=ok, what=(text or "")[-300:])
        for attempt in range(1, RETRIES + 2):
            cmd = [sys.executable, str(Path(root) / "harness" / "gorilla_build.py"), stage] + (["--force"] if stage == "build" and needs_force else [])
            say(f"{time.strftime('%H:%M:%S')}  {stage} attempt {attempt}: {' '.join(cmd[1:])}")
            if stage == "build":
                from .compile import mozconfig_path, objdir as _objdir
                od = _objdir(mozconfig_path(root))
                if od and Path(od).is_dir():
                    removed = sweep_objects(od, say)
                    if removed:
                        task.journal(t, "objdir-sweep", removed=len(removed), first=removed[0])
            power = active_power_scheme()
            from ..thermal import governor as gv
            gov = gv.Governor(sensor, target_c=gv.build_target(), interval=3.0, kill=lambda why: None, on_event=say,
                              csv_path=task.STATE / task_id / f"thermal-{stage}-{time.strftime('%Y%m%d-%H%M%S')}.csv",
                              max_cap=SURFACE_CAP if surface else None, dead_check=not surface)
            from ..core import eta as _eta
            from .compile import mozconfig_path as _mp2, objdir as _od2
            _objdir_now = _od2(_mp2(root))
            _kind = _eta.build_kind(_objdir_now) if stage == "build" else None
            _step = f"firefox build {_kind}" if stage == "build" else f"firefox {stage}"
            _t0 = time.time()
            say("  " + _eta.human(_eta.from_history(_step)))
            rc, lines = _stream(cmd, root, log_path, say, governor=gov, watch_thermal=not surface,
                                eta=lambda el, _s=_step: _eta.human(_eta.from_history(_s, el)))
            if rc == 0:
                _eta.record(_step, time.time() - _t0)
            if gov.verdict:
                lines.append(f"FIELDKIT THERMAL GOVERNOR: {gov.verdict}")
                task.journal(t, "thermal-kill", stage=stage, attempt=attempt, why=[gov.verdict], peak=gov.peak)
            else:
                task.journal(t, "thermal", stage=stage, attempt=attempt, source=sensor_name, peak=gov.peak, samples=gov.samples,
                             floor_cap=min([gov.cap or 100, gov.start_cap or 100]))
            if restore_power_scheme(power, say):
                task.journal(t, "power-scheme-restored", stage=stage, attempt=attempt, to=power[1])
            if rc == 0:
                say(f"{time.strftime('%H:%M:%S')}  {stage} OK ({len(lines)} lines)")
                task.journal(t, "build-stage-done", stage=stage, attempt=attempt, lines=len(lines))
                break
            name, fix = classify(lines)
            errs = error_lines(lines)
            stop = {"stage": stage, "attempt": attempt, "rc": rc, "signature": name, "errors": errs}
            repeat = bool(stops) and stops[-1]["signature"] == name and stops[-1]["stage"] == stage
            stops.append(stop)
            task.journal(t, "build-stop", **stop)
            say(f"{time.strftime('%H:%M:%S')}  {stage} STOPPED rc={rc}: {name}")
            for e in errs[:5]:
                say("    " + e)
            if fix is None or attempt > RETRIES or repeat:
                say(stop_guidance(fix, attempt, repeat))
                return {"ok": False, "stops": stops, "log": str(log_path)}
            ok, what = fix(t, root, say, lines) if fix in (fix_fluent, fix_toolchain, fix_creep_include, fix_corrupt_object, fix_jar_manifest, fix_mozbuild_empty, fix_mozbuild_unsorted) else fix(t, root, say)
            t = task.load(task_id)                      # a fix may have recorded steps and checkpointed
            task.journal(t, "build-fix", stage=stage, signature=name, ok=ok, what=what)
            if not ok:
                return {"ok": False, "stops": stops, "log": str(log_path)}
        else:
            return {"ok": False, "stops": stops, "log": str(log_path)}
    rows = cg.verify(task_id)
    for r in rows:
        say(f"  [{'ok' if r['ok'] else 'FAIL'}] {r['check']}: {r['evidence']}")
    task.journal(t, "build-verified", ok=all(r["ok"] for r in rows))
    ok = all(r["ok"] for r in rows)
    res = {"ok": ok, "stops": stops, "log": str(log_path), "rows": rows}
    if not ok:
        # name what failed: the stops list holds stops a retry already got past (2026-10-08: "BUILD NOT OK: ['thermal']"
        # after a cooled-down second attempt had built, while the real failures were three check rows)
        bad = [r["check"] for r in rows if not r["ok"]]
        res["why"] = f"build-verify: {len(bad)} check(s) failed: " + "; ".join(bad[:4])
    if ok:
        res.update(capture_patches(t, task_id, say))
    return res


def capture_patches(t, task_id, say=print, note=None):
    """Every green build turns its hand steps into public patches and proves the set (owner, 2026-10-07: "THIS
    SHOULD BE DONE AUTOMATICALLY"). Until then export-hand + replay ran only when someone remembered, and the
    release gate was the first place a missing patch would show. Fail closed: a set that does not reproduce the
    compiled tree makes the build NOT OK."""
    from . import export as ex, replay as rp
    from .ownercheck import patchset_owner
    owner = Path(patchset_owner(t))          # the patch-set repo, Linux included (2026-10-15)
    pol = json.loads((owner / "config" / "patch_policy.json").read_text(encoding="utf-8"))
    say("  patches: export-hand (hand steps -> public patch set)")
    major = t["meta"]["upstream"]["version"].split(".")[0]
    ex.export(task_id, owner / pol["patchset_root"], major, say=say)
    # the set is carried onto THIS release every time (2026-10-15: the 158 port left 77 patches that no longer
    # applied to pristine 158; the next machine would have redone them by hand): rebase.py supersedes them and
    # writes 23.REBASE.<major>, so pristine + the set = the tree, on any machine
    from . import rebase as _rb, firefox as _ff
    try:
        origin = _rb.written_on(owner, major)
    except (KeyError, OSError, ValueError):     # no readable origin: rebase-set decides for itself, as before
        origin = None
    here = _ff.this_platform()
    if origin and origin != here:
        # 2026-10-18: on the second platform rebase-set refuses by design (the shared group is the first platform's);
        # build-run exited 3 AFTER a green build because of that refusal. Skipped with its reason; replay below is
        # the proof: a set that does not reproduce the compiled tree still makes the build NOT OK.
        say(f"  patches: rebase-set skipped: 23.REBASE.{major} was written on {origin}; {here} changes go to "
            f"24.FINAL.{major} (export-hand above); replay proves the set")
    elif rp.replay(owner, t["workdir"], say=lambda m: None, refreshed=rp.refreshed_lists(task_id, t["workdir"]))["ok"]:
        # 2026-10-23: the set already gives the tree (a carried build: pristine + the set, replayed); recomputing the
        # shared group from this tree can only lose another platform's parts
        say(f"  patches: rebase-set skipped: pristine + the set already gives this tree")
    else:
        say("  patches: rebase-set (patches that no longer apply are superseded; 23.REBASE." + major + " written)")
        try:
            _rb.run(owner, t["workdir"], major, write=True, say=say)
        except task.Refused as e:
            say(f"  patches: {e}")
    say("  patches: replay (pristine + public patch set = compiled tree)")
    r = rp.run(task_id, say=say)
    if r["ok"]:
        from . import changecheck
        ok, ev = changecheck.commit_patches(owner, note or f"{t['meta']['upstream']['version']}: hand steps exported after a green check", say)
        say(f"  patches: {ev}")
        return {"replay": "OK", "commit": (ok, ev)} if ok else {"ok": False, "replay": "OK", "commit": (ok, ev), "why": ev}
    return {"ok": False, "replay": "FAILED", "why": "the public patch set does not reproduce the compiled tree "
            f"({len(r['failures'])} failure(s), {len(r['differ'])} differing path(s)); fix the patches, then replay again"}
