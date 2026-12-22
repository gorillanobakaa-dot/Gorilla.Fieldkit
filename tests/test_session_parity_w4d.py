"""G17.29 wave 4, group 3: rotate title-of, worktree-branch, worktree-head in gorilla-audit answer the same as the old Python
readers in fieldkit/tokens/rotate.py, on the same fixtures. No owner data."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check_w4d", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and "worktree-head" in subprocess.run([str(c), "help", "rotate"], capture_output=True, text=True).stdout:
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the group-2 verbs is not here (fieldkit emerge run gorilla-audit)")

from fieldkit.tokens import rotate  # noqa: E402


def ga(*args, stdin=None):
    r = subprocess.run([str(EXE), "rotate", *map(str, args)], capture_output=True, text=True, encoding="utf-8", input=stdin)
    return r.returncode, r.stdout.replace("\r\n", "\n").rstrip("\n")




def test_title_of_is_the_same(tmp_path):
    def lines(*recs, pad=0):
        return "\n".join([json.dumps({"type": "user", "x": "y" * pad})] + [json.dumps(r) for r in recs]) + "\n"
    cases = {
        "last": lines({"type": "custom-title", "customTitle": "one"}, {"type": "custom-title", "customTitle": "two"}),
        "none": lines({"type": "user"}),
        "empty": lines({"type": "custom-title", "customTitle": ""}),
        "nokey": lines({"type": "custom-title"}),
        "broken-last": lines({"type": "custom-title", "customTitle": "keep"}) + '{"type": "custom-title", broken\n',
        "unicode": lines({"type": "custom-title", "customTitle": "t\u00eate"}),
    }
    for name, text in cases.items():
        f = tmp_path / (name + ".jsonl")
        f.write_text(text, encoding="utf-8")
        assert ga("title-of", f) == (0, rotate._title_from_transcript(str(f))), name
    assert ga("title-of", tmp_path / "missing.jsonl") == (0, "")


def test_worktree_branch_and_head_are_the_same(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    import os
    full = {**os.environ, **env}

    def git(*a):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, env=full)
    git("init", "-q", "-b", "topic")
    (repo / "f").write_text("x", encoding="utf-8")
    git("add", "f")
    git("-c", "commit.gpgsign=false", "commit", "-q", "-m", "m")
    other = tmp_path / "plain"
    other.mkdir()
    for folder in [repo, other, tmp_path / "missing"]:
        for verb, old in (("worktree-branch", rotate._worktree_branch), ("worktree-head", rotate._worktree_head)):
            want = old(str(folder))
            code, out = ga(verb, folder)
            assert (code, out) == ((0, want) if want else (3, "none")), (verb, folder)
    git("checkout", "-q", "--detach")
    assert ga("worktree-branch", repo)[0] == 3 and rotate._worktree_branch(str(repo)) is None
    assert ga("worktree-head", repo)[1] == rotate._worktree_head(str(repo))
