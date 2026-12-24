"""The kits: a check that could not look is no pass (audit 2026-12-24)."""
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

KITS = Path(__file__).resolve().parents[1] / "fieldkit" / "kits"
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="reads PowerShell files with Windows' own parser")


def load(rel):
    spec = importlib.util.spec_from_file_location(Path(rel).stem.replace("-", "_").lower() + "_kit", KITS / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def argv(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["x", *map(str, args)])


def test_a_page_that_cannot_be_read_is_not_a_clean_page(tmp_path, monkeypatch, capsys):
    m = load("citation_fixer.py")
    f = tmp_path / "a.md"
    f.write_bytes(b"\xff\xfe\x00bad")
    monkeypatch.setattr(m, "published_md", lambda d, everything: [str(f)])
    argv(monkeypatch, tmp_path)
    assert m.main() == 1 and "NOT READ" in capsys.readouterr().out


# -- the browser -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("bid, good", [(None, False), ("old", False), ("b1", True)])
def test_a_result_no_build_can_be_tied_to_opens_no_gate(tmp_path, monkeypatch, bid, good):
    m = load("firefox_scripts/publish_gate.py")
    (tmp_path / "state").mkdir()
    for n in ("address_bar_result", "webrtc_selftest", "call_test_result"):
        (tmp_path / "state" / f"{n}.json").write_text(json.dumps({"passed": True, "build_id": "b1"}), encoding="utf-8")
    notes = tmp_path / "n.md"
    notes.write_text("Calls work now.\n", encoding="utf-8")
    monkeypatch.setattr(m, "current_build_id", lambda root: bid)
    assert [m.gate_address_bar(tmp_path)[0], m.gate_webrtc_selftest(tmp_path)[0], m.gate_call_claims(tmp_path, notes)[0]] == [good] * 3


@pytest.mark.parametrize("net, code, passed", [(False, 2, False), (True, 0, True)])
def test_an_address_bar_tried_offline_is_not_recorded_as_passed(tmp_path, monkeypatch, net, code, passed):
    m = load("firefox_scripts/verify_address_bar.py")
    (tmp_path / "firefox.exe").write_bytes(b"")
    wrote = []
    titles = {c: (n[0] if net or c not in m.NEEDS_NET else "blank") for c, (n, _) in m.EXPECT.items()}
    monkeypatch.setattr(m, "online", lambda: net)
    monkeypatch.setattr(m, "run", lambda *a: titles)
    monkeypatch.setattr(m, "record", lambda root, install, ok, *a: wrote.append(ok))
    argv(monkeypatch, "--install", tmp_path, "--yes", "--quiet")
    assert m.main() == code and wrote == [passed]


def test_an_extension_check_without_a_build_is_no_ok(tmp_path, monkeypatch, capsys):
    m = load("firefox_scripts/verify_builtin_extension.py")
    monkeypatch.setattr(m, "state", lambda root: [{"dir": "a", "version": "1", "id": "i"}])
    monkeypatch.setattr(m, "check_source", lambda *a: [])
    monkeypatch.setattr(m, "objdir", lambda root: None)
    argv(monkeypatch, "--root", tmp_path, "--source-only")
    assert m.main() == 2 and "NOT FULLY CHECKED: the build output" in capsys.readouterr().out


def test_a_call_whose_data_never_came_is_not_healthy():
    m = load("firefox_scripts/analyze_call_log.py")
    import collections
    legs = {"failed": 0, "failed_ipv6_only": 0, "connected": 2, "local_families": ["v4"]}
    for flowed, layer in ((False, "partial"), (True, "healthy")):
        c = collections.Counter(handshakes=2, dc_open=1, dc_messages_in=3, mtransport_verbose=1, lines=9, stun=1, dtls_client=1)
        r = {"counts": c, "legs": legs, "data_flowed": flowed, "ice_up": True, "ssl_writes_by_size": {}, "bytes": 9, "files": [1],
             "pair_states": {}, "ice_states": {}, "dtls_cap": "", "page_problems": [], "local_candidate_types": {"host": 1},
             "remote_candidate_types": {"host": 1}, "samples": {}}
        assert m.ladder(r)[0] == layer


def test_prefs_overridden_after_the_repair_block_are_not_nothing_to_do(tmp_path, monkeypatch, capsys):
    m = load("firefox_scripts/fix_prefs_last_wins.py")
    f = tmp_path / "firefox.js"
    f.write_text("// " + m.MARK + "\n", encoding="utf-8")
    argv(monkeypatch, "--root", tmp_path)
    for beaten, code in (([("a.b", "true", "false")], 1), ([], 0)):
        monkeypatch.setattr(m, "analyse", lambda root: (f, beaten, [], [], 1))
        assert m.main() == code


# -- cable, television, speed ----------------------------------------------------------------------------------------
def test_a_probe_that_did_not_run_is_named(monkeypatch):
    m = load("gpnh_bench/cable/recorder.py")

    def gone(*a, **k):
        raise FileNotFoundError("arp")
    monkeypatch.setattr(m.fkproc, "run", gone)
    assert m.neighbours() == [] and m.LOST == {"arp"}


def test_a_download_the_server_refused_is_no_measurement(monkeypatch):
    m = load("gpnh_bench/download-meter.py")

    class Conn:
        def __init__(self, *a, **k): pass
        def request(self, *a, **k): pass
        def close(self): pass

        def getresponse(self):
            return SimpleNamespace(status=503, reason="busy", getheader=lambda n: "4000")
    monkeypatch.setattr(m.http.client, "HTTPConnection", Conn)
    argv(monkeypatch, "http://localhost/f", "--connections", "2", "--seconds", "0")
    with pytest.raises(SystemExit, match="NOT A MEASUREMENT: 2 of 2 connections failed: server said 503"):
        m.main()


def test_the_old_agent_is_found_by_its_module_name(monkeypatch):
    pytest.importorskip("winreg", reason="the HDMI kit is a Windows kit: it reads the registry")
    from fieldkit.kits.hdmi_harness import MODULE, install
    asked = []
    monkeypatch.setattr(install.system, "ps", asked.append)
    install._stop_agents()
    assert f"-m {MODULE} agent" in asked[0] and "{MODULE}" not in asked[0]


# -- Windows files ---------------------------------------------------------------------------------------------------
def test_a_parser_that_broke_does_not_say_the_scripts_parse(tmp_path, monkeypatch, capsys):
    from fieldkit.kits import validate_pwsh as v
    (tmp_path / "a.ps1").write_text("1\n", encoding="utf-8")
    monkeypatch.setattr(v.fkproc, "run", lambda *a, **k: SimpleNamespace(returncode=5, stdout="", stderr="no engine"))
    assert v.validate_pwsh_dir(tmp_path) and "NOT CHECKED" in capsys.readouterr().out


@WINDOWS
def test_every_powershell_script_of_the_project_parses(capsys):
    from fieldkit.kits import validate_pwsh as v
    assert v.validate_pwsh_dir(KITS.parents[1]) is False, capsys.readouterr().out


@WINDOWS
@pytest.mark.parametrize("body, found", [
    ("& $what", "cannot tell what runs"),
    ("[W.S]::SystemParametersInfo(0x0014, 0, [ref]$v, 0)", "0x0014 is not a known GET code"),
    ("[W.S]::SystemParametersInfo(20, 0, [ref]$v, 0)", "20 is not a known GET code"),
    ("$c = 0x1003; [W.S]::SystemParametersInfo($c, 0, [ref]$v, 0)", "0x1003 is not a known GET code"),
    ("$c = 0x1002; [W.S]::SystemParametersInfo($c, 0, [ref]$v, 0)", "PASS - nothing outside"),
])
def test_the_read_only_check_names_what_it_cannot_judge(tmp_path, body, found):
    from fieldkit import proc
    (tmp_path / "a.ps1").write_text(body + "\n", encoding="utf-8")
    r = proc.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                  str(KITS / "windows_diagnostics/Assert-ReadOnlyLayout.ps1"), "-Root", str(tmp_path)], capture_output=True, text=True)
    assert found in r.stdout, r.stdout + r.stderr


def test_a_search_that_failed_is_not_mentioned_nowhere():
    import sqlite3
    m = load("windows_diagnostics/Lookup-ServiceDocs.py")
    assert m.search(sqlite3.connect(":memory:"), "Spooler") == [] and "no such table" in m.FAILED["Spooler"]


@pytest.mark.parametrize("quote, verified, code", [("", True, 1), ("the printer spooler may be disabled", False, 1),
                                                   ("the printer spooler may be disabled", True, 0)])
def test_a_quote_nobody_verified_proves_nothing(tmp_path, monkeypatch, quote, verified, code, capsys):
    m = load("windows_diagnostics/Verify-DecisionRecords.py")
    body = "".join(f"<{t}>“the printer spooler may be disabled”</{t}>" for t in m.REQUIRED)
    (tmp_path / "decisions-a.xml").write_text(f'<r><decision id="d" kind="applied">{body}<cite ref="R1"/></decision></r>', encoding="utf-8")
    monkeypatch.setattr(m, "RECORDS", str(tmp_path))
    monkeypatch.setattr(m, "load_references", lambda: ({"R1": {"quote": quote, "verified": verified}}, None))
    argv(monkeypatch)
    assert m.main() == code
    assert ("quoted passage is not the text" in capsys.readouterr().out) is (code == 1)
