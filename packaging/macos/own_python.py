"""Copy the python.org Python of this Mac into a folder of our own, so that it runs from anywhere (G17.116).

    python own_python.py OUTDIR

python.org's Python names its own library by a full path under /Library/Frameworks. Each program file and library of the
copy gets a path relative to itself instead, and is signed again (without a certificate), because a changed file has no
valid signature. Refused: a Python that needs a newer macOS than 10.13.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

LEFT_OUT = ("test", "idlelib", "turtledemo", "lib2to3", "__pycache__", "site-packages")
MAGIC = (b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe")


def said(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def least_macos(path):
    """The oldest macOS an Intel program starts on, as (10, 13)."""
    text = said("otool", "-arch", "x86_64", "-l", str(path))
    found = re.search(r"LC_VERSION_MIN_MACOSX.*?version (\S+)", text, re.S) or re.search(r"LC_BUILD_VERSION.*?minos (\S+)", text, re.S)
    return tuple(int(n) for n in found[1].split(".")[:2])


def main(out):
    source, out = Path(sys.base_prefix).resolve(), Path(out).resolve()
    shutil.copytree(source, out, symlinks=True, ignore=shutil.ignore_patterns("share", "include", "Headers", *LEFT_OUT))
    programs = [p for p in out.rglob("*") if p.is_file() and not p.is_symlink() and p.open("rb").read(4) in MAGIC]
    for p in programs:
        mode = p.stat().st_mode
        p.chmod(mode | 0o200)
        for line in said("otool", "-L", str(p)).splitlines()[1:]:
            old = line.split(" (")[0].strip()
            if old.startswith(str(source) + "/"):
                near = os.path.relpath(out / Path(old).relative_to(source), p.parent)
                subprocess.run(["install_name_tool", "-change", old, f"@loader_path/{near}", str(p)], check=True, capture_output=True)
        subprocess.run(["codesign", "--force", "--sign", "-", str(p)], check=True, capture_output=True)
    python = out / "bin" / "python3"
    if least_macos(python.resolve()) > (10, 13):
        raise SystemExit(f"this Python needs macOS {least_macos(python.resolve())}: not packed")
    left = [str(p) for p in programs if str(source) + "/" in "\n".join(said("otool", "-L", str(p)).splitlines()[1:]).replace(str(p), "")
            and p.suffix != ".dylib" and p.name != "Python"]
    if left:
        raise SystemExit("still points at the system's Python: " + ", ".join(left[:5]))
    print(len(programs), "program files made movable;", said(str(python), "-c", "import ssl, venv, ensurepip, sys; print(sys.version.split()[0], sys.prefix)").strip())


if __name__ == "__main__":
    main(sys.argv[1])
