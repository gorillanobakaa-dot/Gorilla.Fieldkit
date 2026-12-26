"""Tests for the unified AI profile cleaner engine (fieldkit/capture/profiles.py + profiles.yaml).

All filesystem operations run strictly inside pytest's tmp_path. Never touches real user profiles.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil

import pytest

from fieldkit.capture import cli as capture_cli, profiles as P, retention


ALL_TEN = (
    "antigravity", "bob", "claude", "codex", "copilot",
    "gemini", "gorilla-opencode", "kiro", "opencode", "qwen",
)


def _fake_recycle(recycled: list[Path]):
    def _fn(path):
        p = Path(path)
        recycled.append(p)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
        return {"ok": True, "exit": 0, "output": f"recycled {p}", "error": ""}
    return _fn


def test_all_ten_profiles_and_aliases_load():
    assert tuple(P.profile_names()) == ALL_TEN
    assert P.resolve_profile("claud") == "claude"
    assert P.resolve_profile("claude-desktop") == "claude"
    assert P.resolve_profile("kirocrew") == "kiro"
    assert P.resolve_profile("gorilla") == "gorilla-opencode"
    assert P.resolve_profile("gh-copilot") == "copilot"
    assert P.resolve_profile("bobide") == "bob"
    assert P.resolve_profile("qwen-code") == "qwen"
    assert P.resolve_profile("gemini-cli") == "gemini"
    assert P.resolve_profile("open-code") == "opencode"
    assert P.resolve_profile("agy") == "antigravity"
    assert P.resolve_profile("codex-cli") == "codex"
    assert P.resolve_profile("nonexistent-app") is None
    for app in ALL_TEN:
        roots, rules, mapped, _ = P.discover(app)
        assert roots and rules and mapped, app


@pytest.mark.parametrize("expr", [
    "30s", "1m", "30m", "half an hour", "24h", "7d", "2 weeks", "4w", "12mo", "1 month", "1y", "100y",
])
def test_age_cutoff_spellings(expr):
    now = datetime(2024, 3, 31, 12, 0, 0, tzinfo=timezone.utc)
    cut = P.age_cutoff(expr, now=now)
    assert cut < now


def test_age_cutoff_calendar_leap_year():
    leap = datetime(2024, 2, 29, 12, 0, 0, tzinfo=timezone.utc)
    assert P.age_cutoff("1y", now=leap) == datetime(2023, 2, 28, 12, 0, 0, tzinfo=timezone.utc)
    assert retention.age_cutoff("1mo", now=datetime(2024, 3, 31, 0, 0, tzinfo=timezone.utc)) == datetime(2024, 2, 29, 0, 0, tzinfo=timezone.utc)


def test_terminal_args_aliases_and_unknown_rejected():
    assert P.terminal_args(["clean", "slate", "30s"]) == ["--clean-slate", "--older-than", "30s"]
    assert P.terminal_args(["clear", "slate", "2", "weeks"]) == ["--clean-slate", "--older-than", "2weeks"]
    assert P.terminal_args(["preview", "all"]) == ["--preview"]
    assert P.terminal_args(["show", "targets"]) == ["--show-targets"]
    assert P.terminal_args(["clean", "slate", "--dry-run"]) == ["--dry-run"]
    assert P.terminal_args(["?"]) == ["--help"]
    assert P.main("claude", ["clen-slat"]) == 2


def test_git_checkout_inside_selected_folder_is_kept(tmp_path, monkeypatch):
    """A Git checkout, linked worktree, or bare repo inside a selected folder must NEVER be selected."""
    monkeypatch.setattr(P, "processes", lambda pattern: [])
    native = tmp_path / "agy-profile"
    scratch = native / "scratch"
    repo = scratch / "sensors-gorilla"
    (repo / ".git").mkdir(parents=True)
    (repo / "main.py").write_text("print(1)\n", encoding="utf-8")

    worktree = scratch / "wt-linked"
    worktree.mkdir(parents=True)
    (worktree / ".git").write_text("gitdir: /somewhere\n", encoding="utf-8")
    (worktree / "a.txt").write_text("hi\n", encoding="utf-8")

    bare = scratch / "bare-repo"
    for sub in ("HEAD", "objects", "refs"):
        (bare / sub).mkdir(parents=True)

    junk = scratch / "temp-note.txt"
    junk.write_text("disposable\n", encoding="utf-8")

    rep = tmp_path / "report.json"
    rc = P.main("antigravity", [
        "preview", "--skip-appdata", "--root", f"native={native}",
        "--root", f"native-ide={tmp_path / 'absent1'}",
        "--root", f"native-cli={tmp_path / 'absent2'}",
        "--root", f"backup={tmp_path / 'absent3'}",
        "--report", str(rep),
    ])
    assert rc == 0
    data = json.loads(rep.read_text(encoding="utf-8"))
    selected_paths = {Path(item["path"]) for item in data["items"]}
    assert junk in selected_paths
    assert repo not in selected_paths
    assert worktree not in selected_paths
    assert bare not in selected_paths
    assert any("sensors-gorilla" in msg for msg in data["retained"])
    assert any("wt-linked" in msg for msg in data["retained"])
    assert any("bare-repo" in msg for msg in data["retained"])


def test_signin_and_exclusions_are_kept(tmp_path, monkeypatch):
    """Sign-in files, credentials, settings, and Antigravity cache exclusions must stay untouched."""
    monkeypatch.setattr(P, "processes", lambda pattern: [])
    codex_home = tmp_path / "codex-profile"
    (codex_home / "sessions").mkdir(parents=True)
    (codex_home / "sessions" / "old.jsonl").write_text("{}\n", encoding="utf-8")
    (codex_home / "auth.json").write_text('{"token":"x"}\n', encoding="utf-8")
    (codex_home / "config.toml").write_text("model='x'\n", encoding="utf-8")
    (codex_home / "sessions" / "oauth_creds.json").write_text("{}\n", encoding="utf-8")
    (codex_home / "sessions" / "my_api_key.txt").write_text("x\n", encoding="utf-8")
    (codex_home / "sessions" / "client.pem").write_text("x\n", encoding="utf-8")

    rep = tmp_path / "codex.json"
    rc = P.main("codex", [
        "preview", "--root", f"native={codex_home}",
        "--root", f"temp={tmp_path / 'absent-t'}",
        "--report", str(rep),
    ])
    assert rc == 0
    data = json.loads(rep.read_text(encoding="utf-8"))
    selected_names = {Path(item["path"]).name for item in data["items"]}
    assert "old.jsonl" in selected_names
    for secret in ("auth.json", "config.toml", "oauth_creds.json", "my_api_key.txt", "client.pem"):
        assert secret not in selected_names

    # Antigravity cache excludes onboarding.json and default_project_id.txt
    agy = tmp_path / "agy-cache"
    (agy / "cache").mkdir(parents=True)
    (agy / "cache" / "onboarding.json").write_text("{}\n", encoding="utf-8")
    (agy / "cache" / "default_project_id.txt").write_text("proj\n", encoding="utf-8")
    (agy / "cache" / "stale.bin").write_text("cache\n", encoding="utf-8")
    rep2 = tmp_path / "agy.json"
    rc2 = P.main("antigravity", [
        "preview", "--skip-appdata", "--root", f"native={agy}",
        "--root", f"native-ide={tmp_path / 'a1'}",
        "--root", f"native-cli={tmp_path / 'a2'}",
        "--root", f"backup={tmp_path / 'a3'}",
        "--report", str(rep2),
    ])
    assert rc2 == 0
    names2 = {Path(item["path"]).name for item in json.loads(rep2.read_text(encoding="utf-8"))["items"]}
    assert "stale.bin" in names2
    assert "onboarding.json" not in names2
    assert "default_project_id.txt" not in names2


def test_running_app_stops_cleaning(tmp_path, monkeypatch):
    """If the target app has a running process, clean slate / apply must refuse and move nothing."""
    monkeypatch.setattr(P, "processes", lambda pattern: [42424])
    native = tmp_path / "gemini-home"
    (native / "logs").mkdir(parents=True)
    log_file = native / "logs" / "run.log"
    log_file.write_text("hello\n", encoding="utf-8")

    recycled = []
    rep = tmp_path / "running.json"
    rc = P.main("gemini", [
        "clean", "slate", "--yes", "--root", f"native={native}", "--report", str(rep),
    ], recycle_fn=_fake_recycle(recycled))
    assert rc == 3
    assert log_file.is_file()
    assert not recycled
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert data["mode"] == "failed"
    assert any("42424" in err for err in data["errors"])


def test_apply_restore_overwrite_refusal_and_purge_to_trash(tmp_path, monkeypatch):
    """Full lifecycle: --apply -> --restore (refuses overwrite) -> restore -> --apply -> --purge (to Trash, not delete)."""
    monkeypatch.setattr(P, "processes", lambda pattern: [])
    native = tmp_path / "qwen-profile"
    (native / "logs").mkdir(parents=True)
    (native / "cache").mkdir(parents=True)
    f1 = native / "logs" / "old.log"
    f2 = native / "cache" / "c.bin"
    f1.write_text("old log\n", encoding="utf-8")
    f2.write_text("cache\n", encoding="utf-8")

    common = [
        "--skip-appdata",
        "--root", f"native={native}",
        "--root", f"runtime={tmp_path / 'absent-rt'}",
    ]
    # 1. Apply to local quarantine
    rep_apply = tmp_path / "apply.json"
    rc = P.main("qwen", ["--apply", "--yes", *common, "--report", str(rep_apply)])
    assert rc == 0
    assert not f1.exists() and not f2.exists()
    d_apply = json.loads(rep_apply.read_text(encoding="utf-8"))
    assert d_apply["mode"] == "quarantined" and d_apply["moved"] == 2
    manifest = Path(d_apply["manifests"][0])
    assert manifest.is_file()

    # 2. Recreate f1 -> restore must refuse to overwrite
    f1.write_text("recreated\n", encoding="utf-8")
    rep_refuse = tmp_path / "restore-refuse.json"
    rc_refuse = P.main("qwen", ["--restore", str(manifest), "--yes", *common, "--report", str(rep_refuse)])
    assert rc_refuse == 3
    assert f1.read_text(encoding="utf-8") == "recreated\n"

    # 3. Remove recreated f1 -> restore succeeds
    f1.unlink()
    rep_ok = tmp_path / "restore-ok.json"
    rc_ok = P.main("qwen", ["--restore", str(manifest), "--yes", *common, "--report", str(rep_ok)])
    assert rc_ok == 0
    assert f1.read_text(encoding="utf-8") == "old log\n"
    assert f2.read_text(encoding="utf-8") == "cache\n"

    # 4. --purge sends quarantine to Trash (via recycle_fn), never deletes directly
    recycled: list[Path] = []
    rep_apply2 = tmp_path / "apply2.json"
    assert P.main("qwen", ["--apply", "--yes", *common, "--report", str(rep_apply2)]) == 0
    manifest2 = Path(json.loads(rep_apply2.read_text(encoding="utf-8"))["manifests"][0])
    rep_purge = tmp_path / "purge.json"
    rc_purge = P.main("qwen", ["--purge", str(manifest2), "--yes", *common, "--report", str(rep_purge)],
                      recycle_fn=_fake_recycle(recycled))
    assert rc_purge == 0
    assert recycled == [manifest2.parent]
    assert not manifest2.parent.exists()


def test_clean_slate_one_step_with_age_filter_and_cli_dispatch(tmp_path, monkeypatch):
    """capture clean APP clean slate 30s recycles old items, keeps recent items, leaves no staging folder."""
    monkeypatch.setattr(P, "processes", lambda pattern: [])
    native = tmp_path / "gemini-cli"
    (native / "logs").mkdir(parents=True)
    old_file = native / "logs" / "old.log"
    new_file = native / "logs" / "new.log"
    old_file.write_text("old\n", encoding="utf-8")
    new_file.write_text("new\n", encoding="utf-8")
    old_ts = os.path.getmtime(old_file) - 3600
    os.utime(old_file, (old_ts, old_ts))

    recycled: list[Path] = []
    rep = tmp_path / "cs.md"
    monkeypatch.setattr(P, "_recycle_folder", lambda folder, recycle_fn=None: _fake_recycle(recycled)(folder))
    rc = capture_cli.main([
        "clean", "gemini", "clean", "slate", "30s", "--yes", "--inventory",
        "--root", f"native={native}", "--report", str(rep),
    ])
    assert rc == 0
    assert not old_file.exists()
    assert new_file.is_file()
    assert len(recycled) == 1
    assert not any(p.name.startswith(P.PREFIX) and p.name != f"{P.PREFIX}locks" for p in native.iterdir())
    assert rep.is_file()
    assert rep.with_suffix(".inventory.json").is_file()


def test_capture_clean_list_apps(capsys):
    rc = capture_cli.main(["clean", "--list", "--json"])
    assert rc == 0
    rows = json.loads(capsys.readouterr().out)
    assert sorted(r["id"] for r in rows) == list(ALL_TEN)


@pytest.mark.timeout(60, method="thread")       # no signal handler: the leak guard counts a changed SIGALRM
def test_restore_with_details_asks_before_the_file_list(tmp_path, monkeypatch):
    """G19.147: the question stands on the first screen; the list is behind `list`."""
    from fieldkit import asking
    monkeypatch.setattr(P, "processes", lambda pattern: [])
    native = tmp_path / "qwen-profile"
    (native / "logs").mkdir(parents=True)
    for i in range(30):
        (native / "logs" / f"f{i}.log").write_text("x", encoding="utf-8")
    common = ["--skip-appdata", "--root", f"native={native}", "--root", f"runtime={tmp_path / 'absent-rt'}"]
    rep = tmp_path / "apply.json"
    assert P.main("qwen", ["--apply", "--yes", *common, "--report", str(rep)]) == 0
    manifest = json.loads(rep.read_text(encoding="utf-8"))["manifests"][0]
    monkeypatch.setattr(P, "console_input_available", lambda: True)
    answers = iter(["list", "n"])
    monkeypatch.setattr(P.sys, "stdin", type("S", (), {"readline": lambda self: next(answers) + "\n"})())
    with asking.counting() as seen:
        P.main("qwen", ["--restore", manifest, "--details", *common, "--report", str(tmp_path / "r.json")])
    assert seen.first is not None and seen.first <= asking.MOST
    assert seen.lines - seen.first >= 30            # every one of the 30 files, behind `list`


def test_restore_list_names_every_file_inside_a_folder_object(tmp_path):
    """G19.147: a folder object is listed with each file in it, so the list behind `list` is the whole restore."""
    folder = tmp_path / "q" / "cache"
    (folder / "sub").mkdir(parents=True)
    (folder / "a.bin").write_text("x", encoding="utf-8")
    (folder / "sub" / "b.bin").write_text("y", encoding="utf-8")
    lines = P.restore_lines([(folder, tmp_path / "home" / "cache", 2)])
    assert len(lines) == 3 and str(tmp_path / "home" / "cache" / "sub" / "b.bin") in lines[-1] + lines[-2]


def test_a_stream_of_the_programs_own_is_never_swapped_for_the_console(monkeypatch):
    """2026-12-25: on Windows a test's typed answer and its counted screen were swapped for the real console, and
    CI stood still for 89 minutes at a keyboard nobody sat at. A missing stream is still given one."""
    import io
    typed, shown = io.StringIO("n\n"), io.StringIO()
    monkeypatch.setattr(P.sys, "stdin", typed)
    monkeypatch.setattr(P.sys, "stdout", shown)
    monkeypatch.setattr(P.sys, "stderr", shown)
    P.restore_windows_console_streams()
    assert P.sys.stdin is typed and P.sys.stdout is shown and P.sys.stderr is shown
