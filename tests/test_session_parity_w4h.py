"""G17.29 wave 4, group 7: rotate config and cfg-for-source in gorilla-audit answer the same as config() and
cfg_for_source() of the old Python in fieldkit/tokens/rotate.py, on the same local settings. No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4h", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "cfg-for-source" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-7 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.core import settings  # noqa: E402
from fieldkit.tokens import rotate  # noqa: E402

def ga(*args):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, json.loads(r.stdout)

LOCALS = {
    "none": None,
    "empty": {},
    "no-rotate": {"emerge": {"x": 1}},
    "lines": {"rotate": {"ctx_warn": 90_000, "ctx_rotate": 100_000, "usd_warn": 5, "usd_rotate": 9.5, "junk": 1}},
    "windows": {"rotate": {"window": 123_000, "windows": {"gpt-": 400_000}, "ctx_rotate_frac": 0.5}},
    "per-agent": {"rotate": {"antigravity": {"ctx_rotate": 123, "junk": 2}, "claude-code": {"usd_rotate": 3}, "codex": {"window": 5}, "kiro": 7}},
    "same-as-default": {"rotate": {"window": 200_000, "windows": {}}},
    "not-a-dict": {"rotate": [1, 2]},
    "null": {"rotate": None},
}
SOURCES = ["claude-code", "Antigravity", " codex ", "kiro", "ibm-bob", "generic", "nobody", ""]

def test_config_and_cfg_for_source_are_the_same(tmp_path, monkeypatch):
    for name, data in LOCALS.items():
        f = tmp_path / (name + ".json")
        if data is not None:
            f.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(settings, "local_settings", lambda d=data: d or {})
        assert ga("config", "--local", f) == (0, rotate.config()), name
        for src in SOURCES:
            assert ga("cfg-for-source", src, "--local", f) == (0, rotate.cfg_for_source(src)), (name, src)

def test_a_broken_local_file_leaves_the_defaults(tmp_path, monkeypatch):
    f = tmp_path / "broken.json"
    f.write_text("{nope", encoding="utf-8")

    def boom():
        raise ValueError("broken")
    monkeypatch.setattr(settings, "local_settings", boom)
    assert ga("config", "--local", f) == (0, rotate.config()) == (0, dict(rotate.DEFAULTS))
