"""G17.29 wave 4, group 8: rotate facts in gorilla-audit answers the same as _facts of the old Python in
fieldkit/tokens/rotate.py, on the same transcript, line by line and in two reads (the second starts where the first stopped).
No owner data."""
import copy
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"

def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4i", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "rotate facts" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None

EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-8 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402

def ga(path, meter):
    r = subprocess.run([str(EXE), "rotate", "facts", str(path)], capture_output=True, text=True, encoding="utf-8", input=json.dumps(meter))
    return r.returncode, json.loads(r.stdout)

def j(**d):
    return json.dumps(d) + "\n"

PR = "https://github.com/some-org/the_repo.x/pull/123"
LINES = [
    j(type="user", cwd="/w/a", gitBranch="topic", entrypoint="cli", timestamp="2026-12-22T01:00:00Z",
      message={"content": "<system-reminder>hidden</system-reminder> do the job please"}),
    j(type="assistant", timestamp="2026-12-22T01:00:05Z", message={"stop_reason": "end_turn", "model": "claude-sonnet-5-5", "content": "see " + PR}),
    "not json\n",
    "[1, 2]\n",
    j(type="user", isSidechain=True, cwd="/other", message={"content": "sub task"}),
    j(type="user", message={"content": [{"type": "text", "text": "second"}, {"type": "image"}, {"type": "text", "text": "words"}]}),
    j(type="system", subtype="compact_boundary", compactMetadata={"preTokens": 91000}, timestamp="2026-12-22T01:05:00Z"),
    j(type="system", subtype="compact_boundary", compactMetadata={"preTokens": "x"}),
    j(type="system", subtype="compact_boundary"),
    j(type="assistant", message={"stop_reason": None, "model": ""}),
    j(type="tool_result", content="pushed abc1234 (2 commits) to origin/feat/x (1 commit(s)); " + PR + " done"),
    j(type="tool_result", content='pushed abc1234def to origin/b "quoted" ' + PR + "/9"),
    j(type="tool_result", content="pushed abc123 to origin/short https://github.com/o/r/pull/1"),
    j(type="tool_result", content="pushed " + "a" * 41 + " to origin/x https://github.com/o/r/pull/2"),
    j(type="tool_result", content="xpushed abc1234 to origin/x https://github.com/o/r/pull/3 and https://github.com/p/q/pull/4"),
    j(type="tool_result", content="pushed abc1234 to origin/" + "z" * 290 + " https://github.com/o/r/pull/5"),
    j(type="tool_result", content="pushed abc1234 " + "y" * 150 + " to origin/x https://github.com/o/r/pull/6 pushed deadbeef to origin/q https://github.com/o/r/pull/7"),
    j(type="tool_result", content="see https://github.com/a.b/c-d/pull/42x and https://github.com/a/b/pulls/1 and https://github.com/a//pull/1"),
    j(type="user", message={"content": "task already set"}),
    j(type="assistant", message={"stop_reason": "tool_use", "model": "claude-opus-5-6"}, timestamp="2026-12-22T02:00:00Z", isSidechain=False),
]

def _both(tmp_path, text_a, text_b=None):
    f = tmp_path / "t.jsonl"
    f.write_bytes(text_a.encode("utf-8"))
    mine, theirs = rotate._fresh_meter(), rotate._fresh_meter()
    for step in (1, 2):
        rotate._facts(f, theirs)
        code, got = ga(f, mine)
        want = json.loads(json.dumps(theirs))
        assert code == 0 and got == want, (step, got, want)
        mine = got
        if text_b is None:
            break
        f.write_bytes((text_a + text_b).encode("utf-8"))

def test_facts_are_the_same(tmp_path):
    _both(tmp_path, "".join(LINES))

def test_facts_are_the_same_in_two_reads_and_with_a_half_line(tmp_path):
    first = "".join(LINES[:9]) + j(type="user", message={"content": "late"})[:-12]      # the last line is not finished
    _both(tmp_path, first, "".join(LINES[9:]))

def test_facts_are_the_same_for_a_long_first_task_and_bad_bytes(tmp_path):
    f = tmp_path / "t.jsonl"
    f.write_bytes(j(type="user", message={"content": "w" * 2500}).encode() + b'{"type": "user", "message": {"content": "\xff\xfe"}}\n'
                  + j(type="user", cwd="/z").encode())
    theirs = rotate._fresh_meter()
    rotate._facts(f, theirs)
    code, got = ga(f, rotate._fresh_meter())
    assert code == 0 and got == json.loads(json.dumps(theirs))
    assert len(got["task"]) == 2000
    assert ga(tmp_path / "missing.jsonl", rotate._fresh_meter())[1] == json.loads(json.dumps(rotate._fresh_meter()))
