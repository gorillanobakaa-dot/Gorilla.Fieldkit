"""G18.19: a push gate whose findings belong to one file reads the files the push changed; CI reads them all.

Measured 2026-12-22 on a one-slot laptop: the push gate of a 4-file change took 54 s; no-console (12 s) and the loop
gate (7 s) each walked every file. Run: python -m pytest -q tests/test_push_gates_read_the_change.py
Mutations: tests/push_gates_read_the_change_mutations.yaml
"""
from pathlib import Path

import yaml

from fieldkit import loop_gate, no_console
from fieldkit.method import shippreflight as sp

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ROOT = Path(__file__).resolve().parent.parent
RAW = "import subprocess\n\n\ndef go():\n    subprocess.run(['x'])\n"
LOOP = "import subprocess\n\n\ndef go(files):\n    for f in files:\n        subprocess.run(['x', f])\n"
CLEAN = "def go():\n    return 1\n"


def tree(tmp_path, **files):
    for name, text in files.items():
        p = tmp_path / "fieldkit" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def test_the_console_gate_reads_only_the_changed_files(tmp_path):
    root = tree(tmp_path, **{"bad.py": RAW, "clean.py": CLEAN})
    assert no_console.scan_tree(root, allow={})[0], "the whole tree has a finding"
    assert no_console.scan_tree(root, allow={}, only={"fieldkit/clean.py"}) == ([], [])
    new, _ = no_console.scan_tree(root, allow={}, only={"fieldkit/bad.py"})
    assert new and "fieldkit/bad.py:go:subprocess.run" in new[0]


def test_the_console_gate_keeps_an_allowance_of_a_file_it_did_not_read(tmp_path):
    root = tree(tmp_path, **{"bad.py": RAW, "clean.py": CLEAN})
    allow = {"fieldkit/bad.py:go:subprocess.run": "a person runs it at a console",
             "fieldkit/gone.py:go:subprocess.run": "the file was deleted by this change"}
    assert no_console.scan_tree(root, allow=allow, only={"fieldkit/clean.py"}) == ([], [])
    # a deleted file is in the change: its allowance is stale, and said so
    assert no_console.scan_tree(root, allow=allow, only={"fieldkit/gone.py"}) == (
        [], ["fieldkit/gone.py:go:subprocess.run"])
    assert no_console.scan_tree(root, allow=allow)[1] == ["fieldkit/gone.py:go:subprocess.run"]


def test_the_loop_gate_reads_only_the_changed_files(tmp_path):
    root = tree(tmp_path, **{"bad.py": LOOP, "clean.py": CLEAN})
    assert list(loop_gate.scan_tree(root)) == ["fieldkit/bad.py::go"]
    assert loop_gate.scan_tree(root, only={"fieldkit/clean.py", "docs/X.md", "fieldkit/gone.py"}) == {}
    assert list(loop_gate.scan_tree(root, only={"fieldkit/bad.py"})) == ["fieldkit/bad.py::go"]


def test_the_loop_gate_keeps_an_allowance_of_a_file_it_did_not_read():
    allow = {"fieldkit/a.py::go": "one program per item is the job here", "fieldkit/b.py::go": "the same reason as for a"}
    assert loop_gate.check({}, allow, only={"fieldkit/c.py"}) == []
    assert loop_gate.check({}, allow, only={"fieldkit/a.py"}) == ["loop_allow.yaml: fieldkit/a.py::go is not needed any more, remove it"]
    assert len(loop_gate.check({}, allow)) == 2


def test_a_change_to_the_gate_or_its_allowances_reads_every_file(tmp_path):
    lst = tmp_path / "changed.txt"
    lst.write_text("fieldkit/a.py\nfieldkit\\b.py\n\n", encoding="utf-8")
    assert sp.read_changed(lst, no_console.WHOLE) == {"fieldkit/a.py", "fieldkit/b.py"}
    for name in (*no_console.WHOLE, *loop_gate.WHOLE):
        lst.write_text(f"fieldkit/a.py\n{name}\n", encoding="utf-8")
        whole = no_console.WHOLE if name in no_console.WHOLE else loop_gate.WHOLE
        assert sp.read_changed(lst, whole) is None, name
    assert sp.read_changed(tmp_path / "missing.txt", ()) is None, "a list that cannot be read: the whole tree"
    assert "fieldkit/no_console.py" in no_console.WHOLE and "fieldkit/proc_allow.yaml" in no_console.WHOLE
    assert "fieldkit/loop_gate.py" in loop_gate.WHOLE and "fieldkit/loop_allow.yaml" in loop_gate.WHOLE


class Done:
    returncode, stdout, stderr = 0, "", ""


def test_the_runner_gives_the_change_to_a_gate_that_asks_for_it(tmp_path):
    seen = {}

    def run(argv, **kw):
        seen[argv[1]] = (list(argv), Path(argv[-1]).read_text(encoding="utf-8") if "--changed" in argv else None)
        return Done()

    gates = [{"id": "narrow", "cmd": ["tool", "narrow"], "changed_arg": "--changed", "fix": "f", "when": ["*.py"]},
             {"id": "wide", "cmd": ["tool", "wide"], "fix": "f", "when": ["*.py"]}]
    rep = sp.preflight(tmp_path, gates=gates, files=["fieldkit/a.py", "b.py"], run=run)
    assert rep["ok"] and [r["id"] for r in rep["ran"]] == ["narrow", "wide"]
    argv, text = seen["narrow"]
    assert argv[:2] == ["tool", "narrow"] and argv[2] == "--changed" and text == "fieldkit/a.py\nb.py\n"
    assert not Path(argv[3]).exists(), "the list is removed when the gates are done"
    assert seen["wide"] == (["tool", "wide"], None)
    seen.clear()
    sp.preflight(tmp_path, gates=gates, files=["fieldkit/a.py"], everything=True, run=run)   # --all: every file
    assert seen["narrow"] == (["tool", "narrow"], None)


def test_a_rust_or_go_change_wakes_the_console_gate():
    """The console scan reads Python, Rust and Go; until 2026-12-22 only a Python change woke it before a push."""
    gate = next(g for g in sp.load() if g["id"] == "no-console")
    for changed in ("rust/gorilla-audit/src/main.rs", "go/cmd/tool/main.go", "fieldkit/x.py", "fieldkit/proc_allow.yaml"):
        assert sp.wakes(gate, [changed]), changed
    assert not sp.wakes(gate, ["docs/METHODS.md"])
    assert gate["reads"] == gate["when"]


def test_the_two_gates_ask_for_the_change_and_their_programs_take_it(tmp_path, capsys):
    gates = {g["id"]: g for g in yaml.safe_load((ROOT / "fieldkit/method/preflight.yaml").read_text(encoding="utf-8"))["gates"]}
    assert gates["no-console"].get("changed_arg") == "--changed" and gates["loop-gate"].get("changed_arg") == "--changed"
    one = tmp_path / "one.txt"
    one.write_text("fieldkit/many.py\ndocs/METHODS.md\n", encoding="utf-8")
    assert loop_gate.main(["--changed", str(one)]) == 0
    assert "the 2 changed file(s) only" in capsys.readouterr().out
    assert no_console.main([str(ROOT), "--changed", str(one)]) == 0
    from fieldkit import hog
    assert hog.main(["consoles", "--scan-repo", str(ROOT), "--changed", str(one)]) == 0
