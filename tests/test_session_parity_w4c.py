"""G17.29 wave 4, group 2: rotate compact-act, compact-line, warn-line, owner-turn, rule-present, lifecycle-rule, meter-file, fresh-meter, load-meter in gorilla-audit answer the same as
the old Python readers in fieldkit/tokens/rotate.py, on the same fixtures. No owner data."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4c", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "load-meter" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-2 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402


def ga(*args, stdin=None):
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")



ROWS = [{"why": ["context 130k >= WARN 120k", "usd 3"], "compactable": True}, {"why": ["a"], "compactable": False},
        {"why": []}, {"why": ["x"], "compactable": None}, {"why": ["y; z"], "compactable": 0}]


def test_compact_act_and_lines_are_the_same():
    for r in ROWS:
        assert ga("compact-act", stdin=json.dumps(r)) == (0, rotate.compact_act(r)), r
        assert ga("compact-line", stdin=json.dumps(r)) == (0, rotate.compact_line(r)), r
        assert ga("warn-line", stdin=json.dumps(r)) == (0, rotate.warn_line(r)), r


def test_owner_turn_is_the_same():
    for p in ["hello", "", "   ", "  <task-notification x>", "<system-reminder>a", "<cross-session-message", "[SYSTEM NOTIFICATION] z",
              "<ci-monitor-event>", "<side-sessions-event", "text <system-reminder>", "<task", "\n\n<system-reminder>q"]:
        code, out = ga("owner-turn", p)
        want = rotate.owner_turn({"prompt": p})
        assert (code == 0) == want and out == ("yes" if want else "no"), repr(p)


def test_rule_present_and_lifecycle_rule_are_the_same(tmp_path):
    from fieldkit.lifecycle import protocol
    files = {"a": rotate.RULE_BEGIN + "\nx", "b": "nothing", "c": protocol.RULE_BEGIN, "d": rotate.RULE_BEGIN + protocol.RULE_BEGIN}
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    for name in list(files) + ["missing"]:
        f = tmp_path / name
        assert (ga("rule-present", f)[0] == 0) == rotate.rule_present(f), name
        assert (ga("lifecycle-rule", f)[0] == 0) == rotate._has_lifecycle_rule(f), name


def test_meter_file_is_the_same(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path))
    for p in ["/a/b/abc123.jsonl", "/a/brain/conv-9/.system_generated/logs/transcript.jsonl", "x.jsonl"]:
        code, out = ga("meter-file", tmp_path, p)
        assert code == 0 and Path(out) == rotate._meter_file(p), p


def test_fresh_meter_is_the_same():
    code, out = ga("fresh-meter")
    assert code == 0 and json.loads(out) == rotate._fresh_meter()


def test_load_meter_is_the_same(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path))
    src = tmp_path / "s1.jsonl"
    m = rotate._fresh_meter()
    m["read"] = {"off": 12, "seen": {"b", "a", "c"}}
    m["usd"] = 1.5
    rotate._save_meter(src, m)
    code, out = ga("load-meter", rotate._meter_file(src))
    want = rotate._load_meter(src)
    got = json.loads(out)
    got["read"]["seen"] = set(got["read"]["seen"])
    assert code == 0 and got == want
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    assert ga("load-meter", bad)[0] == 3 and ga("load-meter", tmp_path / "none.json")[0] == 3
