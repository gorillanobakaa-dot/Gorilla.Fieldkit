"""fk learned: counts what a fake repository added in the days asked, from git alone."""
import os
import subprocess
from datetime import datetime, timedelta

import pytest

from fieldkit.method import learned

RULE = "rules:\n  - id: ci.first\n    dont: x\n"
RULE2 = RULE + "  - id: gate.second\n    dont: y\n"


def _git(root, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@example.org")
    if when:
        env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = when
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, env=env)


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    old = (datetime.now() - timedelta(days=10)).isoformat()
    _write(tmp_path, "fieldkit/method/dont.yaml", RULE)
    _write(tmp_path, "tests/test_old.py", "def test_old():\n    pass\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "old", when=old)
    _write(tmp_path, "fieldkit/method/dont.yaml", RULE2)
    _write(tmp_path, "projects/demo/cookbook.yaml",
           "procedures:\n  - id: p\n    steps:\n      - {id: D1, does: x, next: null}\n")
    _write(tmp_path, "tests/test_new.py", "def test_new_one():\n    pass\n")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "new")
    return tmp_path


def test_counts_only_what_the_days_asked_added(tmp_path):
    root = _repo(tmp_path)
    assert (root / "fieldkit/method/dont.yaml").read_text().count("- id:") == 2  # the case is there
    res = learned.learned(days=2, root=root)["kinds"]
    assert res["rules"]["total"] == 1 and res["rules"]["by_harness"] == {"gate": 1}
    assert res["steps"]["total"] == 1 and res["steps"]["by_harness"] == {"demo": 1}
    assert [x["name"] for x in res["tests"]["newest"]] == ["test_new_one"]
    wide = learned.learned(days=30, root=root)["kinds"]
    assert wide["rules"]["total"] == 2 and wide["tests"]["total"] == 2


def test_a_moved_test_is_not_new():
    text = "\x012026-12-26\n+++ b/tests/a.py\n-def test_x():\n+++ b/tests/b.py\n+def test_x():\n+def test_y():\n"
    got = learned.parse(text, learned.KINDS["tests"][1])
    assert [n for _d, _p, n in got] == ["test_y"]


def test_lines_end_with_a_next(tmp_path):
    out = learned.lines(learned.learned(days=2, root=_repo(tmp_path)))
    assert out[0].startswith("LEARNED in the last 2 days") and out[-1].startswith("NEXT:")


def test_a_failed_git_is_said(tmp_path):
    with pytest.raises(RuntimeError):
        learned.learned(days=2, root=tmp_path / "nowhere")
