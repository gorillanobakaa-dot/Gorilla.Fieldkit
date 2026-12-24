"""G9.3 kernel: the kernel scripts that set values, as one tool (fieldkit kerneltweak)."""
import json

from fieldkit.kerneltweak import cli


def _tree(tmp_path):
    t = tmp_path / "linux"
    t.mkdir()
    (t / ".config").write_text("CONFIG_HZ_250=y\n# CONFIG_PREEMPT is not set\nCONFIG_OTHER=y\n", encoding="utf-8")
    return t


def _journal(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "journal", lambda tree, tweak: tmp_path / "j" / f"{tweak}.json")


def test_the_scripts_values_are_data():
    tw = cli.tweaks()
    flags = tw["config"]["flags"]
    assert len(flags) == 249
    assert flags["CONFIG_NO_HZ_FULL"] == "n" and flags["CONFIG_DEFAULT_TCP_CONG"] == '"bbr"'
    assert "CONFIG_MIVYBRIDGE" not in flags                      # the decontamination stays
    assert flags["CONFIG_MTD_NAND_NANDSIM"] == "m"
    assert len(tw["install-files"]["files"]) == 12


def test_every_old_id_is_an_alias():
    ids = cli.ids()
    assert len(ids) == 16
    for stem in ("kernel-config-injector", "universal-freedom-installer", "kernel-build-namer", "make-patches",
                 "verify-patches", "kernel-selftest", "recreate-success", "audit-readme-claims"):
        assert f"tb-debian-kernel-{stem}" in ids
    assert ids["tb-debian-kernel-kernel-config-injector"] == {"op": "apply", "tweak": "config",
                                                               "file": "kernel_config_injector.py"}
    assert all(v["op"] == "run" and v["why"] for k, v in ids.items() if "tweak" not in v)


def test_kconfig_plan_is_the_injectors_rule():
    out, changed, added = cli.kconfig_plan(["CONFIG_A=n\n", "# CONFIG_B is not set\n", "CONFIG_C=y\n"],
                                           {"CONFIG_A": "y", "CONFIG_B": "n", "CONFIG_D": "n"})
    assert out == ["CONFIG_A=y\n", "# CONFIG_B is not set\n", "CONFIG_C=y\n", "# CONFIG_D is not set\n"]
    assert changed == ["CONFIG_A"] and added == ["CONFIG_D"]


def test_config_preview_apply_verify_undo(tmp_path, monkeypatch):
    _journal(monkeypatch, tmp_path)
    t = _tree(tmp_path)
    before = (t / ".config").read_text(encoding="utf-8")
    rc, rep = cli.run("config", t, "verify")
    assert rc == 3 and "CONFIG_HZ_250" in rep["differ"]
    assert cli.run("config", t, "preview")[0] == 0
    assert (t / ".config").read_text(encoding="utf-8") == before
    rc, rep = cli.run("config", t, "apply")
    assert rc == 0 and not rep["phantom_mivybridge"]
    text = (t / ".config").read_text(encoding="utf-8")
    assert "# CONFIG_HZ_250 is not set\n" in text and "CONFIG_PREEMPT=y\n" in text and "CONFIG_OTHER=y\n" in text
    assert cli.run("config", t, "verify")[0] == 0
    assert cli.run("config", t, "undo")[0] == 0
    assert (t / ".config").read_text(encoding="utf-8") == before
    assert cli.run("config", t, "undo")[0] == 3                  # nothing left to undo


def test_install_files_round_trip(tmp_path, monkeypatch):
    t = tmp_path / "linux"
    src = tmp_path / "src"
    src.mkdir()
    (src / "reg.c").write_text("patched\n", encoding="utf-8")
    monkeypatch.setattr(cli, "tweaks",
                        lambda: {"install-files": {"id": "install-files", "kind": "files",
                                                   "files": {"reg.c": "net/wireless/reg.c", "tcp.c": "net/ipv4/tcp.c"}}})
    dest = t / "net" / "wireless" / "reg.c"
    dest.parent.mkdir(parents=True)
    dest.write_text("pristine\n", encoding="utf-8")
    rc, rep = cli.run("install-files", t, "verify", src)
    assert rc == 3 and {r["state"] for r in rep["files"]} == {"differs", "no-source"}
    rc, rep = cli.run("install-files", t, "apply", src)          # half a set of patched files is not copied
    assert rc == 3 and "tcp.c" in rep["refused"] and dest.read_text(encoding="utf-8") == "pristine\n"
    (src / "tcp.c").write_text("patched too\n", encoding="utf-8")
    assert cli.run("install-files", t, "apply", src)[0] == 0
    assert dest.read_text(encoding="utf-8") == "patched\n"
    assert (t / "net" / "wireless" / "reg.c.orig_backup").read_text(encoding="utf-8") == "pristine\n"
    assert cli.run("install-files", t, "undo", src)[0] == 0
    assert dest.read_text(encoding="utf-8") == "pristine\n"


def test_overlay_and_command(tmp_path, monkeypatch, capsys):
    _journal(monkeypatch, tmp_path)
    cards = [{"id": "tb-debian-kernel-kernel-config-injector", "entry": ["python3", "x.py"]},
             {"id": "tb-debian-kernel-make-patches", "entry": ["python3", "y.py"]},
             {"id": "kernel-preflight", "entry": ["z"]}]
    a, b, c = cli.overlay(cards)
    assert a["entry"][-1] == cards[0]["id"] and a["modes"]["undo"][-1] == "--undo"
    assert b["entry"][-1] == cards[1]["id"] and "modes" not in b
    assert c == cards[2]
    t = _tree(tmp_path)
    assert cli.main(["tb-debian-kernel-kernel-config-injector", str(t), "--verify"]) == 3
    assert cli.main(["tb-debian-kernel-make-patches", "--preview"]) == 3
    assert cli.main(["nope"]) == 2
    capsys.readouterr()
    assert cli.main(["list", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["aliases"]) == 16
