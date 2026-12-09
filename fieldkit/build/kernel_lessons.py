"""Kernel preflight from the lessons of the VAIO kernel work (SECOND.BRAIN Kernel.Lessons, 2026-06): four checks that
stop a failure before a 25-minute build instead of after it. Each one is a failure that cost a build once.

  deb-names     `bindeb-pkg` appends KDEB_PKGVERSION to every .deb name. A KDEB_PKGVERSION equal to the kernel version
                (or none, with a detailed LOCALVERSION) gives `linux-image-7.1.2-x_7.1.2_amd64.deb`. The build script
                must set a plain KDEB_PKGVERSION (e.g. "1") and strip the leftover suffix when it moves the files.
  registry      a patched source file missing from the patch registry is silently skipped by the installer
                (alc269.c: the first 7.1.2 build had no sound fix and nothing said so). Every file in the patched
                sources folder must be named in the registry.
  vault         the pristine vault is the only restore point of a tree that has no git: a script may read from it
                (cp out of it) and never write, move, patch or delete in it.
  fixdep        not a preflight - the signature `fixdep-race` in build/signatures/debian-kernel.yaml names the parallel
                make race ("fixdep: error opening file ... .o.d") and its fix (make clean, retry), so it is never
                mistaken for a code error.

Usage: python -m fieldkit.build.kernel_lessons [--script FILE --version 7.1.2] [--patched-dir DIR --registry FILE]
                                               [--vault DIR --script FILE] [--json]
Exit codes: 0 every requested check passes, 3 a check failed, 2 bad usage.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SUFFIX_STRIP = re.compile(r"_(?:\$\{?\w+\}?|[0-9][0-9.]*)_amd64")
WRITE_VERBS = re.compile(r"(?:^|[\s;&|(])(rm|mv|sed\s+-i|patch|truncate|chmod|chown|tee|touch|mkdir|ln)\b")


def clean_deb_name(name, version=None):
    """`linux-image-7.1.2-x_7.1.2_amd64.deb` -> `linux-image-7.1.2-x_amd64.deb`; `_1_amd64` goes too."""
    if version:
        name = name.replace(f"_{version}_amd64", "_amd64")
    return re.sub(r"_1_amd64", "_amd64", name)


def check_deb_names(script_text, version):
    """Problems of a build script that runs bindeb-pkg ([] when it does not run it, or is sound)."""
    if "bindeb-pkg" not in script_text:
        return []
    problems = []
    m = re.search(r"KDEB_PKGVERSION\s*=\s*[\"']?([^\s\"']+)", script_text)
    if not m:
        problems.append("KDEB_PKGVERSION is not set: the .deb names get an incremental counter suffix; set it to a "
                        "plain \"1\"")
    elif version and m.group(1).strip("\"'") == version:
        problems.append(f"KDEB_PKGVERSION={version} equals the kernel version: every .deb is named "
                        f"..._{version}_amd64.deb (double version); set it to \"1\"")
    if not (re.search(r"_1_amd64", script_text) or SUFFIX_STRIP.search(script_text)
            or "clean_deb_name" in script_text or "fieldkit.build.kernel_lessons" in script_text):
        problems.append("no step strips the redundant version suffix (_1_amd64 / _VERSION_amd64) when the .debs are "
                        "moved to the output folder")
    return problems


def check_registry(patched_dir, registry_text):
    """Files in the patched-sources folder that the registry never names (they would be skipped by the installer)."""
    missing = []
    for p in sorted(Path(patched_dir).rglob("*")):
        if p.is_file() and p.name not in registry_text:
            missing.append(str(p.relative_to(patched_dir)).replace("\\", "/"))
    return missing


def check_vault(script_text, vault):
    """Lines of a script that change something inside the vault (reads and copies out of it are fine)."""
    vault = str(vault).rstrip("/\\")
    hits = []
    for i, ln in enumerate(script_text.splitlines(), 1):
        code = ln.split("#", 1)[0]
        if vault not in code:
            continue
        before = code.partition(vault)[0]
        redirect = re.search(r">>?\s*\S*$", before)
        copy = re.match(r"\s*(?:sudo\s+)?(cp|rsync|install)\b", code)
        into_vault = bool(copy) and code.split()[-1].startswith(vault)   # `cp x VAULT/` writes; `cp VAULT/x y` reads
        if redirect or WRITE_VERBS.search(code) or into_vault:
            hits.append(f"line {i}: {ln.strip()[:120]}")
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kernel-preflight", description=__doc__.split("\n\n")[0])
    ap.add_argument("--script", help="the build script to check (deb-names, vault)")
    ap.add_argument("--version", help="the kernel version, e.g. 7.1.2 (deb-names)")
    ap.add_argument("--patched-dir", help="folder of patched sources (registry)")
    ap.add_argument("--registry", help="the patch registry file (registry)")
    ap.add_argument("--vault", help="the read-only vault folder (vault)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.script or (a.patched_dir and a.registry)):
        print("kernel-preflight: give --script and/or --patched-dir with --registry", file=sys.stderr)
        return 2
    res = {}
    try:
        if a.script:
            text = Path(a.script).read_text(encoding="utf-8", errors="replace")
            res["deb-names"] = check_deb_names(text, a.version)
            if a.vault:
                res["vault"] = check_vault(text, a.vault)
        if a.patched_dir and a.registry:
            res["registry"] = [f"{f} is not in the registry" for f in
                               check_registry(a.patched_dir, Path(a.registry).read_text(encoding="utf-8",
                                                                                         errors="replace"))]
    except OSError as e:
        print(f"kernel-preflight: {e}", file=sys.stderr)
        return 2
    bad = {k: v for k, v in res.items() if v}
    if a.json:
        print(json.dumps({"checks": res, "ok": not bad}, indent=1))
    else:
        for k, v in res.items():
            print(f"{'FAIL' if v else 'PASS'}  {k}")
            for p in v:
                print(f"      {p}")
    print("NEXT: " + ("fix the failed checks, then start the build" if bad else "start the build"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
