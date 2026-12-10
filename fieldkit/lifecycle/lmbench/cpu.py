"""Does this CPU have AVX2? LM Studio's x86 runtimes need it, so a benchmark on a CPU without it cannot run.

`avx2()` returns True, False, or None when this system cannot tell (an ARM Mac, an unreadable /proc): only a
definite False refuses, so an unknown CPU is never blocked by a guess.
"""
import platform
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc

PF_AVX2_INSTRUCTIONS_AVAILABLE = 40          # winnt.h, Windows 10 and later

REASON = ("not-this-platform: this CPU has no AVX2, and LM Studio's x86 runtimes need AVX2, so no model can be "
          "loaded here to benchmark. Run the benchmark on a computer whose CPU has AVX2.")

def flags_say_avx2(text):
    """Read /proc/cpuinfo text: True when a flags line lists avx2, False when flags lines exist without it."""
    lines = [line.split(":", 1)[1].split() for line in text.splitlines()
             if line.split(":", 1)[0].strip() in ("flags", "Features") and ":" in line]
    if not lines:
        return None
    return all("avx2" in words for words in lines)

def x86(machine=None):
    return (machine or platform.machine()).lower() in ("x86_64", "amd64", "i386", "i686", "x86")

def avx2():
    if not x86():
        return None                              # ARM: LM Studio uses its own runtimes there, AVX2 is not a thing
    if sys.platform == "win32":
        try:
            import ctypes
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        except (AttributeError, OSError):
            return None
    if sys.platform.startswith("linux"):
        try:
            return flags_say_avx2(Path("/proc/cpuinfo").read_text(errors="replace"))
        except OSError:
            return None
    if sys.platform == "darwin":
        try:
            out = fkproc.run(["sysctl", "-n", "machdep.cpu.leaf7_features"], capture_output=True, text=True,
                               timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return ("AVX2" in out.split()) if out.strip() else None
    return None

def refusal(has_avx2=None):
    """The plain reason to refuse, or None when the benchmark may run."""
    has_avx2 = avx2() if has_avx2 is None else has_avx2
    return REASON if has_avx2 is False else None
