"""The proof of a built lex pack (the emerge recipe's last stage): sha256 matches the manifest, ATTRIBUTION.txt names the
Open Government Licence, no Act or exclusion is missing from the manifest, and the unpacked index answers known
questions with legislation.gov.uk addresses. Exit 0 pass, 3 a check failed."""
import hashlib
import json
import lzma
import shutil
import sys
import tempfile
from pathlib import Path

from ..winkb import index
from .cli import sources

QUESTIONS = [("convention rights interpretation of legislation", "ukpga/1998/42"),
             ("protected characteristics discrimination", "ukpga/2010/15"),
             ("unfair dismissal qualifying period", "ukpga/1996/18")]


def check(out):
    out = Path(out)
    s = sources()
    man = json.loads((out / s["pack"]["manifest"]).read_text(encoding="utf-8"))
    problems = []
    xz = out / s["pack"]["asset"]
    if hashlib.sha256(xz.read_bytes()).hexdigest() != man["sha256"]:
        return ["sha256 of the pack differs from the manifest"], man
    if "Open Government Licence" not in (out / "ATTRIBUTION.txt").read_text(encoding="utf-8"):
        problems.append("ATTRIBUTION.txt does not name the Open Government Licence")
    if not man.get("redistributable"):
        problems.append("the pack was not built from confirmed sources")
    got = {r["id"] for r in man["repos"]}
    if {a["id"] for a in s["acts"]} - got:
        problems.append(f"Acts missing from the manifest: {sorted({a['id'] for a in s['acts']} - got)}")
    if {x["id"] for x in s["excluded"]} - {x["id"] for x in man["left_out"]}:
        problems.append("an exclusion is missing from the manifest (left out silently)")
    with tempfile.TemporaryDirectory() as t:
        db = Path(t) / "k.sqlite"
        with lzma.open(xz, "rb") as fi, open(db, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)
        for q, act in QUESTIONS:
            if act not in got:
                continue
            hits = index.find(db, q, 3, act)
            if not hits or not any((h["url"] or "").startswith(f"https://www.legislation.gov.uk/{act}/") for h in hits):
                problems.append(f"{q!r} in {act}: no answer with a legislation.gov.uk address")
    return problems, man


def main(argv=None):
    problems, man = check((argv or sys.argv[1:])[0])
    for p in problems:
        print("FAIL", p)
    print(f"{'FAIL' if problems else 'PASS'}: {man['articles']} provisions, {man['bytes'] / 1e6:.1f} MB packed, sha256 {man['sha256']}")
    return 3 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
