"""Check a source tree against sha256 manifests (`<64 hex>  <relative path>  [note]` lines).

Use it after a tree restore, or when drift or tampering is suspected: a snapshot folder holds one or more
`MANIFEST.txt`; every listed file must exist in the tree with the same sha256. A file later replaced on purpose shows
as DIFFERS - read the change log before calling that damage.

Origin: SECOND.BRAIN Firefox.Scripts.Used.For.Fixes/snapshot_manifest_verify.sh (bash, `sha256sum`); this version is
Python, so it runs on Windows and Linux, and a manifest line is never executed.
Usage: python -m fieldkit.firefox.manifest_verify SNAPSHOT_DIR_OR_MANIFEST TREE [--skip NAME ...] [--json]
Exit codes: 0 every file matches, 3 a file is missing or differs, 2 bad usage.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from fieldkit.firefox.words import say

LINE = re.compile(r"^([0-9a-fA-F]{64})\s+(.*?)(?:\s{2,}\[.*)?\s*$")


def parse_manifest(text):
    """[(sha256, relative path)] from every line that starts with 64 hex digits."""
    out = []
    for ln in text.splitlines():
        m = LINE.match(ln)
        if m and m.group(2):
            out.append((m.group(1).lower(), m.group(2).strip()))
    return out


def sha256_of(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def manifests_in(src, skip=()):
    src = Path(src)
    if src.is_file():
        return [src]
    return [m for m in sorted(src.rglob("MANIFEST.txt")) if not any(s in str(m.parent) for s in skip)]


def verify(src, tree, skip=()):
    tree = Path(tree).resolve()
    res = {"checked": 0, "missing": [], "differs": [], "manifests": 0}
    for m in manifests_in(src, skip):
        res["manifests"] += 1
        for sha, rel in parse_manifest(m.read_text(encoding="utf-8", errors="replace")):
            target = (tree / rel).resolve()
            if tree not in target.parents and target != tree:   # a manifest cannot point outside the tree
                res["missing"].append(f"{rel} (outside the tree)")
                continue
            if not target.is_file():
                res["missing"].append(rel)
                continue
            res["checked"] += 1
            if sha256_of(target) != sha:
                res["differs"].append(f"{rel} ({m.parent.name})")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ff-manifest-verify", description=__doc__.split("\n\n")[0])
    ap.add_argument("source", help="a MANIFEST.txt or a folder holding snapshot folders with one")
    ap.add_argument("tree", help="the source tree to check")
    ap.add_argument("--skip", nargs="*", default=["10_overrides"], help="folders whose manifest is skipped")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not Path(a.source).exists() or not Path(a.tree).is_dir():
        print("ff-manifest-verify: the snapshot or the tree does not exist", file=sys.stderr)
        return 2
    res = verify(a.source, a.tree, a.skip)
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for r in res["missing"]:
            print(say("missing", "MISSING {r}", r=r))
        for r in res["differs"]:
            print(say("differs", "DIFFERS {r}", r=r))
        print(f"checked={res['checked']} manifests={res['manifests']} missing={len(res['missing'])} "
              f"differs={len(res['differs'])}")
    bad = res["missing"] or res["differs"]
    print("NEXT: " + ("read the change log for each DIFFERS before restoring" if bad else "tree matches the snapshot"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
