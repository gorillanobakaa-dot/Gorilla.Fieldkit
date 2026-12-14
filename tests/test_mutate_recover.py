"""A mutate run that is killed (timeout, SIGKILL, taskkill) leaves the mutated line in the file; the next run puts it
back (lesson 2026-12-11, G11.45). The journal lives outside the repository."""
import base64
import json
import sys

from fieldkit.method import mutate as mu


def test_killed_run_is_undone_by_the_next_one(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    f = tmp_path / "rule.py"
    f.write_text("ok = True\n", encoding="utf-8")
    original = f.read_bytes()
    note = mu._journal_file(f)                       # the state a killed run leaves: file mutated, journal still there
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({"file": str(f.resolve()), "original": base64.b64encode(original).decode()}))
    f.write_text("ok = False\n", encoding="utf-8")
    assert mu.recover() == [str(f.resolve())]
    assert f.read_bytes() == original and not note.exists()


def test_a_normal_run_leaves_no_journal(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    f = tmp_path / "rule.py"
    f.write_text("ok = True\n", encoding="utf-8")
    test = [sys.executable, "-I", "-c", "import sys; sys.exit(0 if 'True' in open(r'%s').read() else 1)" % f]
    r = mu.mutate_once(f, "True", "False", test)
    assert r["verdict"] == "caught" and f.read_text(encoding="utf-8") == "ok = True\n"
    assert not list((tmp_path / "j").glob("*.json"))


def test_the_journal_is_written_before_the_file_is_changed(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    f = tmp_path / "rule.py"
    f.write_text("ok = True\n", encoding="utf-8")
    seen = {}

    def spy(test, cwd=None, timeout=1800):
        seen["journal"] = mu._journal_file(f).exists()
        seen["mutated"] = "False" in f.read_text(encoding="utf-8")
        return True, ""

    monkeypatch.setattr(mu, "run_test", spy)
    mu.mutate_once(f, "True", "False", ["x"])
    assert seen == {"journal": True, "mutated": True}


def test_the_suite_gives_each_test_process_its_own_journal():
    """Parallel workers sharing one journal undid each other's swaps (main red 2026-12-14, autoadopt 'swap(s) survived')."""
    import os
    assert "fieldkit-test-mutate-journal-" in os.environ["FIELDKIT_MUTATE_JOURNAL"]
