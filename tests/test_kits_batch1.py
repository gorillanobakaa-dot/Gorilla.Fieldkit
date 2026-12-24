"""Publish batch 1 (G11.36): the stand-alone kits run, are carded, name nothing personal, and can say no."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fieldkit.desk import distill
from fieldkit.kits import cli, env_bootstrap

ROOT = Path(__file__).resolve().parents[1]
HERE_OS = "windows" if sys.platform == "win32" else "linux" if sys.platform.startswith("linux") else sys.platform
CARDS = {c["id"]: c for c in yaml.safe_load((ROOT / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))["tools"]
         if c["id"] in cli.KITS}


def run(*args, env=None):
    return subprocess.run([sys.executable, "-m", "fieldkit", "kit", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120, env={**os.environ, **(env or {})})


def test_every_kit_has_a_card_whose_file_exists():
    assert set(CARDS) == set(cli.KITS)
    for name, card in CARDS.items():
        assert (ROOT / card["path"].replace("${FIELDKIT}/", "")).is_file(), name
        assert card["entry"][:5] == ["python", "-m", "fieldkit", "kit", name]


@pytest.mark.parametrize("name", sorted(cli.KITS))
def test_help_runs_where_the_card_claims(name, tmp_path):
    if HERE_OS not in CARDS[name]["platforms"]:
        pytest.skip("not-this-platform")
    r = run(name, "--help", env={"HDMI_HARNESS_HOME": str(tmp_path)})
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_word_alone_downloads_nothing(tmp_path):
    """`fk ms-docs` typed alone fetched whole repositories (165 to 174 s in every sweep, 2026-12-24)."""
    where = tmp_path / "docs"
    r = run("msdocs", env={"MSDOCS_ROOT": str(where)})
    assert r.returncode == 0 and "Nothing was downloaded" in r.stdout and "--all" in r.stdout, r.stdout + r.stderr
    assert not where.exists()


def test_an_unknown_kit_is_refused():
    assert run("no-such-kit").returncode == 2


def test_validate_json_fails_on_a_broken_file(tmp_path):
    (tmp_path / "good.json").write_text("{}", encoding="utf-8")
    assert run("validate-json", str(tmp_path)).returncode == 0
    (tmp_path / "bad.json").write_text("{,}", encoding="utf-8")
    r = run("validate-json", str(tmp_path))
    assert r.returncode == 1 and "bad.json" in r.stdout


def test_blast_radius_keeps_the_file_when_most_of_it_would_go(tmp_path):
    old, new = tmp_path / "old.py", tmp_path / "new.py"
    old.write_text("".join(f"x{i} = {i}\n" for i in range(50)), encoding="utf-8")
    new.write_text("x0 = 0\n", encoding="utf-8")
    r = run("blast-radius", "--original", str(old), "--proposed", str(new))
    assert r.returncode == 1 and len(old.read_text(encoding="utf-8").splitlines()) == 50


def test_env_bootstrap_lists_and_installs_nothing_without_apply(monkeypatch, capsys):
    monkeypatch.setattr(env_bootstrap, "missing", lambda: [("jq", "winget", "jqlang.jq")])
    monkeypatch.setattr(env_bootstrap.fkproc, "run", lambda *a, **k: pytest.fail("installed without --apply"))
    assert env_bootstrap.main([]) == 3
    assert "missing jq" in capsys.readouterr().out


def test_black_theme_says_not_this_platform_off_linux(monkeypatch, capsys):
    from fieldkit.kits.black_gorilla_theme import __main__ as theme
    monkeypatch.setattr(theme.sys, "platform", "win32")
    monkeypatch.setattr(theme.fkproc, "run", lambda *a, **k: pytest.fail("ran the shell script"))
    assert theme.main([]) == 0 and "not-this-platform" in capsys.readouterr().out
    assert theme.main(["--nonsense"]) == 2


def test_kits_name_no_personal_path():
    from fieldkit.core import privacy
    found = privacy.scan_path(ROOT / "fieldkit" / "kits")
    assert not any(found.values()), found


def test_an_entry_point_is_publish_until_its_card_exists_then_merge():
    rules = distill.load_rules(distill.RULES)
    tools = [{"id": "tb-cli", "path": "x/toolbox/hdmi-harness/hdmiharness/cli.py"},
             {"id": "tb-mod", "path": "x/toolbox/hdmi-harness/hdmiharness/edid.py"}]
    before = {r["id"]: r["group"] for r in distill.sort(tools, [], rules)}
    after = {r["id"]: (r["group"], r["into"]) for r in distill.sort(tools, [{"id": "hdmi-harness"}], rules)}
    assert before == {"tb-cli": "publish", "tb-mod": "local"}      # no card yet: the module stays local
    assert after == {"tb-cli": ("merge", "hdmi-harness"), "tb-mod": ("merge", "hdmi-harness")}
