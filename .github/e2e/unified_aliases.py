"""P79 parity e2e: every merged tool still answers to its old name, on this OS (Windows, Linux, macOS)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
from pathlib import Path

import yaml

desk = Path("fieldkit/desk")
cards = yaml.safe_load((desk / "tools.yaml").read_text(encoding="utf-8"))["tools"]
aliases = yaml.safe_load((desk / "aliases.yaml").read_text(encoding="utf-8"))["aliases"]
ids = {c["id"] for c in cards}
bad, seen = [], 0
for c in cards:
    for mode, argv in (c.get("modes") or {}).items():
        old = f"{c['id']}-{mode}"
        if old not in aliases or not isinstance(argv, list):
            continue
        seen += 1
        if old in ids:
            bad.append(f"{old}: old card still exists")
        if aliases[old]["run"].split() != list(argv[3:]):
            bad.append(f"{old}: alias runs {aliases[old]['run']!r}, mode is {argv[3:]}")
print(f"{sys.platform}: {seen} merged names checked")
r = subprocess.run([sys.executable, "-m", "fieldkit", "parity", "os", "--check"], capture_output=True, text=True)
print(r.stdout[-400:], r.stderr[-400:])
if r.returncode:
    bad.append(f"parity os --check exit {r.returncode}")
if bad or not seen:
    print("\n".join(bad) or "no merged names found")
    sys.exit(1)
