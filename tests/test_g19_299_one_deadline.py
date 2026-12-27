"""G19.299: the wait after a re-run uses the remaining deadline; a locked ref is retried until a deadline."""
import pytest

from fieldkit.method import cilocal, train
from tests.test_ci_wait import InfraGH, _own_registry  # noqa: F401  (a red must not park a real branch)


def test_g19_299_the_wait_after_a_rerun_uses_the_remaining_deadline(monkeypatch):
    now = [0.0]
    given = []
    real = train.wait_green

    def spy(gh, n, head, max_wait_s, sleep, clock):
        given.append(max_wait_s)
        return real(gh, n, head, max_wait_s, sleep, clock)

    monkeypatch.setattr(train, "wait_green", spy)
    gh = InfraGH(["red", "red", "pending", "green"])
    train.ci_wait(gh, 461, max_wait_s=1000, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    assert len(given) == 2 and given[0] == 1000
    assert given[1] < 1000, given                                  # the full time again was the fault


def test_g19_299_a_locked_ref_is_retried_until_the_deadline_not_three_times(monkeypatch):
    calls = []

    def git(repo, *a):
        if a[0] == "fetch":
            calls.append(1)
            if len(calls) < 7:
                raise RuntimeError("cannot lock ref 'refs/fieldkit/ci-local/5'")
            return ""
        return "h" * 40

    monkeypatch.setattr(cilocal, "_git", git)
    monkeypatch.setattr(cilocal.time, "sleep", lambda s: None)
    assert cilocal._fetch(".", 5, "h" * 40, "main") == "refs/fieldkit/ci-local/5" and len(calls) == 7
    calls.clear()
    monkeypatch.setattr(cilocal, "FETCH_WAIT_S", -1)
    with pytest.raises(RuntimeError):
        cilocal._fetch(".", 5, "h" * 40, "main")                   # past the deadline it still raises
