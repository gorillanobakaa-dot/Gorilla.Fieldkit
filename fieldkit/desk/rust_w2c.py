"""G17.29 wave 2c: ask the built gorilla-audit for the reading half of fk metrics, fk refusals and fk kpi, and say so when
it is not here. The old Python readers stay (owner order): a missing or older program, or an exit it should not give,
returns None and the caller reads the old way. Every fallback is logged (state/rust-fallback.log), never silent.
Tests never take this path (PYTEST_CURRENT_TEST), so a test of the old readers still tests the old readers."""
from __future__ import annotations

import os
import sys
import time

from fieldkit import proc as fkproc

_HAS: dict = {}
_SAID: set = set()


def _log(word: str, why: str, quiet: bool) -> None:
    try:
        from fieldkit.core.settings import state_root
        d = state_root() / "state"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "rust-fallback.log", "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {word}: {why}\n")
    except Exception:  # noqa: BLE001 - a log that cannot be written never stops a read
        pass
    if not quiet and word not in _SAID:
        _SAID.add(word)
        print(f"{word}: the Rust reader is not used ({why}); the Python reader answers", file=sys.stderr)


def program(word: str):
    """The built gorilla-audit that has the verb `word` (metrics, refusals or kpi), else None. One probe per program per
    process: the first copy on the list is the one that answers (no loop starts a program per item)."""
    from . import audit
    exe = next(iter(audit.binaries()), None)
    if exe is None:
        return None
    key = (str(exe), word)
    if key not in _HAS:
        try:
            r = fkproc.run([str(exe), "help", word], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
            _HAS[key] = f"{word} " in r.stdout and "wave 2c" in r.stdout
        except (OSError, ValueError):
            _HAS[key] = False
    return exe if _HAS[key] else None


def ask(word: str, args: list, quiet: bool = False):
    """-> (exit code, stdout) from the Rust program, or None to let the old reader answer."""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("FIELDKIT_RUST_W2C") == "0":
        return None
    exe = program(word)
    if exe is None:
        _log(word, "no built gorilla-audit with this verb here; fk installed sync", quiet)
        return None
    try:
        r = fkproc.run([str(exe), *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, ValueError) as e:
        _log(word, f"it did not run: {e}", quiet)
        return None
    if r.returncode not in (0, 3):
        _log(word, f"it exited {r.returncode}: {(r.stderr or '').strip()[:120]}", quiet)
        return None
    return r.returncode, r.stdout
