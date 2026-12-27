"""G19.234: the keeper could not read GitHub ("gh auth login") and said so only as one more failure line each pass.
Fake ports, a temporary state folder: no network, no real gh, no program is started."""
import os
import subprocess

import pytest

from fieldkit.github import findings
from fieldkit.lifecycle import keeper
from fieldkit.method import strikes

from tests.test_lifecycle_keeper import CFG, NOW, Fake, pr

pytestmark = pytest.mark.usefixtures("loop_parts_empty")

NO_LOGIN = "gh run list: To get started with GitHub CLI, please run:  gh auth login"


class NoLogin(Fake):
    """A keeper whose gh has no login while `broken` is True."""

    broken = True

    def count_red(self, branch):
        self.counted.append(branch)
        if self.broken:
            raise RuntimeError(NO_LOGIN)
        self.own[branch] = [p["headRefOid"] for p in self.pr_list if p["headRefName"] == branch]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setenv("FIELDKIT_PARKED_FILE", str(tmp_path / "parked.json"))
    monkeypatch.setattr(findings, "load_all", lambda *a, **k: [])      # only the keeper's own finding can exit 3
    fake = NoLogin(tmp_path)
    fake.slot = False                                                   # no free place: the empty-slots alarm stays out
    fake.pr_list = [pr(9, "r1", "fix/y", state="UNSTABLE")]
    fake.ci = {"r1": ("red", "")}
    return fake


def said(capsys):
    """-> (exit code, the lines `fk gh findings` prints that name the gh login)."""
    capsys.readouterr()
    code = findings.main([], path=findings.DATA)
    return code, [x for x in capsys.readouterr().out.splitlines() if "gh auth login" in x]


def failures(result):
    return [a for a in result["actions"] if not a.get("ok", True) and "gh auth login" in a["what"]]


def test_no_login_makes_one_finding_with_the_cause_and_the_next_command(env, capsys):
    keeper.tick(env, CFG, NOW)
    code, lines = said(capsys)
    assert code == 3 and len(lines) == 1, lines
    assert "NEXT:" in lines[0]


def test_the_same_answer_again_adds_no_second_finding_and_no_failure_line(env, capsys):
    first = keeper.tick(env, CFG, NOW)
    second = keeper.tick(env, CFG, NOW + 300)
    assert len(failures(first)) <= 1 and failures(second) == [], (first["actions"], second["actions"])
    code, lines = said(capsys)
    assert code == 3 and len(lines) == 1, lines


def test_a_red_pull_request_nobody_could_judge_is_never_green_and_is_judged_later(env):
    keeper.tick(env, CFG, NOW)
    assert env.updated == [] and env.started == []
    env.broken = False
    keeper.tick(env, CFG, NOW + 300)
    assert env.counted == ["fix/y", "fix/y"], "the head that could not be judged is asked again"


def test_the_finding_goes_away_when_the_login_works_again(env, capsys):
    keeper.tick(env, CFG, NOW)
    env.broken = False
    keeper.tick(env, CFG, NOW + 300)
    assert said(capsys) == (0, [])


def test_gh_started_by_the_keeper_has_the_login_the_harness_has(tmp_path, monkeypatch):
    """A keeper pass started from an unattended run inherits its hidden gh folder. Both gh reads of the judge get the
    real one: the run list and the failed log."""
    hidden, real = tmp_path / "no-credentials", tmp_path / "gh"
    hidden.mkdir()
    real.mkdir()
    (real / "hosts.yml").write_text("github.com: {}\n", encoding="utf-8")       # no account, no token
    monkeypatch.setenv("FIELDKIT_AUTOPILOT", "1")
    monkeypatch.setenv("GH_CONFIG_DIR", str(hidden))
    monkeypatch.setenv("FIELDKIT_REAL_GH_CONFIG_DIR", str(real))
    handed = []

    def run(argv, **kw):
        handed.append((argv[2], (kw.get("env") or os.environ).get("GH_CONFIG_DIR")))
        return subprocess.CompletedProcess(argv, 0, "[]", "")

    def check(branch, fetch, logger, inbox):
        fetch(branch)
        logger({"databaseId": 1})

    monkeypatch.setattr(strikes.fkproc, "run", run)
    monkeypatch.setattr(strikes, "check", check)
    keeper.Ports(str(tmp_path)).count_red("fix/y")
    assert handed == [("list", str(real)), ("view", str(real))]


def test_a_session_hook_inside_an_unattended_run_starts_no_keeper_pass():
    assert keeper.hook_off({"FIELDKIT_AUTOPILOT": "1"}) is True
    assert keeper.hook_off({}) is False


def test_a_github_read_with_no_answer_is_named_as_a_github_read(monkeypatch):
    """A slow network: the read gives up, says so as a `gh` failure (the keeper asks again next pass, one finding), and
    an unread log leaves the red unproven. Neither lets the time limit's own error through."""
    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"))

    monkeypatch.setattr(strikes.fkproc, "run", slow)
    with pytest.raises(RuntimeError, match="^gh run list: no answer"):
        strikes.runs_from_gh("fix/y")
    assert strikes.run_log({"databaseId": 1}) == []
