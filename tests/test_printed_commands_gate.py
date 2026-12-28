"""The push gate printed-commands: a command a changed file prints must exist (G19.464)."""
from types import SimpleNamespace

from fieldkit.core import cmdtree


def _run(listed):
    return lambda *a, **k: SimpleNamespace(returncode=0, stdout=listed, stderr="")


def test_a_changed_file_printing_a_dead_command_is_refused_and_named(tmp_path):
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "x.py").write_text('print("NEXT: fieldkit nosuchverb 5")\n', encoding="utf-8")
    (tmp_path / "fieldkit" / "ok.py").write_text('print("NEXT: fieldkit zero ack 5 --did X")\n', encoding="utf-8")
    said = cmdtree.printed_gate(tmp_path, run=_run("fieldkit/x.py\nfieldkit/ok.py\n"))
    assert said and "x.py:1" in said and "ok.py" not in said


def test_a_file_that_prints_only_real_commands_and_a_failed_git_read_pass(tmp_path):
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "ok.py").write_text('print("NEXT: fieldkit zero ack 5 --did X")\n', encoding="utf-8")
    assert cmdtree.printed_gate(tmp_path, run=_run("fieldkit/ok.py\n")) is None
    bad = lambda *a, **k: SimpleNamespace(returncode=128, stdout="", stderr="x")  # noqa: E731
    assert cmdtree.printed_gate(tmp_path, run=bad) is None
