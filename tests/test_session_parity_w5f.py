"""G17.29 wave 5 round 3: the Rust `capture verify | ledger | status | find` give the same answers as the Python verbs
(fieldkit/capture/cli.py over store.py) on a synthetic store (no owner data)."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "capture verify" in subprocess.run([str(c), "help", "capture"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 round-3 verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args, env=None):
    e = dict(os.environ)
    e.update({k: str(v) for k, v in (env or {}).items()})
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=e)
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


def py(fn, **kw):
    """Run a Python capture verb, -> (exit code, its output)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn(Namespace(**kw))
    return code, buf.getvalue()


OLD = "2026-01-01T00:00:00+00:00"


def _make(root, *, problems=False, healthy=False):
    from fieldkit.capture import store as st
    s = Store = st.Store(root)

    def rec(i, **kw):
        d = {"kind": "command", "command": f"git status {i}", "exit_code": 0, "session": "sess-a", "agent": "claude",
             "problem": "fix the build please", "timestamp": f"2026-12-01T10:00:{i:02d}+00:00"}
        d.update(kw)
        return d

    ids = []
    for i in range(6):
        eid = s.begin_event({"n": i}, "claude")
        iid, new = s.record(rec(i), event=eid)
        ids.append(iid)
    s.record(rec(0), event=s.begin_event({"n": "again"}, "claude"))               # the same content again: a counted repeat
    s.record(rec(1), event=s.begin_event({"n": "again2"}, "codex"))
    fail, _ = s.record(rec(10, command="pytest tests/a.py", exit_code=1, session="sess-b"))
    ok, _ = s.record(rec(11, command="pytest tests/a.py tests/b.py", exit_code=0, session="sess-b"))      # links the failure
    noise = ["<local-command-stdout>x</local-command-stdout>", "Another Claude session sent a message: <b>hello there</b>", "Tool loaded.", "[Request interrupted by user]",
             "Caveat: x", "This session is being continued from", "left in /tmp", "continue", "Okay!", "# Title\nbody", "You are a worker\nmore", "Read C:\\x\\y", "round 3 of it",
             "", None, "\n\n  # \n real line  ", "Another Claude session sent a message:   ", "<br> only tags </br>"]
    for j, p in enumerate(noise):
        s.record(rec(20 + j, problem=p, command=f"echo {j}", session=f"sess-{j % 3}"))
    big = s.record(rec(40, output="x" * 20000, command="cat big"))[0]
    big2 = s.record(rec(41, output="y" * 20000, command="cat big2"))[0]
    s.record({"kind": "file", "path": "/a/b.py", "text": "hello \u00e9\u4e2d \"q\" \\ \n tab\t", "session": "sess-c", "agent": "codex", "timestamp": "2026-12-01T11:00:00+00:00"})
    s.set_state(ids[0], "processing")
    s.set_state(ids[1], "tool", evidence="the test passed")
    s.set_state(ids[2], "promoted")                                                  # a final state with no evidence: unaccounted
    s.set_state(ids[3], "procedure", evidence={"file": "a.yaml", "n": 3})
    s.append("error", {"where": "test", "error": "boom"})
    s.rotate(s.state(), force=True)                                                  # the journal so far goes into a gzip segment
    s.record(rec(50, command="after the segment"))
    with s.tx() as stt:
        s._append_locked(stt, "state", {"item": ids[4], "state": "processing"}, ts=OLD)   # a worker that died long ago
    if healthy:
        s.set_state(ids[4], "raw")
    if problems:
        items = s.state()["items"]
        (Path(root) / "blobs" / items[big2]["output"]["blob"]).write_bytes(b"changed")      # a blob that does not match its hash
        (Path(root) / "blobs" / items[big]["output"]["blob"]).unlink()                      # a lost blob
        j = Path(root) / "journal.jsonl"
        j.write_bytes(j.read_bytes().replace(b"after the segment", b"after the segmenT", 1))   # an altered entry
        with open(j, "ab") as f:
            f.write(b"not json at all\n")
    return s, ids


def _strip_next(d):
    d = dict(d)
    d.pop("next", None)
    return d


def test_verify_same_on_a_healthy_store(tmp_path, monkeypatch):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    s, _ = _make(root, healthy=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    for js in (True, False):
        want = py(cli.cmd_verify, json=js)
        code, out, err = rust("capture", "verify", "--dir", root, *(["--json"] if js else []))
        assert (code, out) == want, err
    assert json.loads(rust("capture", "verify", "--dir", root, "--json")[1])["ok"] is True


def test_verify_same_problems_on_a_damaged_store(tmp_path, monkeypatch):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, problems=True, healthy=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    want = py(cli.cmd_verify, json=True)
    code, out, err = rust("capture", "verify", "--dir", root, "--json")
    assert want[0] == 3 and (code, json.loads(out)) == (3, json.loads(want[1])), err
    want = py(cli.cmd_verify, json=False)
    code, out, err = rust("capture", "verify", "--dir", root)
    assert (code, out) == want, err
    assert "PROBLEM" in out and "does not match its" in out and "not JSON" in out


@pytest.mark.parametrize("flags", [{}, {"strict": True}, {"closed": True}])
def test_ledger_same(tmp_path, monkeypatch, flags):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, problems=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    led = json.loads(rust("capture", "ledger", "--dir", root, "--json")[1])           # before the Python verb repairs the dead worker
    assert led["lost"] and led["unaccounted"] and led["stuck"] and led["outstanding"] and led["errors"] == 1 and led["deduplicated"] == 2
    kw = dict(peer=False, json=True, strict=False, closed=False)
    kw.update(flags)
    want = py(cli.cmd_ledger, **kw)
    code, out, err = rust("capture", "ledger", "--dir", root, "--json", *[f"--{k}" for k in flags])
    assert code == want[0], err
    assert json.loads(out) == json.loads(want[1])
    kw["json"] = False
    want = py(cli.cmd_ledger, **kw)
    code, out, err = rust("capture", "ledger", "--dir", root, *[f"--{k}" for k in flags])
    assert (code, out) == want, err


def test_status_same(tmp_path, monkeypatch):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, healthy=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    for js in (True, False):
        want = py(cli.cmd_status, peer=False, json=js)
        code, out, err = rust("capture", "status", "--dir", root, *(["--json"] if js else []))
        assert code == want[0] == 0, err
        assert (json.loads(out) == json.loads(want[1])) if js else out == want[1]


def test_status_leaves_a_crash_to_python(tmp_path):
    root = tmp_path / "cap"
    _make(root)                                              # a worker that died: Python requeues it first
    code, out, err = rust("capture", "status", "--dir", root)
    assert code == 3 and "dead worker" in err and out == ""


def test_store_size_same(tmp_path):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, healthy=True)
    (root / "spool.bad").write_bytes(b"a\nb\nc\n")
    code, out, err = rust("capture", "status", "--dir", root, "--json")
    assert code == 0, err
    assert json.loads(out)["size"] == cli.store_size(root)
    (root / "spool.bad.count").write_text("7", encoding="utf-8")
    assert json.loads(rust("capture", "status", "--dir", root, "--json")[1])["size"] == cli.store_size(root)


@pytest.mark.parametrize("words", [["git"], ["status", "GIT"], ["pytest"], ["hello", "\u00e9"], ["nothing-matches-this"], ["okay"], ["tool", "loaded"], ["after", "segment"]])
def test_find_same(tmp_path, monkeypatch, words):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, healthy=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    for js in (True, False):
        want = py(cli.cmd_find, words=words, json=js)
        code, out, err = rust("capture", "find", *words, "--dir", root, *(["--json"] if js else []))
        assert code == 0, err
        assert (json.loads(out) == json.loads(want[1])) if js else out == want[1]


def test_find_views_carry_the_clean_request(tmp_path):
    from fieldkit.capture import episodes, store as st
    root = tmp_path / "cap"
    _make(root, healthy=True)
    s = st.Store(root)
    state = s.state()
    code, out, err = rust("capture", "find", "echo", "--dir", root, "--json")
    assert code == 0, err
    got = {r["id"]: (r["request"], r["request_source"]) for r in json.loads(out)}
    assert len(got) >= 10
    for iid, pair in got.items():
        assert pair == episodes.clean_request(state["items"][iid].get("problem")), iid


def test_peer_is_not_built_yet_in_both(tmp_path, capsys, monkeypatch):
    from fieldkit.capture import cli
    root = tmp_path / "cap"
    _make(root, healthy=True)
    monkeypatch.setenv("FIELDKIT_CAPTURE_DIR", str(root))
    assert cli.cmd_ledger(Namespace(peer=True, json=True, strict=False, closed=False)) == 2
    assert "NOT BUILT YET: ledger --peer" in capsys.readouterr().err
    for verb in ("ledger", "status"):
        code, out, err = rust("capture", verb, "--peer", "--dir", root)
        assert code == 2 and out == "" and f"NOT BUILT YET: {verb} --peer" in err


def test_the_help_names_every_verb():
    code, out, _ = rust("help", "capture")
    assert code == 0 and all(f"capture {v}" in out for v in ("verify", "ledger", "status", "find"))
