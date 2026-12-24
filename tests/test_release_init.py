import json

import pytest
from pathlib import Path

from fieldkit.method import installproof, releaseinit, releasecandidate as rc


def test_init_writes_a_valid_policy_and_templates_and_never_overwrites(tmp_path):
    files = releaseinit.init(tmp_path, "demo", local_hosts={"macos": "macair"})
    names = {f.replace("\\", "/").rsplit("/", 1)[-1] for f in files}
    assert {"fieldkit-release.yaml", "release-candidate.yml", "demo.iss", "demo.desktop", "macos-pkg.sh"} <= names
    policy = rc.read_mapping(tmp_path / rc.POLICY_PATH)
    assert policy["targets"]["macos"]["proof"] == "local" and "workflow" not in policy["targets"]["macos"]
    assert releaseinit.init(tmp_path, "demo", local_hosts={"macos": "macair"}) == []
    assert releaseinit.status(tmp_path)[0]


def test_init_refuses_a_bad_name_or_kind(tmp_path):
    for app, kinds in (("Bad Name", None), ("demo", ["rpm"])):
        with pytest.raises(rc.Refused):
            releaseinit.init(tmp_path, app, kinds)


def test_status_reports_a_project_without_policy(tmp_path):
    ok, say = releaseinit.status(tmp_path)
    assert not ok and "release init" in say


def test_templates_carry_the_checklist_promises():
    base = releaseinit.TEMPLATES
    iss = (base / "windows.iss.tmpl").read_text(encoding="utf-8")
    for needle in ("localappdata", "autoprograms", "autodesktop", "PrivilegesRequired=lowest", "Pin to taskbar"):
        assert needle in iss
    assert "Icon=@APP@" in (base / "app.desktop.tmpl").read_text(encoding="utf-8")


def test_read_checks_keeps_only_true_checklist_items(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"usr_bin": True, "icons": False, "junk": True}), encoding="utf-8")
    assert installproof.read_checks(path, "deb") == {"usr_bin": True}
    assert installproof.read_checks(tmp_path / "none.json", "deb") == {}


def test_an_old_policy_is_migrated_with_a_backup(tmp_path):
    path = tmp_path / rc.POLICY_PATH
    path.parent.mkdir(parents=True)
    old = ("schema: 1\ndistribution: installers\nspool: /var/spool\ntargets:\n  win:\n    platform: windows\n"
           "    arch: x86_64\n    installer: 'a-{version}-setup\\.exe'\n    workflow: .github/workflows/r.yml\n    self_hosted: true\n")
    path.write_text(old, encoding="utf-8")
    assert releaseinit.migrate(tmp_path)
    assert path.with_name(path.name + ".bak").read_text(encoding="utf-8") == old
    new = rc.validate_policy(rc.read_mapping(path))
    assert new["targets"]["win"]["kind"] == "windows" and "spool" not in new and "self_hosted" not in new["targets"]["win"]
    assert not releaseinit.migrate(tmp_path)


def _fk(args, home, cwd):
    import os
    import subprocess
    import sys
    root = Path(releaseinit.__file__).resolve().parents[2]
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(root)}
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=120)

def test_fresh_install_release_init_writes_every_template(tmp_path):
    """Empty HOME (a fresh install), a new scratch repo: release init writes the policy, workflow and all templates."""
    home, repo = tmp_path / "home", tmp_path / "scratch"
    home.mkdir()
    repo.mkdir()
    done = _fk(["release", "init", "--repo", str(repo), "--app", "demo"], home, repo)
    assert done.returncode == 0, done.stdout + done.stderr
    found = {p.name for p in repo.rglob("*") if p.is_file()}
    assert {"fieldkit-release.yaml", "release-candidate.yml", "demo.iss", "demo.desktop", "macos-pkg.sh"} <= found
    iss = next(repo.rglob("demo.iss")).read_text(encoding="utf-8")
    assert "autoprograms" in iss and "autodesktop" in iss
    assert ".app" in next(repo.rglob("macos-pkg.sh")).read_text(encoding="utf-8")
    assert "Icon=demo" in next(repo.rglob("demo.desktop")).read_text(encoding="utf-8")
    kinds = {t["kind"] for t in rc.read_mapping(repo / rc.POLICY_PATH)["targets"].values()}
    assert kinds == {"windows", "deb", "arch", "macos"}

OLD = ("schema: 1\ndistribution: installers\ntargets:\n  win:\n    platform: windows\n    arch: x86_64\n"
       "    installer: 'a-{version}-setup\\.exe'\n    workflow: .github/workflows/r.yml\n")

def test_old_policy_is_refused_with_the_fix_then_migrated_by_update_path(tmp_path):
    path = tmp_path / rc.POLICY_PATH
    path.parent.mkdir(parents=True)
    path.write_text(OLD, encoding="utf-8")
    with pytest.raises(rc.Refused) as bad:
        rc.validate_policy(rc.read_mapping(path))
    assert "fieldkit update --apply" in str(bad.value) and "release init" in str(bad.value)
    assert releaseinit.migrate_enrolled([tmp_path]) == [str(tmp_path)]        # what `fk update --apply` runs
    assert path.with_name(path.name + ".bak").read_text(encoding="utf-8") == OLD
    assert rc.validate_policy(rc.read_mapping(path))["targets"]["win"]["kind"] == "windows"
    assert releaseinit.migrate_enrolled([tmp_path]) == []

def test_release_init_upgrades_an_old_repo_keeping_a_bak(tmp_path):
    path = tmp_path / rc.POLICY_PATH
    path.parent.mkdir(parents=True)
    path.write_text(OLD, encoding="utf-8")
    files = releaseinit.init(tmp_path, "demo", ["windows"])
    assert any("migrated" in f for f in files) and path.with_name(path.name + ".bak").is_file()
    assert rc.validate_policy(rc.read_mapping(path))["targets"]["win"]["kind"] == "windows"

def test_checklist_says_the_owners_rule_in_plain_words():
    import yaml
    text = Path(rc.__file__).with_name("installer_checklist.yaml").read_text(encoding="utf-8")
    rule = yaml.safe_load(text)["rule"]
    for words in ("setup.exe", ".deb", "Arch package", "Mac .pkg", "Start menu, Desktop, taskbar",
                  "app menu, dock, overview", "Launchpad, Dock, Applications"):
        assert words in rule


def test_a_policy_that_could_not_be_upgraded_is_named(tmp_path, monkeypatch):
    def broken(repo):
        raise ValueError("bad yaml")
    monkeypatch.setattr(releaseinit, "migrate", broken)
    said = []
    assert releaseinit.migrate_enrolled([tmp_path], say=said.append) == []
    assert len(said) == 1 and "NOT upgraded" in said[0] and "bad yaml" in said[0]
