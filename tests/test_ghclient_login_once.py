"""G19.132 / inbox 692: the GitHub login is read once per keeper round, kept in memory only, asked again next round."""
import os

from fieldkit import proc as fkproc
from fieldkit.analytics import ghclient
from fieldkit.lifecycle import slotfill

SECRET = "ghp_SECRETLOGINVALUE123"


class _R:
    returncode, stdout = 0, SECRET + "\n"


class _Fail:
    returncode, stdout = 1, ""


def _count(monkeypatch, answer=_R):
    for n in ("GH_ANALYTICS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(n, raising=False)
    starts = []
    monkeypatch.setattr(fkproc, "run", lambda cmd, **k: starts.append(cmd) or answer())
    return starts


def test_one_round_starts_the_login_program_once(monkeypatch):
    starts = _count(monkeypatch)
    slotfill.round_begin()
    try:
        assert [ghclient._token() for _ in range(4)] == [SECRET] * 4
    finally:
        slotfill.round_end()
    assert len(starts) == 1


def test_next_round_asks_again_and_nothing_is_kept_after(monkeypatch):
    starts = _count(monkeypatch)
    for _ in range(2):
        slotfill.round_begin()
        ghclient._token()
        slotfill.round_end()
    assert len(starts) == 2
    assert slotfill._ROUND is None
    ghclient._token()
    ghclient._token()
    assert len(starts) == 4          # outside a round nothing is kept


def test_an_empty_answer_is_not_kept(monkeypatch):
    starts = _count(monkeypatch, _Fail)
    slotfill.round_begin()
    try:
        ghclient._token()
        ghclient._token()
    finally:
        slotfill.round_end()
    assert len(starts) == 2


def test_the_login_is_in_no_file_env_or_state_after_the_round(monkeypatch, tmp_path):
    _count(monkeypatch)
    monkeypatch.chdir(tmp_path)
    slotfill.round_begin()
    try:
        ghclient._token()
        assert not any(SECRET in str(v) for v in os.environ.values())
        assert not [p for p in tmp_path.rglob("*") if p.is_file()]
    finally:
        slotfill.round_end()
    assert SECRET not in repr(slotfill._ROUND)
