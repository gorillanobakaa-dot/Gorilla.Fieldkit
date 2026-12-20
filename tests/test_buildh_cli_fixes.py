"""build-harness actions that were unreachable or wrong, found while carding every action (2026-10-18):
a NameError-class crash on success, a declared-nowhere flag, silent exits and a word taken for a file."""
import pytest

from fieldkit import cli
from fieldkit.buildh import releasecheck, reprobuild
from fieldkit.leakgate import linux


def test_leakgate_selftest_text_output_does_not_crash_when_ready(monkeypatch, capsys):
    # run() imports `settings` locally further down, so the bare name was local everywhere in run() and the
    # success line raised UnboundLocalError before printing NEXT
    monkeypatch.setattr(linux, "selftest", lambda: {"tools": {"ip": "/usr/sbin/ip"}, "root": True, "ok": True,
                                                    "missing_required": []})
    # this test is about the success line, not the system: the platform gate (linux-only card) is set aside here;
    # tests/test_platform_gate.py holds the gate itself (2026-10-20)
    from fieldkit.core import platform_gate
    monkeypatch.setattr(platform_gate, "refusal", lambda args, index=None: None)
    # since P9 the command line's door is core/crossos.py (on Windows a linux-only card offloads): run it here
    from fieldkit.core import crossos
    monkeypatch.setattr(crossos, "handle", lambda args, main, say=None, err=None: None)
    assert cli.main(["build-harness", "leakgate-selftest"]) == 0
    assert "NEXT: " in capsys.readouterr().out


def test_repro_plan_text_output_does_not_crash_when_ready(monkeypatch, capsys):
    monkeypatch.setattr(reprobuild, "plan", lambda tid: {"ok": True, "rows": [{"ok": True, "check": "c", "evidence": "e"}],
                                                         "work2": "W2", "obj2": "O2"})
    assert cli.main(["build-harness", "repro", "--task", "t1"]) == 0
    assert "window repro t1 --run" in capsys.readouterr().out


def test_release_check_fast_is_a_declared_option(monkeypatch):
    seen = {}

    def fake(tid, say, skip_post_install):
        seen["skip"] = skip_post_install
        return [{"ok": True}]
    monkeypatch.setattr(releasecheck, "run", fake)
    assert cli.main(["build-harness", "release-check", "--task", "t1", "--fast"]) == 0
    assert seen["skip"] is True
    assert cli.main(["build-harness", "release-check", "--task", "t1"]) == 0
    assert seen["skip"] is False


@pytest.mark.parametrize("args", [["vault"], ["vault", "nonsense"]])
def test_vault_without_a_known_sub_command_is_refused_not_silent(args, capsys):
    assert cli.main(["build-harness", *args]) == 2
    assert "REFUSED: vault: say what to do" in capsys.readouterr().err


def test_vault_list_is_still_a_known_sub_command(monkeypatch):
    from fieldkit.buildh import vault
    monkeypatch.setattr(vault, "listing", lambda: [])
    assert cli.main(["build-harness", "vault", "list"]) == 0


@pytest.mark.parametrize("args", [["start"], ["start", "kernel"]])
def test_start_without_firefox_is_refused_not_a_crash(args, capsys):
    assert cli.main(["build-harness", *args]) == 2                    # `start` alone was an IndexError
    assert "start firefox" in capsys.readouterr().err


def test_start_firefox_plans_a_task_and_names_the_owner_step(monkeypatch, capsys):
    from fieldkit.buildh import cli as bh
    monkeypatch.setattr(bh, "start_firefox", lambda *a, **k: {"id": "firefox-999.0", "steps": [{"id": "vault"}],
                                                              "workdir": "W"})
    assert cli.main(["build-harness", "start", "firefox"]) == 0
    out = capsys.readouterr().out
    assert "task firefox-999.0 planned: vault" in out and "build-harness approve firefox-999.0" in out


def test_describe_gives_the_step_in_words_and_refuses_an_unknown_step(monkeypatch, capsys):
    from fieldkit.buildh import task
    t = {"id": "t1", "steps": [{"id": "s1"}, {"id": "s2"}]}
    monkeypatch.setattr(task, "load", lambda tid: t)
    monkeypatch.setattr(task, "current", lambda t, *a: t["steps"][0])
    monkeypatch.setattr(task, "describe_step", lambda t, s, **k: f"step {s['id']} in words")
    assert cli.main(["build-harness", "describe", "t1"]) == 0
    assert "step s1 in words" in capsys.readouterr().out
    assert cli.main(["build-harness", "describe", "t1", "s2"]) == 0
    assert "step s2 in words" in capsys.readouterr().out
    assert cli.main(["build-harness", "describe", "t1", "nope"]) == 2


def test_log_prints_the_last_journal_events(monkeypatch, tmp_path, capsys):
    from fieldkit.buildh import task
    monkeypatch.setattr(task, "STATE", tmp_path)
    (tmp_path / "t1").mkdir()
    (tmp_path / "t1" / "journal.jsonl").write_text(
        "\n".join(f'{{"t": "2026-10-18T21:{i:02d}", "task": "t1", "event": "e{i}", "step": "s", "n": {i}}}'
                  for i in range(50)) + "\n", encoding="utf-8")
    assert cli.main(["build-harness", "log", "t1"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 40 and lines[0].split()[1] == "e10" and lines[-1].split()[1] == "e49"
    assert cli.main(["build-harness", "log", "never-started"]) == 0   # no journal yet: nothing to print


def test_carry_needs_a_commit_patches_and_a_reason():
    assert cli.main(["build-harness", "carry", "t1", "abc123"]) == 2
    assert cli.main(["build-harness", "carry", "t1", "abc123", "x.patch"]) == 2      # no --note


def test_whole_files_exits_3_when_a_whole_file_is_missing(monkeypatch, tmp_path, capsys):
    from fieldkit.buildh import lossaudit, task
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "patch_policy.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(task, "load", lambda tid: {"meta": {"harness_root": str(tmp_path)}, "workdir": str(tmp_path / "w")})
    seen = {}

    def fake(sets, tree, pol, missing):
        seen["sets"] = sets
        return {"missing": missing, "differs": [], "exempt": [], "same": 4}
    monkeypatch.setattr(lossaudit, "whole_files", lambda s, t, p: fake(s, t, p, [{"group": "08.Look", "path": "logo.png"}]))
    assert cli.main(["build-harness", "whole-files", "t1"]) == 3
    assert "MISSING 08.Look: logo.png" in capsys.readouterr().out and seen["sets"] == tmp_path / "patches"
    monkeypatch.setattr(lossaudit, "whole_files", lambda s, t, p: fake(s, t, p, []))
    assert cli.main(["build-harness", "whole-files", "t1"]) == 0


def test_every_build_harness_action_has_a_card():
    # 2026-10-18: 3 of 97 actions had a card, so an agent could not discover the rest through `fieldkit agent`/MCP
    import re
    from pathlib import Path
    import yaml
    root = Path(__file__).resolve().parents[1]
    src = (root / "fieldkit" / "cli.py").read_text(encoding="utf-8")
    start = src.index('bh.add_argument("action", choices=[') + len('bh.add_argument("action", choices=[')
    actions = re.findall(r'"([a-z0-9-]+)"', src[start:src.index("]", start)])
    cards = yaml.safe_load((root / "fieldkit" / "desk" / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    # P59: the bh-* cards are one card, build-harness; the old names are its aliases and still count
    ids = {c["id"] for c in cards} | {a for c in cards for a in (c.get("aliases") or [])}
    # public cards only: the answer must be the same on CI, where the owner's local/ does not exist
    assert len(actions) > 90
    missing = [a for a in actions if f"bh-{a}" not in ids and a not in ids]
    assert not missing, f"build-harness actions without a card (add bh-<action> to fieldkit/desk/tools.yaml): {missing}"


def test_leakgate_root_falls_back_to_harness_root_and_refuses_without_one(tmp_path):
    from fieldkit.buildh import ownercheck
    hr = tmp_path / "gorilla-firefox"
    hr.mkdir()
    t = {"meta": {"harness_root": str(hr)}}          # Linux task: no harness/gorilla_build.py
    assert ownercheck._owner_root(t) is None
    assert ownercheck.gate_root(t) == hr
    assert ownercheck.gate_root({"meta": {}}) is None
    assert ownercheck.gate_root({"meta": {"harness_root": str(tmp_path / "gone")}}) is None


def test_leakgate_command_refuses_clearly_without_any_root(monkeypatch, capsys):
    from fieldkit.buildh import task
    from fieldkit.core import platform_gate, crossos
    monkeypatch.setattr(platform_gate, "refusal", lambda args, index=None: None)
    monkeypatch.setattr(crossos, "handle", lambda args, main, say=None, err=None: None)
    monkeypatch.setattr(task, "load", lambda tid: {"id": tid, "meta": {}, "steps": []})
    rc = cli.main(["build-harness", "leakgate", "no-such-task"])
    out = capsys.readouterr()
    assert rc != 0 and "cannot find where its allowlist" in out.out + out.err


def test_gate_artifact_windows_zip_linux_deb_and_clear_refusals(tmp_path):
    from fieldkit.buildh import installertest as it
    deb = tmp_path / "gorilla-unleashed_160.0-2_amd64.deb"
    deb.write_bytes(b"x")
    res_lnx = {"artifacts": {"deb": {"file": str(deb), "sha256": "a"}}}
    assert it.gate_artifact(res_lnx, {}, linux=True) == str(deb)
    assert it.gate_artifact({"artifacts": {"zip": {"file": "C:/b.zip"}}}, {}, linux=False) == "C:/b.zip"
    import pytest
    with pytest.raises(RuntimeError, match="names no zip"):         # Windows task without a zip: refusal, not KeyError
        it.gate_artifact({"artifacts": {}}, {}, linux=False)
    with pytest.raises(RuntimeError, match=r"needs the Linux package"):   # Linux task with nothing: refusal, not KeyError 'zip'
        it.gate_artifact({"artifacts": {}}, {"workdir": str(tmp_path / "none")}, linux=True)
    # no deb recorded (build-result of a Linux task has artifacts {}): the newest one under the workdir is found
    assert it.gate_artifact({"artifacts": {}}, {"workdir": str(tmp_path)}, linux=True) == str(deb)


def test_unpack_deb_finds_the_browser_folder_and_refuses_a_non_browser(tmp_path):
    from fieldkit.leakgate import gate
    import types

    def fake(files, rc=0):
        def run(cmd, **kw):
            for f in files:
                p = tmp_path / "out" / f
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x")
            return types.SimpleNamespace(returncode=rc, stderr="boom")
        return run
    inner = gate.unpack_deb("p.deb", tmp_path / "out", runner=fake(["usr/lib/gorilla-unleashed/application.ini", "usr/lib/gorilla-unleashed/firefox"]))
    assert inner == tmp_path / "out" / "usr/lib/gorilla-unleashed"
    import pytest
    with pytest.raises(RuntimeError, match="no application.ini"):
        gate.unpack_deb("q.deb", tmp_path / "out2", runner=lambda *a, **k: types.SimpleNamespace(returncode=0, stderr=""))
    with pytest.raises(RuntimeError, match="could not unpack"):
        gate.unpack_deb("q.deb", tmp_path / "out3", runner=fake([], rc=2))


def test_embedded_hosts_reads_libxul_so_on_linux():
    from fieldkit.leakgate import audit
    import io, zipfile
    b = io.BytesIO()
    zipfile.ZipFile(b, "w").close()
    files = {"omni.ja": b.getvalue(), "browser/omni.ja": b.getvalue(), "libxul.so": b"junk https://tracker.example.org/x junk"}
    out = audit.embedded_hosts(lambda rel: files[rel])
    assert out.get("tracker.example.org") == ["libxul.so"]


def test_embedded_hosts_reads_unpacked_resources_when_there_is_no_omni_ja(tmp_path):
    from fieldkit.leakgate import audit
    (tmp_path / "browser" / "chrome").mkdir(parents=True)
    (tmp_path / "browser" / "chrome" / "a.js").write_text("fetch('https://tracker.example.org/x')")
    (tmp_path / "libxul.so").write_bytes(b"\0https://deep.example.net/y\0")
    out = audit.embedded_hosts(lambda rel: (tmp_path / rel).read_bytes(), loose_root=tmp_path)
    assert out["tracker.example.org"] == ["loose:browser/chrome/a.js"] and out["deep.example.net"] == ["libxul.so"]
    assert audit.embedded_hosts(lambda rel: (tmp_path / rel).read_bytes()) .get("tracker.example.org") is None   # old behaviour kept without loose_root


def test_build_verify_journals_build_verified_so_the_s5_gate_can_see_it(monkeypatch):
    """2026-11-15, 160: the S5 gate reads `build-verified` and names `build-verify` as its NEXT; only the build runner
    wrote the event, so verifying an existing build could never turn S5 green."""
    from fieldkit.buildh import compile as cg, task
    seen = []
    monkeypatch.setattr(task, "load", lambda tid: {"id": tid})
    monkeypatch.setattr(task, "journal", lambda t, ev, **kw: seen.append((t["id"], ev, kw)))
    monkeypatch.setattr(cg, "verify", lambda tid: [{"check": "c", "ok": True, "evidence": "e"}])
    monkeypatch.setattr(cg, "lines", lambda rows, title: [title])
    cli.main(["build-harness", "build-verify", "t1"])
    assert ("t1", "build-verified", {"ok": True, "via": "build-verify"}) in seen
    seen.clear()
    monkeypatch.setattr(cg, "verify", lambda tid: [{"check": "c", "ok": False, "evidence": "e"}])
    cli.main(["build-harness", "build-verify", "t1"])
    assert ("t1", "build-verified", {"ok": False, "via": "build-verify"}) in seen
