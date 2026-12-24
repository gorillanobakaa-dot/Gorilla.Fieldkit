"""Size cap of a built binary and peak memory cap of one run of it, read from fieldkit/desk/limits-code.yaml (row G18.88).

Exit 0 fine, 3 over cap or the run failed, 2 usage."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from subprocess import DEVNULL, PIPE

from fieldkit import proc as fkproc
from fieldkit.core.settings import load_yaml

TABLE = Path(__file__).resolve().parents[1] / "desk" / "limits-code.yaml"


def cap_for(name: str, table: Path = TABLE, system: str | None = None, kind: str = "binaries") -> int | None:
    system = system or ("windows" if sys.platform == "win32" else "linux")
    data = load_yaml(table.read_text(encoding="utf-8")) or {}
    return ((data.get(kind) or {}).get(name) or {}).get(system)


def check_size(name: str, binary: Path, table: Path = TABLE, system: str | None = None) -> tuple[bool, str]:
    cap = cap_for(name, table, system)
    if cap is None:
        return False, f"{name}: no size cap in {table.name}; add one"
    size = os.path.getsize(binary)
    if size > cap:
        return False, f"{name}: {size} bytes is over the cap of {cap}; cut the code or raise the cap in {table.name} with the reason"
    return True, f"{name}: {size} bytes, cap {cap}"


def _peak_windows(handle: int) -> int:
    import ctypes
    from ctypes import wintypes as w

    class Counters(ctypes.Structure):                          # PROCESS_MEMORY_COUNTERS
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(f"n{i}", ctypes.c_size_t) for i in range(8)]

    c = Counters(cb=ctypes.sizeof(Counters))
    if not ctypes.windll.kernel32.K32GetProcessMemoryInfo(w.HANDLE(handle), ctypes.byref(c), c.cb):
        raise ctypes.WinError()
    return c.n0                                                # PeakWorkingSetSize


# A program starts with the peak of the program that starts it (Linux exec keeps the old maximum), so a small Python stands
# in between: a test run holding 139 MB made an empty program "hold" 139 MB (2026-12-24).
MEASURE = """import os, sys
quiet = [(os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)]
pid = os.posix_spawnp(sys.argv[1], sys.argv[1:], os.environ, file_actions=quiet)
_, status, used = os.wait4(pid, 0)
print(os.waitstatus_to_exitcode(status), used.ru_maxrss)
"""


def peak_bytes(command: list[str]) -> tuple[int, int]:
    """(exit code, most memory held) of one finished run; the system counts it, nothing is sampled."""
    if sys.platform == "win32":
        p = fkproc.Popen(command, stdout=DEVNULL)
        return p.wait(), _peak_windows(int(p._handle))
    p = fkproc.Popen([sys.executable, "-I", "-S", "-c", MEASURE, *command], stdout=PIPE, text=True)
    said = p.communicate()[0].split()
    if len(said) != 2:
        raise OSError(f"could not start {command[0]}")
    return int(said[0]), int(said[1]) * (1 if sys.platform == "darwin" else 1024)


def check_memory(name: str, command: list[str], table: Path = TABLE, system: str | None = None) -> tuple[bool, str]:
    cap = cap_for(name, table, system, kind="memory")
    if cap is None:
        return False, f"{name}: no memory cap in {table.name}; add one"
    code, peak = peak_bytes(command)
    if code:
        return False, f"{name}: the run ended with {code}, so its memory says nothing"
    return peak <= cap, f"{name}: {peak} bytes at its peak, cap {cap}"


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "size":
        ok, line = check_size(argv[1], Path(argv[2]))
    elif len(argv) > 2 and argv[0] == "memory":
        ok, line = check_memory(argv[1], argv[2:])
    else:
        print("usage: python -m fieldkit.method.codelimits size NAME FILE | memory NAME PROGRAM [ARGS]")
        return 2
    print(line)
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
