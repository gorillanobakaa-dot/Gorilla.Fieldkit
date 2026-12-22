"""G17.29 wave 5: handoff, harvest, capture, roundup and teach run from gorilla-audit (Rust) with the same answers
as the old Python readers, field by field, on a fixture log (no owner data)."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "handoff_w5"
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
        if c and subprocess.run([str(c), "help", "teach"], capture_output=True, text=True).stdout.count("teach propose"):
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-5 verbs is not here (fieldkit emerge run gorilla-audit)")

def rust(*args):
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr

def _load(p):
    return yaml.safe_load(Path(p).read_text(encoding="utf-8"))

HOME = "/srv/demo"

def test_teach_propose_gives_the_same_drafts_field_by_field(tmp_path):
    from fieldkit.teach import propose
    a, b = tmp_path / "py", tmp_path / "rs"
    res = propose.write(FIX / "teaching.md", a, home=HOME)
    code, out, err = rust("teach", "propose", FIX / "teaching.md", "--out", b, "--home", HOME, "--format", "json")
    assert code == 0, out + err
    got = json.loads(out.splitlines()[0])
    assert {k: got[k] for k in ("commands", "failed", "stages", "signatures", "cards")} == {k: res[k] for k in ("commands", "failed", "stages", "signatures", "cards")}
    for f in ("pipeline-draft.yaml", "signatures-draft.yaml", "cards-draft.yaml"):
        assert _load(b / f) == _load(a / f), f
    assert (b / "PROPOSAL.md").read_text(encoding="utf-8") == (a / "PROPOSAL.md").read_text(encoding="utf-8")
    assert res["failed"] == 2 and res["cards"] == 2      # the fixture really holds failures and two repeated programs (pytest, tool.sh)

def test_teach_propose_name_and_refusals(tmp_path):
    from fieldkit.teach import propose
    a, b = tmp_path / "py", tmp_path / "rs"
    propose.write(FIX / "teaching.md", a, name="my-run", home=HOME)
    assert rust("teach", "propose", FIX / "teaching.md", "--out", b, "--name", "my-run", "--home", HOME)[0] == 0
    assert _load(b / "pipeline-draft.yaml") == _load(a / "pipeline-draft.yaml")
    assert rust("teach", "propose", tmp_path / "nope.md", "--out", b)[0] == 1
    empty = tmp_path / "e.md"
    empty.write_text("nothing here\n", encoding="utf-8")
    assert rust("teach", "propose", empty, "--out", b)[0] == 1
    assert rust("teach", "propose")[0] == 2

@pytest.mark.parametrize("cmd", ["cd /x/y && git status", "A=1 B=2 pytest -q", "echo hi | tail -1", "cd a&&cd b && make -j4", "~/bin/t.sh x", "ls", "true; true", "  ", "FOO=bar", "x || y"])
def test_program_word_is_the_same(cmd, tmp_path):
    from fieldkit.teach import propose
    log = tmp_path / "l.md"
    log.write_text(f"### 2026-10-14 09:00:01  $ {cmd}\n```text\nsome output line here\n```\nexit=0\n", encoding="utf-8")
    a, b = tmp_path / "py", tmp_path / "rs"
    propose.write(log, a, home=HOME)
    rust("teach", "propose", log, "--out", b, "--home", HOME)
    assert _load(b / "pipeline-draft.yaml") == _load(a / "pipeline-draft.yaml")

def _transcript(tmp_path):
    L = [{"timestamp": "2026-10-14T09:00:01Z", "message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "git status\n", "description": "st"}}]}},
         {"timestamp": "2026-10-14T09:00:02Z", "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": [{"type": "text", "text": "clean \u00e9"}]}]}},
         {"timestamp": "2026-10-14T09:00:03Z", "message": {"content": [{"type": "tool_use", "id": "b", "name": "PowerShell", "input": {"command": "ls   -la /x"}}]}},
         {"timestamp": "2026-10-14T09:00:04Z", "message": {"content": [{"type": "tool_result", "tool_use_id": "b", "is_error": True, "content": "x" * 50}]}},
         {"timestamp": "2026-10-14T09:00:05Z", "message": {"content": "plain words are left out"}}]
    p = tmp_path / "session.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in L) + "\nnot json\n", encoding="utf-8")
    return p

def _same_but_the_clock(a, b):
    drop = lambda t: [l for l in t.replace("\r\n", "\n").split("\n") if not l.startswith("Written by")]
    return drop(a) == drop(b)

@pytest.mark.parametrize("flags,kw", [([], {}), (["--max-chars", "20"], {"max_chars": 20}), (["--since", "2026-10-14T09:00:02"], {"since": "2026-10-14T09:00:02"}),
                                      (["--tools", "Bash"], {"tools": ("Bash",)}), (["--title", "My log"], {"title": "My log"})])
def test_teach_log_is_the_same_text(tmp_path, flags, kw):
    from fieldkit import teach
    src = _transcript(tmp_path)
    recs = teach.calls(str(src), **{k: v for k, v in kw.items() if k in ("since", "tools")})
    want = teach.render(recs, kw.get("title", "Teaching log"), str(src), max_chars=kw.get("max_chars", 4000))
    out = tmp_path / "rs.md"
    code, o, e = rust("teach", src, "--out", out, *flags)
    assert code == 0, o + e
    assert _same_but_the_clock(out.read_text(encoding="utf-8"), want)

def test_teach_log_json_counts_and_refusals(tmp_path):
    src = _transcript(tmp_path)
    code, out, _ = rust("teach", src, "--out", tmp_path / "l.md", "--format", "json")
    got = json.loads(out.splitlines()[0])
    assert code == 0 and got["commands"] == 2 and got["failed"] == 1 and got["ok"] is True
    assert rust("teach", tmp_path / "nope.jsonl", "--out", tmp_path / "x.md", "--home", tmp_path)[0] == 1
    assert rust("teach", src)[0] == 2
