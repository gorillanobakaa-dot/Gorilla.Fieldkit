"""G19.519: the commit check's cheap gates run as one program per group, with the hook's own words and exit codes."""
import subprocess
import sys

import pytest

from fieldkit.method import hookrun


def _step(rc, out="", **more):
    return dict({"name": "x", "call": lambda: (rc, out), "refuse": "pre-commit: refused"}, **more)


def _run(call):
    return call()


@pytest.mark.parametrize("step, names, want", [
    ({"staged": r"^skills/"}, ["skills/a/SKILL.md"], True),
    ({"staged": r"^skills/"}, ["fieldkit/cli.py"], False),
    ({"staged": r"^(AGENTS\.md|rules/CORE\.md)$"}, ["docs/AGENTS.md"], False),
    ({}, [], True),
    ({"needs": lambda: False}, ["a"], False),
    ({"needs": lambda: True, "staged": r"^a$"}, ["a"], True),
])
def test_g19_519_a_gate_runs_only_for_the_commit_it_is_about(step, names, want):
    assert hookrun.wanted(step, names) is want


def test_g19_519_the_first_refusal_ends_the_group_with_its_own_code(capsys):
    ran = []
    later = _step(0)
    later["call"] = lambda: ran.append("later") or (0, "")
    rc = hookrun.run_group([_step(0), _step(3, "why it failed\n", code=2), later], [], run=_run)
    out = capsys.readouterr().out
    assert rc == 2 and ran == []
    assert out == "why it failed\npre-commit: refused\n"


def test_g19_519_a_refusal_without_a_code_exits_one():
    assert hookrun.run_group([_step(7, "x")], [], run=_run) == 1


def test_g19_519_every_gate_passing_exits_zero_and_prints_nothing(capsys):
    assert hookrun.run_group([_step(0, "noise"), _step(0, "more")], [], run=_run) == 0
    assert capsys.readouterr().out == ""


def test_g19_519_a_step_marked_never_does_not_refuse_the_commit(capsys):
    seen = []
    rc = hookrun.run_group([_step(1, "line", never=True, then=seen.append)], [], run=_run)
    assert rc == 0 and seen == ["line"]


def test_g19_519_the_privacy_refusal_says_its_sentence_first(capsys):
    hookrun.run_group([_step(3, "2 finding(s)\n", first=True)], [], run=_run)
    assert capsys.readouterr().out == "pre-commit: refused\n2 finding(s)\n"


def test_g19_519_a_skipped_gate_is_not_called():
    def boom():
        raise AssertionError("called")
    step = {"name": "x", "call": boom, "refuse": "r", "staged": r"^skills/"}
    assert hookrun.run_group([step], ["fieldkit/cli.py"]) == 0


def test_g19_519_quiet_catches_a_child_programs_words_and_gives_the_screen_back(capfd):
    def call():
        print("from python")
        subprocess.run([sys.executable, "-c", "print('from a child')"], check=True)
        return 3
    rc, text = hookrun.quiet(call)
    print("after")
    out = capfd.readouterr().out
    assert rc == 3
    assert "from python" in text and "from a child" in text
    assert out.strip() == "after"


@pytest.mark.parametrize("call, want", [
    (lambda: None, 0),
    (lambda: 0, 0),
    (lambda: sys.exit(2), 2),
    (lambda: sys.exit("words"), 1),
    (lambda: 1 / 0, 1),
])
def test_g19_519_a_gate_that_exits_or_breaks_is_counted_as_its_code(call, want):
    rc, text = hookrun.quiet(call)
    assert rc == want


def test_g19_519_a_broken_gate_shows_its_error():
    rc, text = hookrun.quiet(lambda: 1 / 0)
    assert rc == 1 and "ZeroDivisionError" in text


def test_g19_519_the_groups_keep_the_hooks_gates_order_and_codes():
    head = [s["name"] for s in hookrun.GROUPS["head"]]
    tail = [s["name"] for s in hookrun.GROUPS["tail"]]
    assert head == ["merge driver", "docs assign", "cards rationale", "identity", "mutate staged", "one master plan"]
    assert tail == ["skills", "rules size", "built in", "repair health", "privacy"]
    by = {s["name"]: s for g in hookrun.GROUPS.values() for s in g}
    assert by["identity"]["code"] == 2 and "stranger's email" in by["identity"]["refuse"]
    assert by["privacy"]["first"] and "privacy findings" in by["privacy"]["refuse"]
    assert by["merge driver"]["never"]
    assert by["identity"]["call"] is hookrun._identity   # the gate really runs the identity check, not a stand-in that passes
    assert not by["identity"].get("never") and not by["privacy"].get("never")   # both still refuse the commit
    assert all(s.get("never") or s["refuse"].startswith("pre-commit: ") for s in by.values())


def test_g19_519_a_wrong_word_is_bad_usage():
    assert hookrun.main(["middle"]) == 2
    assert hookrun.main([]) == 2


def test_g19_519_the_second_list_gate_calls_plan_master_check(monkeypatch):
    from fieldkit import cli
    seen = []
    monkeypatch.setattr(cli, "main", lambda argv: seen.append(argv) or 0)
    step = next(s for s in hookrun.GROUPS["head"] if s["name"] == "one master plan")
    assert step["call"]() == 0
    assert seen == [["plan", "master", "check"]]


def test_the_hook_starts_one_program_per_gate_group():
    """G19.518 step 5: the commit hook runs its cheap gates through hookrun, never one Python start per gate."""
    import pathlib
    text = (pathlib.Path(__file__).resolve().parents[1] / "hooks" / "pre-commit").read_text(encoding="utf-8")
    assert text.count("fieldkit.method.hookrun head") == 1
    assert text.count("fieldkit.method.hookrun tail") == 1
    for old in ("-m fieldkit docs assign", "-m fieldkit mutate --staged", "-m fieldkit privacy scan",
                "-m fieldkit integration check", "-m fieldkit plan master check", "-m fieldkit.method.identity"):
        assert old not in text


def test_g19_518_the_hook_has_no_more_python_start_sites_than_written_down():
    """G19.518 step 5: a ceiling on the places the commit hook starts Python (29 on 2026-12-28, after step 2)."""
    import pathlib
    text = (pathlib.Path(__file__).resolve().parents[1] / "hooks" / "pre-commit").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    assert code.count('"$PY"') <= 29
