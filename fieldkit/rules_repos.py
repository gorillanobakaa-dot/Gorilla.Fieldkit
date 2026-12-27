"""fieldkit rules sync --repos DIR: fan the shared files to every other Gorilla project (G11.45, owner 2026-12-14).

For each checkout named in a repos list (default repos.txt beside DIR) under DIR it adds what is MISSING, never
overwrites: PHILOSOPHY.md (the shared core of docs/VISION.md, parts 1 and 2), AGENTS.md (the core rules block of
rules/CORE.md plus a short own section) and, where the repository has no workflow at all, .github/workflows/checks.yml
(a fast pull-request check on BOTH systems, named `checks (ubuntu-latest)` and `checks (windows-latest)`) and, from P77, the
one-list gate (tools/one_list_check.py and .github/workflows/one-list.yml: no second plan, to-do or status list) and, from G11.38, the philosophy gate (tools/philosophy_check.py and .github/workflows/philosophy.yml: the shared core is there and no other project's product is named). Without --apply it only lists what it would add (exit 3 on a gap).
The Fieldkit checkout itself is skipped. Same on Windows and Linux.
"""
import argparse
import json
import sys
from pathlib import Path

from . import one_list_check, philosophy_check, rules
from .core.rulesroot import rules_root

# from a wheel the code is in site-packages, where rules/ and docs/ are not: the checkout the copy was built from
# (2026-12-27: `fieldkit rules hooks --held` crashed there, FileNotFoundError rules/song.yaml)
ROOT = rules_root(Path(__file__).resolve().parents[1])
SKIP = {"Gorilla.Fieldkit", "Fieldkit", "gorillanobakaa-dot"}
BEGIN, END = "<!-- shared core: begin -->", "<!-- shared core: end -->"

CHECKS_YML = """name: checks
on:
  pull_request:
  push:
    branches: [main, master]
permissions:
  contents: read
jobs:
  checks:
    name: checks (${{ matrix.os }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
    defaults:
      run:
        shell: bash
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.x"
      - name: Shared files are present
        run: |
          for f in README.md PHILOSOPHY.md AGENTS.md; do test -s "$f" || { echo "missing $f"; exit 1; }; done
      - name: Scripts parse
        run: |
          fail=0
          for f in $(git ls-files '*.sh'); do bash -n "$f" || fail=1; done
          for f in $(git ls-files '*.py'); do python -m py_compile "$f" || fail=1; done
          exit $fail
"""


def shared_core(root=None):
    text = (Path(root or ROOT) / "docs" / "VISION.md").read_text(encoding="utf-8")
    a, b = text.find(BEGIN), text.find(END)
    if a < 0 or b < a:
        raise ValueError("docs/VISION.md has no shared core block")
    return text[a:b + len(END)]


def philosophy_text(root=None):
    return shared_core(root) + "\n"


def agents_text(name, root=None):
    return (f"# {name} - instructions for coding agents\n\n"
            "The rules every Gorilla project follows are the block below (one source: Fieldkit `rules/CORE.md`).\n"
            "Why this project exists and for whom: `PHILOSOPHY.md`. Machine-specific paths and secrets never go in git.\n\n"
            + rules.core_block(root) + "\n\n## This project\n\nSee `README.md`. Fix into the source with a test; "
            "a local patch is not a fix.\n")


def names(listfile):
    return [x.strip() for x in Path(listfile).read_text(encoding="utf-8").splitlines()
            if x.strip() and x.strip() not in SKIP]


def gate_files():
    """-> {path: text} of every gate file a project gets: the one-list gate (P77) and the philosophy gate (G11.38)."""
    return {**one_list_check.project_files(), **philosophy_check.project_files()}


def plan(repos_dir, listfile):
    """-> [{repo, add: [relative paths], state}] for every checkout that lacks a shared file."""
    out = []
    for n in names(listfile):
        d = Path(repos_dir) / n
        if not d.is_dir():
            out.append({"repo": n, "add": [], "state": "no-checkout"})
            continue
        add = [f for f in ("PHILOSOPHY.md", "AGENTS.md", *gate_files()) if not (d / f).is_file()]   # P77
        wf = d / ".github" / "workflows"
        if not (wf.is_dir() and any(wf.glob("*.y*ml"))):
            add.append(".github/workflows/checks.yml")
        out.append({"repo": n, "add": add, "state": "gap" if add else "ok"})
    return out


def apply(repos_dir, rows, root=None):
    for r in rows:
        for f in r["add"]:
            p = Path(repos_dir) / r["repo"] / f
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists():
                continue                                     # never overwrite
            text = (gate_files()[f] if f in gate_files()
                    else philosophy_text(root) if f == "PHILOSOPHY.md" else CHECKS_YML if f.endswith("checks.yml")
                    else agents_text(r["repo"], root))
            p.write_bytes(text.encode("utf-8"))
        if r["add"]:
            r["state"] = "written"
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit rules sync --repos")
    ap.add_argument("action", choices=["sync"])
    ap.add_argument("--repos", required=True, help="folder holding the checkouts")
    ap.add_argument("--list", help="repos list (default: repos.txt in or beside the folder)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    lf = a.list or str(Path(a.repos) / "repos.txt")
    if not Path(lf).is_file():
        lf = str(Path(a.repos).parent / "repos.txt")
    rows = plan(a.repos, lf)
    if a.apply:
        apply(a.repos, rows)
    gaps = [r for r in rows if r["state"] == "gap"]
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(f"{r['state']:<11} {r['repo']}  {' '.join(r['add'])}")
        print("NEXT: " + ("fieldkit rules sync --repos DIR --apply, then one PR per repo" if gaps else "nothing"))
    return 3 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
