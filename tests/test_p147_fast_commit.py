"""P147: a small guarded commit paid 1.8 min (a full privacy scan in every new worktree, 78 tree walks in the docs
map check) and repeated the same standing warnings on every commit."""
import json
import os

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


def _boom(*a, **k):
    raise AssertionError("an unchanged file was scanned again")


def test_a_scan_by_another_scanner_version_forgets_nothing(tmp_path, monkeypatch):
    """2026-12-24: work folders carried 5 versions of the scanner and one memory: every commit paid 151 s."""
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    a, real = _tree(tmp_path / "wt1", "nothing private here\n"), privacy.scan_text
    assert privacy.scan_path(a, terms=["zebracorn"]) == {}
    assert privacy.scan_path(a, terms=["other"]) == {}, "another question, its own memory"
    monkeypatch.setattr(privacy, "scan_text", _boom)
    assert privacy.scan_path(a, terms=["zebracorn"]) == {}
    monkeypatch.setattr(privacy, "scan_text", real)
    (a / "pkg" / "a.txt").write_text("nothing? a third one here\n", encoding="utf-8")
    assert privacy.scan_path(a, terms=["third"]), "a new question is answered by reading, never from another memory"


def test_line_ends_of_the_scanner_are_not_a_new_version(tmp_path, monkeypatch):
    seen = set()
    for ends in (b"\n", b"\r\n"):
        f = tmp_path / "scanner.py"
        f.write_bytes(b"a" + ends + b"b" + ends)
        monkeypatch.setattr(privacy, "__file__", str(f))
        seen.add(privacy._fingerprint(["x"], {}))
    f.write_bytes(b"a\nc\n")
    assert len(seen) == 1 and privacy._fingerprint(["x"], {}) not in seen


def test_only_the_newest_memories_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    (tmp_path / "other.json").write_text("{}", encoding="utf-8")
    for n in range(privacy.VERSIONS_KEPT + 3):
        privacy._save_clean(f"{n:064d}"[::-1], {})
        f = privacy._version_path(f"{n:064d}"[::-1])
        os.utime(f, (1000 + n, 1000 + n))
    left = sorted(tmp_path.glob("cache-*.json"))
    assert len(left) == privacy.VERSIONS_KEPT and f in left, left
    assert (tmp_path / "other.json").exists()


def test_a_new_private_word_reads_every_file_again(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    a, real, read = _tree(tmp_path / "wt1", "one\n"), privacy.scan_text, []
    (a / "b.txt").write_text("two\n", encoding="utf-8")
    monkeypatch.setattr(privacy, "scan_text", lambda *k, **kw: read.append(1) or real(*k, **kw))
    privacy.scan_path(a, terms=["zebracorn"])
    privacy.scan_path(a, terms=["zebracorn"])
    assert len(read) == 2
    privacy.scan_path(a, terms=["zebracorn", "newword"])
    assert len(read) == 4


def test_a_broken_memory_means_scan_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    monkeypatch.delenv("FIELDKIT_PRIVACY_FULL", raising=False)
    a, terms = _tree(tmp_path / "wt1", "a zebracorn line\n"), ["zebracorn"]
    fp = privacy._fingerprint(terms, {})
    stamp = privacy._stamp(a / "pkg" / "a.txt")
    whole = json.dumps({"fp": fp, "files": {str(a / "pkg" / "a.txt"): stamp}, "sums": []})
    # another version's answers under this version's name are not this version's answers either
    for text in (whole[:-9], "", "[]", whole.replace(fp, fp[:16] + "0" * 48)):
        privacy._version_path(fp).write_text(text, encoding="utf-8")
        assert privacy.scan_path(a, terms=terms), text[:40]


def test_two_scans_at_once_leave_a_whole_memory(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy, "_clean_path", lambda: tmp_path / "cache.json")
    fp, real, inside = "a" * 64, os.replace, []

    def second_scan_ends_first(src, dst):
        if not inside:
            inside.append(1)
            with monkeypatch.context() as m:
                m.setattr(os, "getpid", lambda: 4242)
                privacy._save_clean(fp, {"two": [2, 2]}, ["sum2"])
        real(src, dst)
    monkeypatch.setattr(os, "replace", second_scan_ends_first)
    privacy._save_clean(fp, {"one": [1, 1]}, ["sum1"])
    assert privacy._load_cache(fp) == ({"one": [1, 1]}, ["sum1"]), "whole, and only what a scan proved"
    privacy._save_clean(fp, {}, ["sum3"])
    assert privacy._load_cache(fp)[1] == ["sum1", "sum3"]
    assert not list(tmp_path.glob("*.tmp"))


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
