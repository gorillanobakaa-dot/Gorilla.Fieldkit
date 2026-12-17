import json

import pytest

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
