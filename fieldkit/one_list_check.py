"""P77: the one-list gate for a project that does NOT have Fieldkit installed (stdlib only; copied into every Gorilla
project by `fieldkit rules sync --repos --apply` as tools/one_list_check.py and run by that project's CI).

    python tools/one_list_check.py [FOLDER]    exit 3 when the project has a second plan, to-do or status list

The same three signs as `fieldkit plan master check` (fieldkit/masterplan.py): a plan, to-do or status file by its name,
a table of three or more plan rows outside docs/plan/rows, a checklist of six or more open items. A file that was merged
says `master-plan: merged` in a comment; a file that is not a list goes in tools/one_list_allow.txt (one glob per line).
"""
import fnmatch
from .planrows import OPEN, DONE, CLOSED
PLAN_FOLDERS = (f"{OPEN}/", f"{DONE}/", f"{CLOSED}/")   # every row of the plan, open, done or closed
import re
import subprocess
import sys
from pathlib import Path

NAME = re.compile(r"(?i)^(?:to-?do|tasks?|backlog|roadmap|plan|status|[\w.-]*-(?:to-?do|backlog|roadmap|plan)|"
                  r"(?:to-?do|backlog|roadmap|plan)-[\w.-]*)\.(?:md|txt|ya?ml)$")
ROW = re.compile(r"^\|\s*[*`]*[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?[*`]*\s*\|")
BOX = re.compile(r"^\s*[-*]\s+\[ \]\s+\S")
ONE = ("docs/PLAN.md", "docs/HARNESS-PLAN.md", "docs/ROADMAP.md")   # ROADMAP.md: the starter kit's direction file


def _files(root):
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"], capture_output=True,
                       text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"one-list: NOT CHECKED, git could not list the files of {root}: {r.stderr.strip()[:200]}")
    return r.stdout.splitlines()


def second_lists(root):
    root = Path(root)
    files = _files(root)
    try:
        allow = [x.strip() for x in (root / "tools/one_list_allow.txt").read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        allow = []
    out = []
    for rel in files:
        if not rel.endswith((".md", ".txt", ".yaml", ".yml")) or rel in ONE or rel.startswith(PLAN_FOLDERS) \
                or any(fnmatch.fnmatchcase(rel, g) for g in allow):
            continue
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        if "master-plan: merged" in text:
            continue
        lines = text.splitlines()
        if sum(1 for x in lines if ROW.match(x)) >= 3 or sum(1 for x in lines if BOX.match(x)) >= 6 \
                or NAME.match(rel.rsplit("/", 1)[-1]):
            out.append(rel)
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    found = second_lists(argv[0] if argv else ".")
    for rel in found:
        print(f"one list only: {rel} is a second plan, to-do or status list; move its rows into docs/PLAN.md "
              f"(or docs/plan/rows/ID.md), then add `<!-- master-plan: merged -->` to it")
    if not found:
        print("one list only: no second plan, to-do or status list found")
    return 3 if found else 0


if __name__ == "__main__":
    sys.exit(main())


WORKFLOW = """name: one-list
on:
  pull_request:
  push:
    branches: [main, master]
permissions:
  contents: read
jobs:
  one-list:
    name: one-list (${{ matrix.os }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.x"
      - name: One master plan, no second list (P77)
        run: python tools/one_list_check.py
"""


def project_files():
    """-> {relative path: text}: what every project gets so it has the gate without Fieldkit (new project, sync --repos)."""
    return {"tools/one_list_check.py": Path(__file__).read_text(encoding="utf-8"),
            ".github/workflows/one-list.yml": WORKFLOW}
