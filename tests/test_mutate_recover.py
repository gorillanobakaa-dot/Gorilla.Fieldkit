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


def _note(tmp_path, monkeypatch, **who):
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    f = tmp_path / "rule.py"
    f.write_text("ok = True\n", encoding="utf-8")
    original = f.read_bytes()
    note = mu._journal_file(f)
    note.parent.mkdir(parents=True)
    note.write_text(json.dumps({"file": str(f.resolve()), "original": base64.b64encode(original).decode(), **who}))
    f.write_text("ok = False\n", encoding="utf-8")
    return f, note, original


def test_a_live_run_is_left_alone(tmp_path, monkeypatch):
    import os
    f, note, _ = _note(tmp_path, monkeypatch, pid=os.getpid(), started=mu._proc_start(os.getpid()))
    assert mu.recover() == []
    assert f.read_text(encoding="utf-8") == "ok = False\n" and note.exists()


def test_a_dead_run_is_restored(tmp_path, monkeypatch):
    import subprocess
    c = subprocess.Popen([sys.executable, "-c", "pass"])
    c.wait()
    f, note, original = _note(tmp_path, monkeypatch, pid=c.pid, started=1.0)
    assert mu.recover() == [str(f.resolve())]
    assert f.read_bytes() == original and not note.exists()


def test_a_reused_pid_is_not_mistaken_for_the_run(tmp_path, monkeypatch):
    import os
    f, note, original = _note(tmp_path, monkeypatch, pid=os.getpid(), started=1.0)
    assert mu.recover() == [str(f.resolve())] and f.read_bytes() == original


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


def test_a_line_broken_on_purpose_is_never_committed(tmp_path, monkeypatch, capsys):
    """2026-12-22: a commit made while a mutate run was testing pushed the broken line."""
    import subprocess
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    repo = tmp_path / "r"
    repo.mkdir()

    def git(*a):
        subprocess.run(["git", "-c", "core.autocrlf=false", *a], cwd=repo, check=True, capture_output=True)
    git("init", "-q")
    f = repo / "x.py"
    f.write_bytes(b"ok = 1\n")
    git("add", "x.py")
    seen = []

    def while_testing(test, cwd, timeout):
        seen.append(mu.staged_now(repo))               # staged before the run: the good line, may be committed
        git("add", "x.py")
        seen.append(mu.staged_now(repo))               # staged during the run: the broken line
        monkeypatch.chdir(repo)
        seen.append(mu.main(["--staged"]))
        return False, "caught"
    monkeypatch.setattr(mu, "run_test", while_testing)
    assert mu.mutate_once(f, "ok = 1", "ok = 2", ["t"])["verdict"] == "caught"
    assert seen == [[], ["x.py"], 1] and "NEXT:" in capsys.readouterr().out
    git("add", "x.py")
    assert mu.staged_now(repo) == []                   # the run ended: nothing to refuse
