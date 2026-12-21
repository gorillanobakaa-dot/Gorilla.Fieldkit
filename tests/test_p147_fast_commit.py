"""P147: a small guarded commit paid 1.8 min (a full privacy scan in every new worktree, 78 tree walks in the docs
map check) and repeated the same standing warnings on every commit."""
from fieldkit.core import preflight, privacy
from fieldkit.gdocs import groups


def _tree(root, text):
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.txt").write_text(text, encoding="utf-8")
    return root


def test_privacy_clean_verdict_travels_to_a_fresh_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    a = _tree(tmp_path / "wt1", "nothing private here\n")
    b = _tree(tmp_path / "wt2", "nothing private here\n")
    assert privacy.scan_path(a, terms=["zebracorn"]) == {}

    def boom(*a, **k):
        raise AssertionError("an unchanged file in a second checkout was scanned again")
    monkeypatch.setattr(privacy, "scan_text", boom)
    assert privacy.scan_path(b, terms=["zebracorn"]) == {}


def test_privacy_changed_content_is_still_scanned(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    assert privacy.scan_path(_tree(tmp_path / "wt1", "clean\n"), terms=["zebracorn"]) == {}
    found = privacy.scan_path(_tree(tmp_path / "wt2", "a zebracorn line\n"), terms=["zebracorn"])
    assert found, "same path, different bytes: must be read and found"


def test_docs_coverage_walks_the_tree_once(tmp_path, monkeypatch):
    for n in ("a", "b", "c"):
        (tmp_path / n).mkdir()
        (tmp_path / n / "m.py").write_text("", encoding="utf-8")
    real, calls = groups.all_py, []
    monkeypatch.setattr(groups, "all_py", lambda pkg=None: calls.append(1) or real(pkg))
    gs = [{"name": n, "sources": [f"{n}/*.py"]} for n in ("a", "b", "c")]
    assert groups.coverage(gs, tmp_path)["ok"]
    assert len(calls) == 1


def test_guard_says_a_standing_warning_once_a_day(tmp_path, monkeypatch):
    monkeypatch.setattr(preflight, "_said_path", lambda: tmp_path / "said.json")
    n = {"v": 109}
    monkeypatch.setattr(preflight, "_checks", lambda steps=None: [("scratch", lambda ctx: ("warn", f"scratch: {n['v']} stale"))])
    monkeypatch.setattr(preflight, "_prime", lambda steps=None: None)
    now = {"t": 1_000_000.0}
    out = []
    run = lambda: preflight.run("commit", "test", say=out.append, steps=["x"], clock=lambda: now["t"],
                                repeat_s=preflight.REPEAT_S)
    r1 = run()
    assert any("109 stale" in l for l in out)
    out.clear()
    n["v"] = 110
    r2 = run()
    assert not any("stale" in l for l in out if "preflight:" in l)
    assert "1 standing warning" in out[-1]
    assert r1["lines"] and r2["lines"], "the result still carries every warning"
    out.clear()
    now["t"] += preflight.REPEAT_S + 1
    run()
    assert any("110 stale" in l for l in out)
