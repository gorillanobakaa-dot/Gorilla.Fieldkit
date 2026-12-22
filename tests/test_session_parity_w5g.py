"""G17.29 wave 5 round 4: the Rust `capture requests | corrections | coverage | workflow` give the same answers as the
Python verbs (fieldkit/capture/cli.py) on a synthetic store and a synthetic home (no owner data)."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("w5f", ROOT / "tests" / "test_session_parity_w5f.py")
w5f = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w5f)
rust, py, EXE = w5f.rust, w5f.py, w5f.EXE
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit is not here (fieldkit emerge run gorilla-audit)")


@pytest.fixture
def world(tmp_path, monkeypatch):
    root, home = tmp_path / "cap", tmp_path / "home"
    w5f._make(root, healthy=True)
    cp = home / ".claude" / "projects"
    (cp / "p1").mkdir(parents=True)
    (cp / "p1" / "sess-a.jsonl").write_text('{"type": "tool_use", "id": "x1", "name": "Bash"}\n')
    (cp / "p1" / "sess-z.jsonl").write_text('{"type":"tool_use","name":"Read"}\n')
    (cp / "p2" / "sess-q" / "subagents").mkdir(parents=True)
    (cp / "p2" / "sess-q" / "subagents" / "agent-1.jsonl").write_text('{"type":"tool_use","id":"y","name":"Edit"}')
    (cp / "p2" / "sess-w.jsonl").write_text('{"type":"tool_use","name":"WRITE"}')
    (home / ".gemini" / "antigravity" / "conversations").mkdir(parents=True)
    (home / ".gemini" / "antigravity" / "conversations" / "c1.pb").write_text("x")
    for k, v in (("HOME", home), ("USERPROFILE", home), ("FIELDKIT_LINK_HOME", tmp_path / "nolink"), ("FIELDKIT_CAPTURE_DIR", root)):
        monkeypatch.setenv(k, str(v))
    return root


@pytest.mark.parametrize("js", [False, True])
def test_requests_same(world, js):
    from fieldkit.capture import cli
    want = py(cli.cmd_requests, json=js)
    code, out, err = rust("capture", "requests", "--dir", world, *(["--json"] if js else []))
    assert (code, out) == want, err


@pytest.mark.parametrize("js,strict,top", [(False, False, 10), (True, True, 3), (False, True, 1)])
def test_corrections_same(world, js, strict, top):
    from fieldkit.capture import cli
    want = py(cli.cmd_corrections, json=js, strict=strict, top=top)
    code, out, err = rust("capture", "corrections", "--dir", world, "--top", top, *(["--json"] if js else []), *(["--strict"] if strict else []))
    assert (code, out) == want, err


@pytest.mark.parametrize("js,strict", [(False, False), (True, True)])
def test_coverage_same(world, js, strict):
    from fieldkit.capture import cli
    want = py(cli.cmd_coverage, json=js, strict=strict)
    code, out, err = rust("capture", "coverage", "--dir", world, *(["--json"] if js else []), *(["--strict"] if strict else []))
    assert (code, out) == want, err
    assert want[0] == (3 if strict else 0) and "GAP" in want[1]


CASES = [("list", []), ("show", ["recipe-release"]), ("show", ["recipe-documents"]), ("show", ["nope"]), ("offer", ["please", "release", "it"]),
         ("offer", ["fa", "un", "raport"]), ("offer", ["raporteaza"]), ("offer", ["Raportează!"]), ("offer", ["xyzzy"]),
         ("offer", ["fix", "the", "documents", "readme"]), ("offer", ["debrief", "me", "plz"])]


@pytest.mark.parametrize("what,words", CASES)
@pytest.mark.parametrize("js", [False, True])
def test_workflow_same(world, what, words, js):
    from fieldkit.capture import cli
    want = py(cli.cmd_workflow, what=what, words=words, json=js)
    code, out, err = rust("capture", "workflow", what, *words, *(["--json"] if js else []))
    assert (code, out) == want, err


def test_intents_table_is_the_python_one():
    from fieldkit.capture import distill
    src = (ROOT / "rust" / "gorilla-audit" / "src" / "capture_w5b.rs").read_text(encoding="utf-8")
    for kind, words in distill.INTENTS:
        assert '("%s", &[%s])' % (kind, ", ".join('"%s"' % w for w in words)) in src


def test_help_names_the_verbs():
    code, out, _ = rust("help", "capture")
    assert code == 0 and all(v in out for v in ("requests", "corrections", "coverage", "workflow"))


@pytest.mark.parametrize("flag", ["--list", "--list-apps"])
@pytest.mark.parametrize("js", [False, True])
def test_clean_list_same(flag, js, capsys):
    from fieldkit.capture import profiles
    assert profiles.list_apps(as_json=js) == 0
    want = capsys.readouterr().out
    code, out, err = rust("capture", "clean", flag, *(["--json"] if js else []))
    assert (code, out) == (0, want), err
