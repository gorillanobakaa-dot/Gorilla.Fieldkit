"""G17.29 wave 4, group 12: rotate stop-refusal in gorilla-audit answers the same as stop_refusal of the old Python in
fieldkit/tokens/rotate_stop.py, on the same marks. A session with no mark, or FIELDKIT_ROTATE=off, is left to the old
reader (exit 4: it writes). No owner data."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4m", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "stop-refusal" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-12 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate_stop  # noqa: E402

def ga(call, env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    e.update(env)
    r = subprocess.run([str(EXE), "rotate", "stop-refusal"], capture_output=True, text=True, encoding="utf-8", input=json.dumps(call), env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")

def test_stop_refusal_is_the_same(tmp_path, monkeypatch):
    rd = tmp_path / "rotate"
    (rd / "said").mkdir(parents=True)
    (rd / "rotated").mkdir()
    coord = tmp_path / "coord"
    coord.mkdir()
    perm = tmp_path / "perm.json"
    perm.write_text(json.dumps({"transcripts": ["listed"]}), encoding="utf-8")
    env = {"FIELDKIT_ROTATE_DIR": str(rd), "FIELDKIT_COORDINATION_DIR": str(coord), "FIELDKIT_PERMANENT_ZERO": str(perm)}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for k in ("FIELDKIT_JOB_DIR", "FIELDKIT_ROTATE"):
        monkeypatch.delenv(k, raising=False)
    marks = {"ok": {"level": "OK"}, "rot": {"level": "ROTATE", "how": "handover"}, "inplace": {"level": "ROTATE", "how": "in-place"},
             "advise": {"level": "ROTATE", "how": "advise"}, "win": {"level": "ROTATE", "how": "window"}, "win2": {"level": "ROTATE", "how": "window"},
             "listed": {"level": "ROTATE", "how": "handover"}}
    for stem, m in marks.items():
        (rd / "said" / f"{stem}.json").write_text(json.dumps(m), encoding="utf-8")
    (rd / "said" / "bad.json").write_text("{not json", encoding="utf-8")
    (rd / "rotated" / "win.json").write_text(json.dumps({"successor": "new-1", "where": "window W"}), encoding="utf-8")
    (rd / "rotated" / "win2.json").write_text(json.dumps({"successor": "new-2"}), encoding="utf-8")
    calls = []
    for stem in [*marks, "bad"]:
        for tool, ti in [("Bash", {"command": "ls"}), ("Bash", {"command": "python -m fieldkit rotate handover --job x"}),
                         ("Write", {"file_path": "C:/x/HANDOFF.md"}), ("Read", {"file_path": "a.py"}), ("mcp__ccd_x", {})]:
            calls.append({"transcript_path": f"C:/t/{stem}.jsonl", "tool_name": tool, "tool_input": ti})
    calls += [{"tool_name": "Bash"}, {"transcript_path": "", "tool_name": "Bash"}]
    for call in calls:
        want = rotate_stop.stop_refusal(call)
        assert ga(call, env) == ((0, "none") if want is None else (3, want)), call
    # no mark: the old reader measures and writes it, so Rust hands over
    assert ga({"transcript_path": "C:/t/fresh.jsonl", "tool_name": "Bash", "tool_input": {}}, env) == (4, "python")
    assert ga(calls[0], {**env, "FIELDKIT_ROTATE": "off"}) == (4, "python")
    assert ga(calls[0], {**env, "FIELDKIT_JOB_DIR": str(tmp_path)}) == (0, "none")


def test_a_spending_ceiling_is_answered_by_python(tmp_path, monkeypatch):
    """G17.29 round 3: Rust gives exit 4 (ask Python) whenever a ceiling holds, and the Python answer is the owner's rule."""
    rd = tmp_path / "rotate"
    (rd / "said").mkdir(parents=True)
    coord = tmp_path / "coord"
    coord.mkdir()
    perm = tmp_path / "perm.json"
    perm.write_text(json.dumps({"transcripts": ["zero"]}), encoding="utf-8")
    prof = tmp_path / "active.json"
    env = {"FIELDKIT_ROTATE_DIR": str(rd), "FIELDKIT_COORDINATION_DIR": str(coord), "FIELDKIT_PERMANENT_ZERO": str(perm),
           "FIELDKIT_MODEL_PROFILE": str(prof)}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for k in ("FIELDKIT_JOB_DIR", "FIELDKIT_ROTATE"):
        monkeypatch.delenv(k, raising=False)

    def call(stem, cmd):
        return {"transcript_path": f"C:/t/{stem}.jsonl", "tool_name": "Bash", "tool_input": {"command": cmd}}

    def mark(stem, **kw):
        (rd / "said" / f"{stem}.json").write_text(json.dumps({"level": "ROTATE", "how": "handover", **kw}), encoding="utf-8")

    # 1. paused brain (ceiling holds): inbox allowed, handover refused, everything else the paused text
    prof.write_text(json.dumps({"ceiling_usd": 50, "brain": "brain"}), encoding="utf-8")
    mark("brain", ceiling=50, usd=51)
    for cmd, allowed in [("fieldkit inbox add x y", True), ("python -m fieldkit rotate handover --job x", False), ("ls", False)]:
        c = call("brain", cmd)
        want = rotate_stop.stop_refusal(c)
        assert (want is None) == allowed, cmd
        if not allowed:
            assert "EXTREME FABLE PAUSED" in want
        assert ga(c, env) == (4, "python"), cmd
    # 2. Zero over its ceiling is held (Rust no longer exempts it)
    prof.write_text(json.dumps({"ceiling_usd": 50, "brain": "zero"}), encoding="utf-8")
    mark("zero", ceiling=50, usd=51)
    c = call("zero", "ls")
    assert "EXTREME FABLE PAUSED" in rotate_stop.stop_refusal(c)
    assert ga(c, env) == (4, "python")
    # 3. the ceiling raised: the ordinary rule, Rust answers itself and agrees
    prof.write_text(json.dumps({"ceiling_usd": 90, "brain": "brain"}), encoding="utf-8")
    c = call("brain", "ls")
    assert rotate_stop.stop_refusal(c) is None
    assert ga(c, env) == (4, "python")      # the mark still names a ceiling: Python re-reads the line (never wrong)
    # 4. no ceiling holds (no profile file): Zero is exempt and the plain handover rule is the same in both
    prof.unlink()
    mark("plain")
    for stem in ("zero", "plain"):
        c = call(stem, "ls")
        want = rotate_stop.stop_refusal(c)
        assert ga(c, env) == ((0, "none") if want is None else (3, want)), stem
