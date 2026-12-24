"""A shell script that stops at the first failure never takes a list from a bare `ls`
(dont: port.ls-stops-a-package-script): `ls A B` fails when only one of them is missing."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STOPS = re.compile(r"^\s*set -[a-z]*e", re.M)
BARE = re.compile(r"=[\"']?(?:\$\{[^}$]*)?\$\(ls [^|)]*\)")


def bare_ls(text):
    return BARE.findall(text) if STOPS.search(text) else []


def test_the_pattern_knows_a_bare_ls_from_a_guarded_one():
    assert bare_ls('set -e\nhomes="${HOMES-$(ls -d /home/* /Users/* 2>/dev/null)}"\n')
    assert bare_ls("set -eu\nx=$(ls a b)\n")
    assert not bare_ls('set -e\nhomes="${HOMES-$(ls -d /home/* /Users/* 2>/dev/null || true)}"\n')
    assert not bare_ls("x=$(ls a b)\n")


def test_no_shipped_shell_file_stops_on_a_missing_folder():
    out = subprocess.run(["git", "ls-files", "*.sh"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    files = out.split()
    assert files
    assert {f: b for f in files if (b := bare_ls((ROOT / f).read_text(encoding="utf-8", errors="replace")))} == {}
