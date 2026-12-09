"""The proof of a built pack (the emerge recipe's last stage): sha256 matches the manifest, the unpacked index answers
known questions with learn.microsoft.com addresses, ATTRIBUTION.txt carries the licence, and no repo is left out
silently. Exit 0 pass, 3 a check failed."""
import hashlib
import json
import lzma
import shutil
import sys
import tempfile
from pathlib import Path

from . import index
from .cli import sources

QUESTIONS = [("CreateFile function", "win32"), ("Get-Service cmdlet", "PowerShell-Docs"), ("Hyper-V virtual switch", "windowsserverdocs")]


def check(out):
    out = Path(out)
    s = sources()
    man = json.loads((out / s["pack"]["manifest"]).read_text(encoding="utf-8"))
    problems = []
    xz = out / s["pack"]["asset"]
    if hashlib.sha256(xz.read_bytes()).hexdigest() != man["sha256"]:
        return ["sha256 of the pack differs from the manifest"], man
    if "CC BY" not in (out / "ATTRIBUTION.txt").read_text(encoding="utf-8") and "CC-BY" not in (out / "ATTRIBUTION.txt").read_text(encoding="utf-8"):
        problems.append("ATTRIBUTION.txt does not name the licence")
    if not man.get("redistributable"):
        problems.append("the pack was not built from confirmed repos")
    want = {r["id"] for r in s["repos"]}
    got = {r["id"] for r in man["repos"]} | {r["id"] for r in man["left_out"]}
    if want - got:
        problems.append(f"repos missing from the manifest: {sorted(want - got)}")
    with tempfile.TemporaryDirectory() as t:
        db = Path(t) / "k.sqlite"
        with lzma.open(xz, "rb") as fi, open(db, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)
        for q, repo in QUESTIONS:
            if repo not in {r["id"] for r in man["repos"]}:
                continue
            hits = index.find(db, q, 3, repo)
            if not hits or not any(h["url"] and h["url"].startswith("https://learn.microsoft.com/") for h in hits):
                problems.append(f"{q!r} in {repo}: no answer with a learn.microsoft.com address")
    return problems, man


def main(argv=None):
    problems, man = check((argv or sys.argv[1:])[0])
    for p in problems:
        print("FAIL", p)
    print(f"{'FAIL' if problems else 'PASS'}: {man['articles']} articles, {man['bytes'] / 1e6:.1f} MB packed, sha256 {man['sha256']}")
    return 3 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
