"""G17.29 wave 4, group 9: rotate judged in gorilla-audit answers the same as judged() of the old Python in
fieldkit/tokens/rotate.py (window_of, ctx_lines, verdict, surface, the Zero seat), on the same facts and the same local
lines. No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4j", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "rotate judged" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-9 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.core import settings  # noqa: E402
from fieldkit.tokens import rotate  # noqa: E402

def ga(facts, local, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    e.update(env)
    r = subprocess.run([str(EXE), "rotate", "judged", "--local", str(local), "--root", str(local.parent)], capture_output=True, text=True,
                       encoding="utf-8", input=json.dumps(facts), env=e)
    return r.returncode, json.loads(r.stdout)

def row(**kw):
    base = {"session": "s-1", "source": "claude-code", "path": "/p/s-1.jsonl", "title": "t", "calls": 3, "usd": 1.5, "unpriced_calls": 0,
            "context_last": 1000, "context_peak": 1000, "entrypoint": "cli", "compactions": 0, "model": "claude-sonnet-5-5"}
    base.update(kw)
    return base

FACTS = [row(), row(context_last=100_000), row(context_last=160_000), row(context_last=310_000), row(context_last=420_000), row(usd=45.5),
         row(usd=80.0, unpriced_calls=2), row(context_last=170_000, model="claude-opus-5-6[1m]"), row(context_last=170_000, model=None),
         row(source="antigravity", context_last=900_000, model="gemini-4-hydrogen-low"), row(source="antigravity", context_last=190_000, model="claude-sonnet-5-5"),
         row(source="antigravity", context_last=700_000, entrypoint="window", model="gemini-x"),
         row(source="codex", context_last=420_000, model="gpt-5"), row(source="kiro", context_last=330_000), row(source="nobody", context_last=500_000, usd=100),
         row(source="claude", entrypoint="claude-desktop", context_last=450_000, compactions=2), row(source="", entrypoint="claude-desktop", context_last=300_000),
         row(source="generic", path="/u/codex/x.jsonl", context_last=410_000), row(session="zero-1", context_last=500_000), row(session="zero-1", usd=1.0),
         row(session=None, context_last=500_000), row(source="gorilla-opencode", context_last=800_000)]
LOCALS = {"none": {}, "lines": {"rotate": {"ctx_warn": 90_000, "ctx_rotate": 100_000, "usd_warn": 5, "usd_rotate": 9.5}},
          "windows": {"rotate": {"window": 123_000, "windows": {"claude-": 150_000, "claude-opus": 90_000}, "ctx_rotate_frac": 0.5}},
          "per-agent": {"rotate": {"antigravity": {"ctx_rotate": 123_000}, "claude-code": {"usd_rotate": 3}}}}

def test_judged_is_the_same(tmp_path, monkeypatch):
    pz = tmp_path / "pz.json"
    pz.write_text(json.dumps({"transcripts": ["zero-1"]}), encoding="utf-8")
    coord = tmp_path / "coord"
    coord.mkdir()
    env = {"FIELDKIT_PERMANENT_ZERO": str(pz), "FIELDKIT_COORDINATION_DIR": str(coord)}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for name, data in LOCALS.items():
        f = tmp_path / (name + ".json")
        f.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setattr(settings, "local_settings", lambda d=data: d)
        for facts in FACTS:
            want = json.loads(json.dumps(rotate.judged(dict(facts))))
            code, got = ga(facts, f, env)
            assert code == 0 and got == want, (name, facts, got, want)

def test_judged_follows_the_compaction_switch(tmp_path, monkeypatch):
    f = tmp_path / "l.json"
    f.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "local_settings", lambda: {})
    for var in ("DISABLE_AUTO_COMPACT", "DISABLE_COMPACT"):
        monkeypatch.setenv(var, "1")
        for facts in FACTS[:6]:
            want = json.loads(json.dumps(rotate.judged(dict(facts))))
            assert ga(facts, f, {var: "1"}) == (0, want), (var, facts)
        monkeypatch.delenv(var)
