"""No new Fieldkit code starts a program per item of a loop (2026-12-07: about 410 terminal windows from one loop)."""
import pytest
import yaml

from fieldkit import loop_gate as gate

HEAD = "import subprocess\nfrom fieldkit import proc as fkproc\n"


def test_fieldkit_has_no_new_loop():
    allow = yaml.safe_load(gate.ALLOW.read_text(encoding="utf-8"))
    bad = gate.check(gate.scan_tree(), allow)
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("code", [
    "def f(files):\n    for p in files:\n        fkproc.run(['lint', p])\n",
    "def f(files):\n    return [subprocess.run(['lint', str(p)]) for p in files]\n",
    "def f(d):\n    for p in d.rglob('*.py'):\n        cmd = ['lint', str(p)]\n        if p:\n            fkproc.Popen(cmd)\n",
    "def f(files):\n    for i, p in enumerate(files):\n        with open(p) as h:\n            fkproc.check_output(['x', p], stdin=h)\n",
])
def test_a_program_per_item_is_found(code):
    assert [fn for fn, _ in gate.scan_source(HEAD + code)] == ["f"]


@pytest.mark.parametrize("code", [
    "def f(files):\n    fkproc.run(['lint', *files])\n",
    "def f(files):\n    fkproc.run(['lint', *[str(p) for p in files]])\n",
    "def f():\n    for t in ('a', 'b'):\n        fkproc.run([t, '--version'])\n",
    "def f(n):\n    for _ in range(n):\n        fkproc.run(['status'])\n",
    "def f(files):\n    from fieldkit import many\n    many.run([['lint', p] for p in files])\n",
])
def test_one_call_for_all_is_fine(code):
    assert gate.scan_source(HEAD + code) == []


def test_allowance_needs_a_reason_and_a_use():
    found = {"a.py::f": [3]}
    assert gate.check(found, {"a.py::f": "the steps of one install in order"}) == []
    assert "starts a program" in gate.check(found, {})[0]
    assert "no reason" in gate.check(found, {"a.py::f": ""})[0]
    assert "not needed" in gate.check({}, {"a.py::f": "the steps of one install in order"})[0]


def test_an_aliased_subprocess_start_per_item_is_found():
    src = ("import subprocess as sp\nfrom subprocess import run as go\n"
           "def f(items):\n    for x in items:\n        sp.run([x])\n        go([x])\n")
    assert [line for _, line in gate.scan_source(src)] == [5, 6]
