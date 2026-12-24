"""G12.2: ship's gh calls get the real account folder back inside an autopilot run; never a token."""
import os

from fieldkit.autopilot import run as ap
from fieldkit.method import ship, shipwho


def _clean(monkeypatch):
    for k in ("GH_CONFIG_DIR", "FIELDKIT_REAL_GH_CONFIG_DIR", "FIELDKIT_AUTOPILOT", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(k, raising=False)


def test_ship_env_restores_hidden_folder(monkeypatch, tmp_path):
    _clean(monkeypatch)
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "st"))
    (tmp_path / "st").mkdir()
    real = tmp_path / "real"
    real.mkdir()
    (real / "hosts.yml").write_text("x: 1")
    env = ap.isolated_env({"GH_CONFIG_DIR": str(real)})
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert os.environ["GH_CONFIG_DIR"].endswith("no-credentials")
    se = ship.ship_env()
    assert se["GH_CONFIG_DIR"] == str(real)
    assert not any(se.get(k) for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN"))
    assert "FIELDKIT_REAL_GH_CONFIG_DIR" not in se


def test_nested_run_hidden_folder_is_never_the_real_one(monkeypatch, tmp_path):
    """THE CAUSE: a job started from inside a run was handed the hidden folder as "the real one"."""
    _clean(monkeypatch)
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "st"))
    (tmp_path / "st").mkdir()
    first = ap.isolated_env({})
    second = ap.isolated_env(first)          # the nested start
    assert second["FIELDKIT_REAL_GH_CONFIG_DIR"].endswith("no-credentials")
    got = ship._real_gh_config(dict(second, APPDATA=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path)))
    assert "no-credentials" not in got


def test_real_folder_with_account_wins(monkeypatch, tmp_path):
    _clean(monkeypatch)
    (tmp_path / "acct").mkdir()
    (tmp_path / "acct" / "hosts.yml").write_text("x: 1")
    assert ship._real_gh_config({"FIELDKIT_REAL_GH_CONFIG_DIR": str(tmp_path / "acct")}) == str(tmp_path / "acct")


def test_whoami_verdict_and_no_token(monkeypatch):
    _clean(monkeypatch)
    f = {"gh": "gh", "gh_auth_status_exit": 1, "autopilot": True, "ship_gh_config_has_hosts_yml": False,
         "appdata_set": False, "ship_gh_config_dir": "", "run_gh_config_dir": "x", "real_gh_config_dir_given": False}
    assert "APPDATA" in shipwho.verdict(f)[0]
    assert shipwho.verdict(dict(f, gh_auth_status_exit=0))[0].startswith("gh is logged in")
    monkeypatch.setenv("GH_TOKEN", "secret-value")
    out = shipwho.facts(run=lambda *a, **k: type("R", (), {"returncode": 1})(), which=lambda n: "gh")
    assert "secret-value" not in repr(out)


def test_failed_gh_call_carries_the_verdict(monkeypatch):
    monkeypatch.setattr(shipwho, "facts", lambda: {"verdict": "V", "next": "N"})
    assert "ship whoami: V -> N" in ship._why_no_login("To get started with GitHub CLI, please run: gh auth login")
    assert ship._why_no_login("boom") == "boom"


def test_a_hidden_folder_is_not_the_real_one_even_with_an_account_file_in_it(monkeypatch, tmp_path):
    _clean(monkeypatch)
    hidden, real = tmp_path / "no-credentials", tmp_path / "real" / "GitHub CLI"
    monkeypatch.setattr(ship, "_default_gh_config", lambda env: str(real))
    for d in (hidden, real):
        d.mkdir(parents=True)
        (d / "hosts.yml").write_text("x: 1")
    assert ship._real_gh_config({"FIELDKIT_REAL_GH_CONFIG_DIR": str(hidden)}) == str(real)


def test_ship_push_auto_says_why_gh_has_no_login(monkeypatch):
    monkeypatch.setattr(shipwho, "facts", lambda: {"verdict": "V", "next": "N"})
    monkeypatch.setattr(ship, "_gh", lambda *a: (False, "", "please run: gh auth login"))
    got = ship.auto(pusher=lambda repo, base: {"ok": True, "branch": "b", "local": "abc"})
    assert got["state"] == "auto-failed" and "ship whoami: V -> N" in got["error"]
