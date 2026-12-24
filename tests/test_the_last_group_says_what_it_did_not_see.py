"""The last group of silent checks (2026-12-24): what could not be read is named, and never counted as fine."""
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def kit(name, file):
    spec = importlib.util.spec_from_file_location("kit_" + file, ROOT / "kits" / name / (file + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ---- programs on this computer -------------------------------------------------------------------------------------
def _env(monkeypatch, run):
    from fieldkit.software import probe
    monkeypatch.setattr(probe, "probes_for", lambda *a, **k: [{"id": "winget", "kind": "list", "argv": ["winget", "list"]}])
    return probe.Env(fam="windows", home="C:/nobody", which=lambda n: None, run=run, version=(11,))


def _stuck(argv, **kw):
    raise subprocess.TimeoutExpired(argv, 60)


def test_a_package_list_that_did_not_answer_is_named_and_proves_no_removal(monkeypatch):
    from fieldkit.software import actions, probe
    env = _env(monkeypatch, _stuck)
    r = probe.find("vlc", env)
    assert not r["installed"] and r["unchecked"] == ["winget"] and "not checked: winget" in probe.answer_line(r)
    assert not actions.verify("uninstall", "vlc", env)["ok"]
    env = _env(monkeypatch, lambda argv, **kw: SimpleNamespace(returncode=0, stdout="other 1.0\n"))
    assert actions.verify("uninstall", "vlc", env)["ok"]


def test_an_audit_with_an_unread_source_reports_no_program_as_removed(monkeypatch, tmp_path):
    import datetime
    from fieldkit.software import cli
    ok = _env(monkeypatch, lambda argv, **kw: SimpleNamespace(returncode=0, stdout="vlc 3.0\n"))
    cli.audit(ok, tmp_path, now=datetime.datetime(2026, 1, 1))
    second = cli.audit(_env(monkeypatch, _stuck), tmp_path, now=datetime.datetime(2026, 1, 2))
    assert second["unread"] == ["winget"] and second["diff"]["removed"] == [] and second["count"] == 1


def test_a_window_program_that_is_missing_is_a_problem_on_every_system():
    from fieldkit import terminal
    for system in ("win32", "darwin"):
        assert not terminal.doctor(which=lambda n: None, platform=system)["ok"]
        assert terminal.doctor(which=lambda n: "/bin/" + n, platform=system)["ok"]


def test_without_dpkg_a_package_is_unknown_not_absent(monkeypatch):
    from fieldkit import update
    monkeypatch.setattr(update.shutil, "which", lambda n: None)
    row = update.github_state({"package": "x", "repo": "o/r"}, run=lambda a: (1, ""))
    assert row["status"] == update.UNKNOWN and "dpkg-query" in row["why"]


# ---- reports, screens, pictures, Windows ---------------------------------------------------------------------------
def test_a_report_never_says_zero_merges_when_git_was_not_read(tmp_path, monkeypatch):
    from fieldkit.reports import fill
    monkeypatch.setattr(fill, "_git", lambda *a, **k: None)
    assert fill.merges(24) is None
    for lang in fill.LANGS:
        text = fill.draft("aar", lang, 24, f={}, cwd=str(tmp_path))
        assert fill.phrases("aar", lang)["merged_unread"] in text
    assert "0 pull requests" not in fill.draft("brief", "en", 24, f={}, cwd=str(tmp_path))


def test_a_comment_about_colour_is_not_a_check_for_colour():
    from fieldkit.ui import audit
    esc = chr(27)
    assert any("no-color" in x for x in audit.audit_source(f"x = '{esc}[1m'  # the color of NO_COLOR, TERM", "x.py"))
    assert not any("no-color" in x for x in audit.audit_source(f"import os\nx = '' if os.environ.get('NO_COLOR') else '{esc}[1m'", "x.py"))
    assert any("not-checked" in x for x in audit.audit_source("def (:", "x.py"))


def test_changed_css_without_an_upstream_commit_is_a_guess_and_said_so(tmp_path, monkeypatch):
    from fieldkit.visual import static
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(static, "_git", lambda *a: (0, ""))
    assert any("guess" in p for p in static.touched_css(tmp_path, "b")[2])
    assert not static.touched_css(tmp_path, "b", upstream_commit="a" * 40)[2]


@pytest.mark.parametrize("said,want", [
    ("", None), (None, None), ("Es ist keine mobile Breitbandschnittstelle vorhanden.", None),
    ("There is no Mobile Broadband interface on the system.", True), ("    State   : Connected", False)])
def test_a_modem_answer_in_another_language_is_not_a_guess(monkeypatch, said, want):
    from fieldkit.win11 import fit
    monkeypatch.setattr(fit, "_ps", lambda c: said)
    assert fit._wwan_unused() is want


def test_an_unknown_maker_has_no_verified_list(tmp_path, monkeypatch):
    from fieldkit.win11 import oem
    monkeypatch.setattr(oem, "lenovo_services", lambda r: [])
    (tmp_path / "06-services").mkdir()
    (tmp_path / "06-services" / "profiles.json").write_text('{"profiles": {}}', encoding="utf-8")
    rep = oem.check(tmp_path, maker="", present=lambda n: False)
    assert not rep["verified_list"] and "could not be read" in rep["note"]
    assert "note" not in oem.check(tmp_path, maker="LENOVO", present=lambda n: False)


def test_a_typed_value_stays_one_argument():
    from fieldkit.winadmin import cli
    row = {"key": "find", "run": "win-kb find {words}", "needs": "words"}
    assert cli.command_for(row, "print spooler --all") == ["win-kb", "find", "print spooler --all"]
    assert cli.command_for(row) is None and cli.command_for({"run": "win-kb status"}) == ["win-kb", "status"]


def test_a_broken_vision_check_does_not_look_like_a_filled_vision(tmp_path, monkeypatch):
    from fieldkit.project import starter
    monkeypatch.setattr(starter, "project_root", lambda c: tmp_path)
    monkeypatch.setattr(starter, "_vision_state", lambda r: 1 / 0)
    assert "NOT CHECKED (ZeroDivisionError)" in starter.hook_line(tmp_path)


def test_a_mac_program_without_a_stated_minimum_is_not_passed(tmp_path, monkeypatch, capsys):
    from fieldkit.repair import evidence_macho_extract as mo
    f = tmp_path / "x"
    f.write_bytes(b"x")
    monkeypatch.setattr(mo, "parse_macho", lambda d: [{"cpu": "x86_64", "min_os": [], "deps": [], "rpaths": []}])
    assert mo.main([str(f)]) == 3 and "NOT CHECKED" in capsys.readouterr().out


def test_a_key_written_twice_in_a_cookbook_is_found():
    from fieldkit.cookbook import audit, schema
    assert schema.duplicate_keys("a: 1\nb: {c: 1, c: 2}\na: 3\n") == ["line 2: c", "line 3: a"]
    assert schema.duplicate_keys("a: [{b: 1}, {b: 2}]\n") == [] and audit._twice(ROOT) == []


# ---- the kits --------------------------------------------------------------------------------------------------------
def test_a_link_without_a_card_or_a_speed_is_no_good_link():
    lc = kit("linkcheck", "linkcheck")
    good = {"card": {"iface": "Ethernet", "status": "Up", "speed_mbps": 1000, "duplex": "full"}, "rtt": lc.rtt_stats([0.2] * 100, 100),
            "up": {"mbit_s": 941.0}, "down": {"mbit_s": 938.0}, "mtu": {"mtu": 1500}}
    assert lc.decide(good)[0] == 0
    assert lc.decide(dict(good, down={"mbit_s": None}))[0] == 3
    assert lc.decide(dict(good, card={"iface": None, "status": None}))[0] == 3


def test_no_socket_at_all_is_unknown_but_an_empty_filter_is_not():
    wt = kit("wintrace", "wintrace")
    assert wt.sockets_verdict([])[1] == 3 and wt.sockets_verdict([], listed=0)[1] == 3
    assert wt.sockets_verdict([], listed=40)[1] == 0


def test_a_browser_process_vmmap_could_not_read_leaves_the_verdict_open():
    g = kit("gpudecode", "gpudecode_mac")
    run = 'RESULT: {"total": 100, "dropped": 0}\nPROC 7 rdd %s maps: 1 VideoToolbox\n'
    read, unread = g.parse_log(run % "ok"), g.parse_log(run % "UNREAD")
    assert g.judge(read, read)["verdict"].startswith("NO HARDWARE DECODE")
    assert g.judge(unread, read)["verdict"].startswith("INCOMPLETE")


def test_a_big_file_is_searched_for_keys_to_its_end(tmp_path):
    c = kit("catchup", "catchup")
    key = "ghp" + "_" + "A" * 36
    (tmp_path / "one-line.txt").write_text("x" * ((1 << 20) - 11) + " " + key, encoding="utf-8")      # on the seam of two pieces
    with open(tmp_path / "big.txt", "w", encoding="utf-8") as f:
        f.write(("a" * 99 + "\n") * 210_000 + key + "\n")
    found = {(s["file"], s["line"]) for s in c.scan(tmp_path)[0]}
    assert found == {("one-line.txt", 1), ("big.txt", 210_001)}
    assert c.public_findings([tmp_path / "big.txt"], terms=[key])[0]["line"] == 210_001


def test_a_repository_git_cannot_read_is_named(tmp_path):
    c = kit("catchup", "catchup")
    (tmp_path / "r" / ".git").mkdir(parents=True)
    c.GIT_FAILED.clear()
    c.repo_state(tmp_path / "r")
    assert [x[1] for x in c.GIT_FAILED] == ["status"]


def test_github_that_does_not_answer_is_no_clean_github(monkeypatch):
    c = kit("catchup", "catchup")
    no = SimpleNamespace(returncode=1, stdout="", stderr="not signed in")
    monkeypatch.setattr(c, "subprocess", SimpleNamespace(run=lambda *a, **k: no))
    with pytest.raises(SystemExit, match="could not be read"):
        c.pages_findings("someone", [])

    def half(cmd, **k):
        return SimpleNamespace(returncode=0, stdout='[{"name": "r"}]', stderr="") if cmd[1] == "repo" else no
    monkeypatch.setattr(c, "subprocess", SimpleNamespace(run=half))
    found, n = c.pages_findings("someone", [])
    assert n == 1 and {f["kind"] for f in found} == {"not-read"}


def test_the_fault_list_of_this_file_is_read():
    assert len(yaml.safe_load((ROOT / "tests" / "last_group_mutations.yaml").read_text(encoding="utf-8"))) >= 15
