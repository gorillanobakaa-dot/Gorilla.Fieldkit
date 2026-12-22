"""G17.29 wave 4, group 5: rotate zero-session, permanent-zero, said-dir, pr-cache-file, read-mark, successor, handover-call
in gorilla-audit answer the same as the old Python in fieldkit/tokens/rotate_stop.py and rotate.py. No owner data."""
import importlib.util
import json
import os
import socket
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4f", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "zero-session" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-5 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate, rotate_stop  # noqa: E402

def ga(*args, stdin=None, env=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith("FIELDKIT_")}
    e.update(env or {})
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin, env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")

NETS = {
    "session": "zero:\n  session: abcd1234-1111\n  station: claude:xxxxxxxx@other\n",
    "station": "zero:\n  station: 'claude:abcd1234@{host}'\n",
    "station-quoted": 'zero:\n  station: "claude:abcd1234@{host}"\n  epoch: 3\n',
    "other-host": "zero:\n  station: claude:abcd1234@elsewhere\n",
    "short-who": "zero:\n  station: claude:abcd@{host}\n",
    "no-at": "zero:\n  station: claude:abcd1234\n",
    "empty-block": "zero:\nother:\n  session: abcd1234-1111\n",
    "second-block": "zero:\nzero:\n  session: abcd1234-1111\n",
    "no-zero": "other:\n  session: abcd1234-1111\n",
    "tab": "zero:\t \n\tsession:\t\"abcd1234-1111\"\n",
    "crlf": "zero:\r\n  session: abcd1234-1111\r\n",
}

def test_zero_session_and_permanent_zero_are_the_same(tmp_path, monkeypatch):
    host = socket.gethostname()
    listed = tmp_path / "pz.json"
    listed.write_text(json.dumps({"transcripts": ["listed-1", "abcd1234-1111"]}), encoding="utf-8")
    for name, text in NETS.items():
        d = tmp_path / name
        d.mkdir()
        (d / "NET.yaml").write_bytes(text.format(host=host).encode())
        monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(d))
        for stem in ["abcd1234-1111", "abcd1234-9999", "zzzz", "abcd"]:
            want = rotate_stop.zero_session(stem, host)
            code, out = ga("zero-session", stem, "--host", host, env={"FIELDKIT_COORDINATION_DIR": str(d)})
            assert (out == "yes") is want and code == (0 if want else 3), (name, stem)
    d = tmp_path / "none"
    d.mkdir()
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(d))
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(listed))
    for stem in ["listed-1", "abcd1234-1111", "nobody"]:
        want = rotate_stop.permanent_zero(stem)
        code, out = ga("permanent-zero", stem, env={"FIELDKIT_COORDINATION_DIR": str(d), "FIELDKIT_PERMANENT_ZERO": str(listed)})
        assert (out == "yes") is want, stem
    monkeypatch.setenv("FIELDKIT_PERMANENT_ZERO", str(tmp_path / "missing.json"))
    assert rotate_stop.permanent_zero("listed-1") is False
    assert ga("permanent-zero", "listed-1", env={"FIELDKIT_COORDINATION_DIR": str(d), "FIELDKIT_PERMANENT_ZERO": str(tmp_path / "missing.json")}) == (3, "no")

def test_said_dir_and_pr_cache_file_are_the_same(tmp_path, monkeypatch):
    monkeypatch.delenv("FIELDKIT_ROTATE_DIR", raising=False)
    monkeypatch.setattr(rotate_stop, "_state_root", lambda *_a: tmp_path)
    assert Path(ga("said-dir", tmp_path)[1]) == rotate_stop._said_dir()
    assert Path(ga("pr-cache-file", tmp_path)[1]) == rotate._pr_cache_file()
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "r"))
    for verb, want in (("said-dir", rotate_stop._said_dir()), ("pr-cache-file", rotate._pr_cache_file())):
        assert Path(ga(verb, tmp_path, env={"FIELDKIT_ROTATE_DIR": str(tmp_path / "r")})[1]) == want

def test_read_mark_is_the_same(tmp_path):
    cases = {"ok": {"level": "OK", "t": 1.5}, "rot": {"level": "ROTATE", "how": "window", "owner": False}, "bad-level": {"level": "NOPE"}, "list": [1], "nolevel": {"a": 1}}
    for name, d in cases.items():
        f = tmp_path / (name + ".json")
        f.write_text(json.dumps(d), encoding="utf-8")
        try:
            want = rotate_stop.read_mark(f)
        except (OSError, ValueError):
            want = None
        code, out = ga("read-mark", f)
        assert (code == 3 and out == "invalid") if want is None else (code == 0 and json.loads(out) == want), name
    (tmp_path / "broken.json").write_text("{nope", encoding="utf-8")
    assert ga("read-mark", tmp_path / "broken.json") == (3, "invalid")
    assert ga("read-mark", tmp_path / "missing.json") == (3, "missing")

def test_successor_is_the_same(tmp_path, monkeypatch):
    rd = tmp_path / "rotate"
    (rd / "rotated").mkdir(parents=True)
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(rd))
    files = {"a": {"successor": "s2", "where": "w"}, "b": {"successor": ""}, "c": {"x": 1}, "d": [1, 2]}
    for k, d in files.items():
        (rd / "rotated" / f"{k}.json").write_text(json.dumps(d), encoding="utf-8")
    (rd / "rotated" / "e.json").write_text("{bad", encoding="utf-8")
    for k in ["a", "b", "c", "d", "e", "zz"]:
        want = rotate_stop._successor(k)
        code, out = ga("successor", k, env={"FIELDKIT_ROTATE_DIR": str(rd)})
        assert (code == 3 and out == "none") if want is None else (code == 0 and json.loads(out) == want), k

def test_handover_call_is_the_same():
    cases = [("bash", {"command": "fieldkit rotate handover --x"}), ("bash", {"command": "ls -la"}), ("powershell", {"CommandLine": "git status"}),
             ("run_command", {"commandLine": "gh pr create"}), ("bash", {"command": "git " + "pu" + "sh"}), ("bash", {}), ("bash", {"command": "echo fieldkit ships"}),
             ("write", {"file_path": "/a/b/PLAN.md"}), ("edit", {"file_path": "/a/HANDOFF.md"}), ("read", {"Path": "/a/rotate-1.md"}),
             ("read", {"TargetFile": "/a/rotate-1.txt"}), ("write", {"file_path": ""}), ("write", {}), ("grep", {"file_path": "/a/PLAN.md"}),
             ("mcp__ccd_session__start", {}), ("antigravity_start_session", {}), ("mcp_fieldkit_antigravity_start_session", {}), ("agent", {}),
             ("bash", {"command": "fieldkit  antigravity start-session"}), ("bash", {"command": "xfieldkit rotate"})]
    for tool, ti in cases:
        want = rotate_stop._handover_call(tool, ti)
        code, out = ga("handover-call", tool, stdin=json.dumps(ti))
        assert (out == "yes") is want and code == (0 if want else 3), (tool, ti)
