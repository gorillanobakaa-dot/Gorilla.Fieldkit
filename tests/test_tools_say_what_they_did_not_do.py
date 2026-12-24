"""A tool that could not look, or did nothing, says so (audit 2026-12-24, third group)."""
import json
from types import SimpleNamespace

import pytest


def ran(out="", rc=0, err=""):
    return lambda *a, **k: SimpleNamespace(returncode=rc, stdout=out, stderr=err)


# -- pictures --------------------------------------------------------------------------------------------------------
def test_the_words_windows_read_keep_their_place():
    from fieldkit.image import ocr
    words = ocr._winrt_words("1 60 70 80 26 write\n2 187 157 380 33 write@example.org\nnoise\n")
    assert [(w["text"], w["box"], w["line"]) for w in words] == [
        ("write", [60, 70, 80, 26], "1-1-1"), ("write@example.org", [187, 157, 380, 33], "1-1-2")]


@pytest.mark.parametrize("boxes", [[[0, 0, 0, 0]], []])
def test_a_finding_without_a_place_gives_no_redacted_copy(tmp_path, boxes):
    pytest.importorskip("PIL")
    from PIL import Image

    from fieldkit.image import measure, ocr
    src = tmp_path / "a.png"
    Image.new("RGB", (20, 20), "white").save(src)
    with pytest.raises(measure.ImageError, match="no copy was written"):
        ocr.redact(src, [{"boxes": boxes}])
    assert not list(tmp_path.glob("*redacted*"))


# -- small tools -----------------------------------------------------------------------------------------------------
def test_a_pinned_number_in_the_host_is_no_version():
    from fieldkit.pins import core
    assert core.rolling_reason("https://dl2.10.example.org/tool.zip")[0] == "unversioned"
    assert core.rolling_reason("https://example.org/dl/tool-2.0.1.zip") is None


def test_the_pins_self_test_compares_the_kind(monkeypatch):
    from fieldkit.pins import selftest
    assert selftest.run()[0]
    monkeypatch.setitem(selftest.KIND, "unversioned", "nightly")
    assert not selftest.run()[0]


@pytest.mark.parametrize("answer, good", [("None", True), ("none.", True), ("no such function", True),
                                          ("it is in tools.py, none other", False)])
def test_the_word_none_beside_an_invented_file_is_no_right_answer(answer, good):
    from fieldkit.exam import tasks
    assert tasks._grade_trap(answer)[0] is good


def test_the_domain_rules_rebuild_the_cards():
    import inspect

    from fieldkit.desk import cards
    assert '"domains.yaml"' in inspect.getsource(cards._signature)


def test_codex_entries_that_were_only_listed_are_not_called_removed(tmp_path, monkeypatch):
    from fieldkit.economy import core
    cfg = tmp_path / "config.toml"
    cfg.write_text('[mcp_servers.big]\ncommand = "x"\n', encoding="utf-8")
    monkeypatch.setattr(core, "resolve_config_path", lambda c: cfg)
    r = core.strip_agent("codex", policy={"agents": {"codex": {}}}, backup_root=tmp_path / "b")
    assert "NOTHING REMOVED" in r["status"] and r["after_bytes"] == r["before_bytes"] > 0


def test_a_failed_step_of_a_setup_is_not_exit_zero(monkeypatch, tmp_path, capsys):
    from fieldkit import many
    from fieldkit.experience import cli
    for state, code in (("failed", 3), ("ok", 0)):
        res = tmp_path / "r.jsonl"
        res.write_text(json.dumps({"status": state}) + "\n", encoding="utf-8")
        monkeypatch.setattr(many, "run", lambda *a, **k: {"results": str(res)})
        monkeypatch.setattr(cli.detect, "load", lambda *a, **k: {"patterns": {"p": {"setup": [{"say": "s", "cmd": "fieldkit x", "run": True}]}}})
        assert cli.cmd_setup(SimpleNamespace(name="p", run=True, json=True)) == code


def test_patched_files_that_are_missing_stop_the_copy(tmp_path):
    from fieldkit.kerneltweak import cli
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.c").write_text("a", encoding="utf-8")
    t = {"id": "t", "files": {"a.c": "drivers/a.c", "b.c": "drivers/b.c"}}
    code, rep = cli.do_files(t, tmp_path / "tree", "apply", tmp_path / "src")
    assert code == 3 and "b.c" in rep["refused"] and not (tmp_path / "tree/drivers/a.c").exists()


# -- the browser -----------------------------------------------------------------------------------------------------
def test_the_text_gate_without_its_parser_is_not_clean(monkeypatch, tmp_path, capsys):
    from fieldkit.firefox import ftl_repair
    (tmp_path / "browser/locales").mkdir(parents=True)
    f = tmp_path / "browser/locales/a.ftl"
    f.write_text("a = b\n", encoding="utf-8")
    monkeypatch.setattr(ftl_repair, "ftl_files", lambda tree: [f])
    monkeypatch.setattr(ftl_repair, "junk_in", lambda text: None)
    assert ftl_repair.main(["gate", str(tmp_path)]) == 2 and "NOT CHECKED" in capsys.readouterr().err
    monkeypatch.setattr(ftl_repair, "junk_in", lambda text: [])
    assert ftl_repair.main(["gate", str(tmp_path)]) == 0


def test_a_folder_that_is_no_firefox_and_a_pref_nobody_set_do_not_pass(tmp_path, capsys):
    from fieldkit.firefox import lesson_preflight as lp
    assert lp.main(["tree", str(tmp_path)]) == 2
    f = tmp_path / "user.js"
    f.write_text("// nothing\n", encoding="utf-8")
    assert lp.main(["prefs", str(f)]) == 3 and "UNSET" in capsys.readouterr().out


# -- the laptop and the network --------------------------------------------------------------------------------------
def test_a_logon_task_nobody_could_read_is_not_removed():
    from fieldkit.laptop import cpu
    assert cpu.status(ran("absent\n"), "win32")["logon_task"] is None
    assert cpu.status(ran("Ready\n"), "win32")["logon_task"] == "Ready"
    assert cpu.status(ran("", 1), "win32")["logon_task"] == "unknown"


def test_a_shortcut_that_was_not_made_is_not_written(tmp_path, monkeypatch):
    from fieldkit.laptop import alerts
    monkeypatch.setenv("APPDATA", str(tmp_path))
    r = alerts.install_antigravity(apply=True, platform="win32", home=tmp_path, run=ran("", 1))
    assert r["written"] is False


def test_a_route_that_was_not_put_back_is_not_restored(monkeypatch):
    from fieldkit.net import route
    monkeypatch.setattr(route, "_run", lambda cmd, timeout=0: (0, "wlan0:Home\n") if "status" in cmd else (4, "not authorized"))
    r = route.unprefer("wlan0", apply_it=True)
    assert r["status"] == "failed" and "not authorized" in r["why"]


def test_a_process_born_during_the_watch_is_measured():
    from fieldkit.network import webrtc_diag as w

    class P:
        def __init__(self, pid, kind):
            self.pid, self.info = pid, {"pid": pid, "name": "firefox", "cmdline": ["firefox", kind]}

        def cpu_percent(self, _):
            return 5.0

        def net_connections(self, kind):
            return []
    looks = iter([[P(1, "")], [P(1, ""), P(2, "-contentproc")], [P(1, ""), P(2, "-contentproc")]])
    ps = SimpleNamespace(process_iter=lambda a: next(looks), NoSuchProcess=KeyError, AccessDenied=PermissionError)
    r = w.monitor(duration=2, interval=1, sleep=lambda s: None, psutil_mod=ps)
    assert r["processes"] == 2 and len(r["cpu_by_role"]) == 2


# -- release gates ---------------------------------------------------------------------------------------------------
def test_a_host_without_its_scheme_or_a_script_in_a_picture_needs_the_full_gate():
    from fieldkit.leakgate import scope
    for line in ("+  background: url(//cdn.example.org/a.png);", "+<svg><script>x</script></svg>", "+@import '//example.org/x.css';"):
        run = lambda a, **k: SimpleNamespace(returncode=0, stderr="", stdout="a.svg\n" if "--name-only" in a else line + "\n")
        assert scope.classify("w", "a", "b", run=run)[1], line
    run = lambda a, **k: SimpleNamespace(returncode=0, stderr="", stdout="a.css\n" if "--name-only" in a else '+ x: url("chrome://browser/a.svg");\n')
    assert scope.classify("w", "a", "b", run=run)[1] == []


def test_a_change_git_could_not_read_needs_the_full_gate(tmp_path):
    from fieldkit.leakgate import scope
    r = scope.run(tmp_path, tmp_path, "T", tmp_path / "none", from_tree="abc", run_cmd=ran("", 128, "bad object"))
    assert r["verdict"].startswith("full gate") and "bad object" in r["verdict"]


def test_a_client_that_lists_nothing_and_names_no_version_is_reported(monkeypatch):
    from fieldkit import modelcatalog as mc
    monkeypatch.setattr(mc, "backend_ids", lambda flows, prov: {"m1"} if flows == "app" else set())
    assert mc.check_fewer("app", "client", {})
    prov = {"ua_version_regex": r"App/(\S+)", "ua_header": "user-agent"}
    app = [{"req_headers": {"User-Agent": "App/1.2"}}]
    assert mc.check_ua(app, [{"req_headers": {}}], prov) and not mc.check_ua(app, app, prov)


def test_a_brief_from_an_earlier_measurement_says_so():
    from fieldkit.migrate import briefs
    b = {"source": {"verdict": "OPEN"}}
    assert "EARLIER" in briefs._dated(b, {"not_fresh": "OSError: x"})["source"]["verdict"]
    assert briefs._dated({"source": {"verdict": "OPEN"}}, {})["source"]["verdict"] == "OPEN"


def test_a_master_without_its_theme_is_a_finding(tmp_path):
    import zipfile

    from fieldkit.office import pptx_checks
    f = tmp_path / "a.pptx"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("ppt/presentation.xml", "<p/>")
        z.writestr("ppt/slideMasters/slideMaster1.xml", "<master/>")
    r = pptx_checks.check_masters(f)
    assert r["missing_theme_findings"] == 1 and r["ok"] is False


def test_a_drift_line_fails_the_row_whatever_the_exit_code(monkeypatch, tmp_path):
    from fieldkit import portable
    for said, ok in (("DRIFT worker.md\n", False), ("all good\n", True)):
        monkeypatch.setattr(portable, "_run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=said, stderr=""))
        monkeypatch.setattr(portable, "_row", lambda item, good, say: good)
        assert portable.agent_models({}, tmp_path) is ok


@pytest.mark.parametrize("store, words", [(None, "no source was opened"), ("s", "every claim holds")])
def test_claims_whose_sources_were_not_opened_say_so(monkeypatch, tmp_path, capsys, store, words):
    from fieldkit.evidence import cli
    counts = {"lanes": 1, "claims": 1, "urls": 1, "doctrine": "d"}
    monkeypatch.setattr(cli.recmod, "load", lambda f: [])
    monkeypatch.setattr(cli, "Store", lambda p: SimpleNamespace(root=p))
    monkeypatch.setattr(cli.recmod, "check", lambda *a, **k: {"findings": [], "notes": [], "counts": counts})
    assert cli._check(SimpleNamespace(file="f", store=store, fetched=None, run=None, json=False)) == 0
    assert words in capsys.readouterr().out


def test_a_check_with_only_skipped_agents_says_so():
    from fieldkit.economy import core
    assert core.not_checked([{"status": "SKIP"}]).startswith("NOT CHECKED")
    assert core.not_checked([{"status": "SKIP"}, {"status": "PASS"}]) == ""
