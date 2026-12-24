"""Size cap for a built binary, read from fieldkit/desk/limits-code.yaml (row G18.88). Exit 0 fine, 3 over cap, 2 usage."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


TABLE = Path(__file__).resolve().parents[1] / "desk" / "limits-code.yaml"


def cap_for(name: str, table: Path = TABLE, system: str | None = None) -> int | None:
    system = system or ("windows" if sys.platform == "win32" else "linux")
    data = load_yaml(table.read_text(encoding="utf-8")) or {}
    return ((data.get("binaries") or {}).get(name) or {}).get(system)


def check_size(name: str, binary: Path, table: Path = TABLE, system: str | None = None) -> tuple[bool, str]:
    cap = cap_for(name, table, system)
    if cap is None:
        return False, f"{name}: no size cap in {table.name}; add one"
    size = os.path.getsize(binary)
    if size > cap:
        return False, f"{name}: {size} bytes is over the cap of {cap}; cut the code or raise the cap in {table.name} with the reason"
    return True, f"{name}: {size} bytes, cap {cap}"


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] != "size":
        print("usage: python -m fieldkit.method.codelimits size NAME FILE")
        return 2
    ok, line = check_size(argv[1], Path(argv[2]))
    print(line)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
