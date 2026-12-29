"""G19.535 step 5: ship ci-wait names the kept output of the failed jobs before the run log."""
import inspect

from fieldkit.method import train


def test_the_hint_names_the_kept_files_before_the_run_log():
    h = train.kept_hint("a" * 40)
    assert h.index("kept output FIRST") < h.index("run log second")
    assert "output-*" in h and "aaaaaaaaa" in h


def test_an_own_red_carries_the_hint():
    src = inspect.getsource(train.ci_wait)
    assert "next=kept_hint(head) + " in src
