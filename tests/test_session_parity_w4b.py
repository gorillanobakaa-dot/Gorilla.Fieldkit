"""G17.29 wave 4, group 1: rotate stem, ago-h, under, cell, user-text, is-archived in gorilla-audit answer the same as
the old Python readers in fieldkit/tokens/rotate.py, on the same fixtures. No owner data."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4b", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "is-archived" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-1 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402


def ga(*args, stdin=None):
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")


def test_stem_is_the_same():
    for p in ["/a/b/abc123.jsonl", "/a/brain/conv-9/.system_generated/logs/transcript.jsonl", "/a/logs/transcript.jsonl",
              "/a/x/rollout-1.2.jsonl", "/a/x/.hidden", "/a/x/noext", "/a/.system_generated/logs/transcript.jsonl", "abc.jsonl"]:
        assert ga("stem", p) == (0, rotate._stem(p)), p


def test_ago_h_is_the_same():
    now = 1_800_000_000.0
    for ts in ["2026-12-22T03:00:00Z", "2026-12-22T03:00:00.250+02:00", "2026-12-21T23:59:59-05:30", 1_799_990_000, "", None]:
        want = rotate._ago_h(ts, now)
        code, out = ga("ago-h", "" if ts is None else ts, now)
        assert code == 0
        assert (out == "none") if want is None else abs(float(out) - want) < 1e-6, ts


def test_under_is_the_same(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    other = tmp_path / "c"
    other.mkdir()
    for cwd, folder in [(tmp_path / "a" / "b", tmp_path / "a"), (tmp_path / "a", tmp_path / "a"), (other, tmp_path / "a"),
                        (tmp_path / "a" / "b" / ".." / "..", tmp_path / "a"), (tmp_path / "a" / "new" / "dir", tmp_path / "a"), ("", tmp_path)]:
        want = rotate._under(cwd, folder)
        code, out = ga("under", cwd, folder)
        assert (code == 0) == want and out == ("yes" if want else "no"), (cwd, folder)


def test_cell_is_the_same():
    for s in ["a  b\tc", "", "  ", "x|y | z", "one\ntwo", " lead and trail "]:
        assert ga("cell", s) == (0, rotate._cell(s)), repr(s)


def test_user_text_is_the_same():
    rem = "<system-reminder>skip me\nand me</system-reminder>"
    recs = [{"message": {"content": "hello " + rem + " world"}},
            {"message": {"content": [{"type": "text", "text": "a"}, {"type": "image"}, {"type": "text", "text": rem + "b "}]}},
            {"message": {"content": 5}}, {"message": {}}, {}, {"message": {"content": "  <system-reminder>x</system-reminder>  "}}]
    for d in recs:
        assert ga("user-text", stdin=json.dumps(d)) == (0, rotate._user_text(d)), d


def test_is_archived_is_the_same():
    gone = ["abcdef12-0000", "SHORT", "  ", "0123456789ab"]
    for sid in ["abcdef12-0000", "abcdef12", "ABCDEF12-0000-extra", "short", "SHORT", "abc", "", "0123456789", "zzzzzzzz", "01234567"]:
        want = rotate._is_archived(sid, gone)
        code, out = ga("is-archived", sid, *gone)
        assert (code == 0) == want, sid
    assert ga("is-archived", "x")[0] == 3 and rotate._is_archived("x", []) is False
