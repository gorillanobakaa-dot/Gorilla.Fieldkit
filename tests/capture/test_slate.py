import os
import time

from fieldkit.capture import slate


def _tree(tmp_path):
    root = tmp_path / "scratch"
    (root / "old").mkdir(parents=True)
    (root / "old" / "a.py").write_text("x")
    (root / "new").mkdir()
    (root / "new" / "b.sh").write_text("x")
    old = time.time() - 7200
    os.utime(root / "old" / "a.py", (old, old))
    return [{"agent": "T", "path": str(root), "wipe": True, "why": ""}]


def test_survey_counts_scripts_and_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(slate, "roots", lambda: _tree(tmp_path))
    row = slate.survey()[0]
    assert (row["scripts"], row["files"], row["items"]) == (2, 2, 2)
    assert str(tmp_path / "scratch") in "\n".join(slate.render([row], 0))


def test_wipe_keeps_recent_and_refuses_agents(tmp_path, monkeypatch):
    monkeypatch.setattr(slate, "roots", lambda: _tree(tmp_path))
    out = slate.wipe(slate.survey(), True, real=False)
    assert out["refused"] and not out["applied"]
    assert [os.path.basename(i["path"]) for i in out["go"]] == ["old"]
    assert "last hour" in out["keep"][0]["reason"]


def test_wipe_recycles_only_old(tmp_path, monkeypatch):
    monkeypatch.setattr(slate, "roots", lambda: _tree(tmp_path))
    monkeypatch.setattr(slate.Path, "home", lambda: tmp_path)
    got = []
    out = slate.wipe(slate.survey(), True, recycle=lambda p: got.append(p) or {"ok": True}, real=True)
    assert out["applied"] and len(got) == 1 and got[0].endswith("old")
