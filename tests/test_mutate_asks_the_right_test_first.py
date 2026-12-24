"""G17.89: a proof asks the test that catches a row first, alone. A hint saves time; it never decides 'survived'."""
import pytest

from fieldkit.method import mutate as mu

CMD = ["python", "-m", "pytest", "-q", "-x", "--deselect", "tests/test_a.py::slow", "tests/test_a.py", "tests/test_b.py"]
ONE = "tests/test_a.py::test_one"
ALONE = ["python", "-m", "pytest", "-q", "-x", "--deselect", "tests/test_a.py::slow", ONE]


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A file with one rule, and a test command that is a table: which command fails while the rule is broken."""
    monkeypatch.setenv("FIELDKIT_MUTATE_JOURNAL", str(tmp_path / "j"))
    monkeypatch.setenv("FIELDKIT_MUTATE_PROOFS", str(tmp_path / "proofs"))
    f = tmp_path / "rule.py"
    f.write_text("ok = True\n", encoding="utf-8")
    ran = []

    class Bench:
        row = {"file": str(f), "swap": ["True", "False"], "why": "the rule"}
        clean_fail = ()                                     # commands that fail on the untouched code
        broken_fail = ("whole", "one")                      # commands that fail while the rule is broken

        def run(self, **more):
            ran.clear()
            return mu.mutate([{**self.row, **more}], CMD), list(ran)

    b = Bench()

    def fake(test, cwd=None, timeout=1800):
        name = "whole" if test == CMD else "one" if test == ALONE else "?"
        broken = "False" in f.read_text(encoding="utf-8")
        ran.append((name, "broken" if broken else "clean"))
        fails = name in (b.broken_fail if broken else b.clean_fail)
        return not fails, f"1 failed\nFAILED {ONE} - AssertionError: x\n" if fails else "1 passed"

    monkeypatch.setattr(mu, "run_test", fake)
    return b


def test_a_named_test_catches_the_row_without_the_whole_command(bench):
    r, ran = bench.run(tests=[ONE])
    assert r["caught"] == 1 and r["ok"]
    assert ran == [("whole", "clean"), ("one", "clean"), ("one", "broken")]
    assert bench.run(tests=ONE)[1] == ran                   # one name without a list reads the same


def test_the_test_that_caught_a_row_is_asked_first_the_next_time(bench):
    assert bench.run()[1] == [("whole", "clean"), ("whole", "broken")]
    r, ran = bench.run()
    assert r["caught"] == 1 and ran == [("whole", "clean"), ("one", "clean"), ("one", "broken")]


def test_a_named_test_that_does_not_catch_leaves_the_verdict_to_the_whole_command(bench):
    bench.broken_fail = ("whole",)
    r, ran = bench.run(tests=[ONE])
    assert r["caught"] == 1 and ran[-2:] == [("one", "broken"), ("whole", "broken")]
    bench.broken_fail = ()
    r, ran = bench.run(tests=[ONE])
    assert r["survived"] == 1 and ran[-1] == ("whole", "broken")


def test_a_test_that_fails_alone_on_the_untouched_code_proves_nothing(bench):
    bench.clean_fail, bench.broken_fail = ("one",), ("one",)
    r, ran = bench.run(tests=[ONE])
    assert r["survived"] == 1 and ("one", "broken") not in ran


def test_a_command_that_is_not_pytest_or_names_no_file_is_never_narrowed():
    assert mu.narrowed(CMD, ONE) == ALONE
    assert mu.narrowed(["go", "test", "./x"], ONE) is None
    assert mu.narrowed(["python", "-m", "pytest", "-q"], ONE) is None


def test_a_slow_row_is_said_with_what_to_do(bench):
    r, _ = bench.run()
    assert not [x for x in mu._lines(r) if x.startswith("SLOW")]
    r["results"][0]["seconds"] = 95.0
    assert "tests: [FILE::TEST]" in "\n".join(mu._lines(r))


def test_a_row_that_never_ends_is_stopped_by_this_computers_own_time_and_proves_nothing(bench, monkeypatch):
    limits, clock = [], iter([0.0, 30.0] + [30.0] * 20)
    real = mu.run_test
    monkeypatch.setattr(mu.time, "monotonic", lambda: next(clock))

    def spy(test, cwd=None, timeout=1800):
        limits.append(timeout)
        return (None, "never ends") if len(limits) > 1 else real(test, cwd, timeout)

    monkeypatch.setattr(mu, "run_test", spy)
    r = mu.mutate([bench.row], CMD)
    assert limits == [1800, 600.0]                          # 30 s untouched, 20 times that for a row
    assert r["refused"] == 1 and not r["ok"]
