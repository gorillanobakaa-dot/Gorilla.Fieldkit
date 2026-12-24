"""G11.38: the PHILOSOPHY.md gate for every Gorilla project (stdlib only; copied into each project by
`fieldkit rules sync --repos` as tools/philosophy_check.py and run by that project's CI; Fieldkit runs it too).

    python tools/philosophy_check.py [FOLDER] [--name PROJECT]    exit 3 on a finding

Two findings: (1) the shared core is missing (the begin/end marks and the key sentences of docs/VISION.md parts 1-2);
(2) the text names ANOTHER Gorilla project's product (for example the Firefox build in the OpenCode philosophy).
Fieldkit itself may be named everywhere: every project points to it for the general rules. The project's own name
comes from --name, else from the folder name.
"""
import re
import sys
from pathlib import Path

BEGIN, END = "<!-- shared core: begin -->", "<!-- shared core: end -->"
KEY = ("Total transparency, helping people understand, uncaging people's intellect",
       "if a person cannot understand it, it is not finished")
# product word -> the project names it belongs to (lower case, matched inside the project's name)
PRODUCTS = {"firefox": ("firefox",), "opencode": ("opencode",), "gorilla.web": ("web",), "tpfanctrl": ("tpfan", "fan"),
            "fancontrol": ("tpfan", "fan"), "kernel": ("kernel",), "portable.network.hub": ("hub",)}


def check(folder=".", name=None):
    folder = Path(folder).resolve()
    name = (name or folder.name).lower()
    p = folder / "PHILOSOPHY.md"
    if not p.is_file():
        return ["PHILOSOPHY.md is missing"]
    text = p.read_text(encoding="utf-8", errors="replace")
    out = []
    vision = folder / "docs/VISION.md"                  # Fieldkit: the core lives in VISION.md
    if "docs/VISION.md" in text and vision.is_file():
        core = vision.read_text(encoding="utf-8", errors="replace")
    else:
        core = text
    if not (BEGIN in core and END in core and all(k in core for k in KEY)):
        out.append("the shared core is missing (the marks `<!-- shared core: begin/end -->` and its key sentences)")
    low = text.lower()
    for prod, owners in PRODUCTS.items():
        if prod in low and not any(o in name for o in owners):
            out.append(f"names '{prod}', another project's product, in {name}'s philosophy")
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    name = argv[argv.index("--name") + 1] if "--name" in argv else None
    rest = [a for i, a in enumerate(argv) if a != "--name" and (i == 0 or argv[i - 1] != "--name")]
    found = check(rest[0] if rest else ".", name)
    for f in found:
        print(f"philosophy: {f}")
    if not found:
        print("philosophy: the shared core is present and no other project's product is named")
    return 3 if found else 0


WORKFLOW = """name: philosophy
on:
  pull_request:
  push:
    branches: [main, master]
permissions:
  contents: read
jobs:
  philosophy:
    name: philosophy (${{ matrix.os }})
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
      - name: PHILOSOPHY.md has the shared core and names only this project (G11.38)
        run: python tools/philosophy_check.py . --name "${{ github.event.repository.name }}"
"""


def project_files():
    return {"tools/philosophy_check.py": Path(__file__).read_text(encoding="utf-8"),
            ".github/workflows/philosophy.yml": WORKFLOW}


if __name__ == "__main__":
    sys.exit(main())
