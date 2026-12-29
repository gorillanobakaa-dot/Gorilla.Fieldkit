"""Core: host facts, settings expansion, process runner, privacy scan, inventory."""
import json
import os
import sys
from pathlib import Path

import pytest

from fieldkit.core import privacy, settings
from fieldkit.core.host import find_tool, host, platform_ok
from fieldkit.core.proc import AGENT_ENV, Runner


def test_host_is_consistent():
    h = host()
    assert h["system"] in ("Windows", "Linux", "Darwin")
    assert h["is_windows"] != h["is_linux"] or h["system"] == "Darwin"
    json.dumps(h)                                    # JSON-safe


def test_platform_ok():
    assert platform_ok(None) and platform_ok([])
    here = "windows" if host()["is_windows"] else "linux"
    other = "linux" if here == "windows" else "windows"
    assert platform_ok([here]) and not platform_ok([other])


def test_find_tool_finds_python_and_not_nonsense():
    assert find_tool(Path(sys.executable).stem) or find_tool("python3") or find_tool("python")
    assert find_tool("definitely-not-a-real-tool-xyz") is None


def test_settings_expand_vars(tmp_path, monkeypatch):
    local = {"kernel": {"workdir": "/tmp/kb"}}
    monkeypatch.setenv("FIELDKIT_TEST_VAR", "abc")
    got = settings.expand({"a": "${HOME}/x", "b": ["${ENV:FIELDKIT_TEST_VAR}"], "c": "${LOCAL:kernel.workdir}"},
                          local=local)
    assert got["a"] == str(Path.home()) + "/x"
    assert got["b"] == ["abc"] and got["c"] == "/tmp/kb"


def test_settings_toolbox_default_and_local_override(tmp_path):
    """${TOOLBOX}: Documents/Gorilla.Toolbox unless the machine names another folder (owner, 2026-12-13)."""
    assert settings.expand("${TOOLBOX}/Gorilla.Size", local={}) == str(settings._documents() / "Gorilla.Toolbox") + "/Gorilla.Size"
    assert settings.expand("${TOOLBOX}/x", local={"toolbox_dir": str(tmp_path)}) == str(tmp_path) + "/x"
    assert settings.expand("${TOOLBOX}", local={"toolbox_dir": "${HOME}/tb"}) == str(Path.home()) + "/tb"


def test_settings_strict_refuses_unknown():
    with pytest.raises(settings.SettingsError):
        settings.expand("${LOCAL:nope.nothing}", local={})
    assert settings.expand("${LOCAL:nope}", local={}, strict=False) == "${LOCAL:nope}"


def test_settings_local_default_when_the_machine_sets_no_key():
    """${LOCAL:key=default}: the machine's value wins, the default fills in (2026-11-11, P27 firefox.version)."""
    assert settings.expand("${LOCAL:firefox.version=158.0}", local={}) == "158.0"
    assert settings.expand("${LOCAL:firefox.version=158.0}", local={"firefox": {"version": "160.0"}}) == "160.0"
    assert settings.expand("${LOCAL:a.b=}", local={}) == ""


def test_local_settings_of_a_worktree_fall_back_to_the_main_checkout(tmp_path, monkeypatch):
    """A linked worktree has no fieldkit.local.json (git-ignored): it reads the main checkout's (2026-11-11, P27)."""
    main, wt = tmp_path / "main", tmp_path / "wt"
    (main / "fieldkit").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    (main / ".git" / "worktrees" / "wt" / "commondir").write_text("../..\n")
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'wt'}\n")
    (main / "fieldkit.local.json").write_text('{"firefox": {"version": "160.0"}}')
    monkeypatch.setattr(settings, "ROOT", wt)
    assert settings.local_settings() == {"firefox": {"version": "160.0"}}
    (wt / "fieldkit.local.json").write_text('{"own": 1}')
    assert settings.local_settings() == {"own": 1}


def test_settings_reads_three_formats(tmp_path):
    (tmp_path / "a.json").write_text('{"x": 1}')
    (tmp_path / "a.yaml").write_text("x: 1\n")
    (tmp_path / "a.toml").write_text("x = 1\n")
    for ext in ("json", "yaml", "toml"):
        assert settings.read_file(tmp_path / f"a.{ext}") == {"x": 1}


def test_runner_logs_and_strips_agent_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    r = Runner(tmp_path).run([sys.executable, "-c", "import os,sys; print('CLAUDECODE' in os.environ); sys.exit(3)"])
    assert r.returncode == 3 and not r.ok
    assert r.stdout.strip() == "False"               # stripped for the child
    assert Path(r.log).is_file() and "rc=3" in Path(r.log).read_text()
    assert "CLAUDECODE" in AGENT_ENV


def test_runner_refuses_to_stop_foreign_pid(tmp_path):
    with pytest.raises(PermissionError):
        Runner(tmp_path).stop(os.getpid())            # we did not start ourselves


def test_runner_timeout(tmp_path):
    r = Runner(tmp_path).run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)   # hang-only: nothing depends on the start
    assert r.returncode == 124 and "timed out" in r.stderr


def test_runner_missing_program(tmp_path):
    r = Runner(tmp_path).run(["no-such-program-xyz"])
    assert r.returncode == 127


# -- privacy -------------------------------------------------------------------
FAKE_TOKEN = "ghp_" + "A1b2C3d4" * 5                 # built at runtime, not a real token


def test_privacy_finds_secrets_paths_emails_terms():
    text = "\n".join([f"url = https://{FAKE_TOKEN}@github.com/x/y.git",  # privacy-scan: allow
                      r"log at C:\Users\someone\Documents\x.txt",  # privacy-scan: allow
                      "home /home/someone/.bashrc",  # privacy-scan: allow
                      "mail person@realdomain.co.uk",  # privacy-scan: allow
                      "by Jane Q Public"])
    text = text.replace("  # privacy-scan: allow", "")
    kinds = {f["kind"] for f in privacy.scan_text(text, terms=["Jane Q Public"])}
    assert {"github-token", "url-credentials", "windows-user-path", "linux-home-path", "email", "private-term"} <= kinds


def test_privacy_masks_and_allows_placeholders():
    hits = privacy.scan_text(f"token {FAKE_TOKEN}")
    assert FAKE_TOKEN not in json.dumps(hits)        # never echoed whole
    assert privacy.scan_text("contact noreply@example.com, C:\\Users\\Public\\x") == []
    assert privacy.scan_text(r"docs say C:\Users\<name>\Documents") == []     # a placeholder, not a person
    assert privacy.scan_text(r"see /home/you/.config, C:\Users\me\x and C:\Users\..") == []   # doc placeholders
    assert privacy.scan_text(r"(C:\\Users\\.., /home/you) and C:\Users\me;") == []      # trailing punctuation
    assert privacy.scan_text("C:" + "\\Users\\" + "gorilla9" + "\\x,")                # a name still counts
    assert privacy.scan_text("/home/" + "gorilla9/.bashrc")                       # a real-looking name still counts


FAKE_GOOGLE_SECRET = "GOCSPX" + "-" + "Ab1_" * 7                 # 28 characters after the dash, built at runtime


def test_privacy_finds_a_google_oauth_client_secret():
    # 2026-10-19: a room line printed one and nothing redacted it
    hits = privacy.scan_text(f'secret = "{FAKE_GOOGLE_SECRET}"')
    assert [h["kind"] for h in hits] == ["google-oauth-secret"]
    assert FAKE_GOOGLE_SECRET not in json.dumps(hits)
    assert privacy.scan_text("GOCSPX" + "-short") == []          # not the shape of a secret
    # a vendor's public installed-app secret, kept on purpose, carries the allow mark and its reason
    assert privacy.scan_text(f'"{FAKE_GOOGLE_SECRET}" // public, shipped in the vendor app; privacy-scan: allow') == []


def test_privacy_allow_marker_only_silences_its_own_line():
    text = f"fixture {FAKE_TOKEN}  # privacy-scan: allow\nreal {FAKE_TOKEN}"
    hits = privacy.scan_text(text)
    assert {h["line"] for h in hits} == {2}


def test_privacy_git_mode_respects_gitignore(tmp_path):
    import subprocess
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(ValueError):
        privacy.scan_path(plain, terms=[], git_only=True)          # not a repo: refuse, do not guess
    tmp_path = tmp_path / "repo"
    tmp_path.mkdir()
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("secret.local.json\n")
    (tmp_path / "secret.local.json").write_text(FAKE_TOKEN)
    (tmp_path / "public.txt").write_text("fine")
    assert privacy.scan_path(tmp_path, terms=[], git_only=True) == {}
    (tmp_path / "public.txt").write_text(FAKE_TOKEN)
    assert list(privacy.scan_path(tmp_path, terms=[], git_only=True)) == [str(tmp_path / "public.txt")]


def test_privacy_term_in_parent_folder_is_not_a_finding(tmp_path):
    d = tmp_path / "jdoe-projects"
    d.mkdir()
    (d / "notes.txt").write_text("fine")
    assert privacy.scan_path(d, terms=["jdoe"]) == {}               # location is not published
    (d / "jdoe-cv.txt").write_text("fine")
    assert list(privacy.scan_path(d, terms=["jdoe"])) == [str(d / "jdoe-cv.txt")]


def test_privacy_scan_path_skips_git(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text(f"url = https://{FAKE_TOKEN}@github.com/a/b")  # privacy-scan: allow
    (tmp_path / "clean.txt").write_text("nothing here")
    assert privacy.scan_path(tmp_path, terms=[]) == {}
    (tmp_path / "leak.txt").write_text(FAKE_TOKEN)
    assert list(privacy.scan_path(tmp_path, terms=[])) == [str(tmp_path / "leak.txt")]


def test_inventory_classifies(tmp_path):
    sys.path.insert(0, str(settings.ROOT))
    import inventory
    c = inventory.classify(["a/tests/test_x.py", "b/run.py", "c/conf.yaml", "d/SKILL.md", "e/x_test.go"])
    assert len(c["tests"]) == 2 and c["code"] == ["b/run.py"] and c["config"] == ["c/conf.yaml"]
    assert c["skills"] == ["d/SKILL.md"]


def test_privacy_looks_inside_zips_and_office_files(tmp_path):
    import zipfile
    z = tmp_path / "handover.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Fieldkit/clean.py", "print('ok')\n" * 50)
        zf.writestr("Fieldkit/leak.cfg", "token = " + FAKE_TOKEN + "\n")
    rep = privacy.scan_path(tmp_path, terms=[])
    assert list(rep) == [f"{z}!Fieldkit/leak.cfg"]
    assert rep[f"{z}!Fieldkit/leak.cfg"][0]["kind"] == "github-token"


def test_privacy_scan_of_a_missing_path_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        privacy.scan_path(tmp_path / "not-there.docx")


def test_local_settings_may_use_variables_themselves():
    local = {"vault": {"root": "${HOME}/Vault"}}
    assert settings.expand("${LOCAL:vault.root}", local) == str(Path.home()) + "/Vault"


def test_privacy_says_how_many_files_it_examined(tmp_path):
    """A clean report must be distinguishable from one that read nothing.

    The count has to come back from the scanner. On 2026-10-13 the CLI counted
    its own path ARGUMENTS instead, so a folder of five files printed "out of 1
    file(s) scanned": the exact ambiguity the message was added to remove.
    """
    for n in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / n).write_text("nothing here")
    counted = []
    assert privacy.scan_path(tmp_path, terms=[], examined=counted) == {}
    assert counted == [3]

    counted = []
    privacy.scan_path(tmp_path / "a.txt", terms=[], examined=counted)
    assert counted == [1]


def test_a_private_term_matches_as_a_word_not_inside_a_domain_name():
    """2026-10-14: a five-letter name inside 36 unrelated domains in uBlock's filter lists."""
    from fieldkit.core import privacy
    hits = privacy.scan_text("||laurenberninteriors.com^\n", terms=["lauren"])
    assert [h for h in hits if h["kind"] == "private-term"] == [], hits
    hits = privacy.scan_text("written by Lauren, 2026\n", terms=["lauren"])
    assert [h["kind"] for h in hits] == ["private-term"]
    hits = privacy.scan_text("mail from lauren@example.org\n", terms=["lauren"], allow_emails=True)
    assert any(h["kind"] == "private-term" for h in hits), "a term before @ is still the term"
    hits = privacy.scan_text("/home/lauren/notes\n", terms=["lauren"], allow_paths=True)  # privacy-scan: allow
    assert any(h["kind"] == "private-term" for h in hits), "a term between slashes is still the term"


def test_self_cmd_is_an_absolute_launcher_or_the_running_python():
    """2026-10-14: a command handed to a person carries its full path."""
    import os
    from fieldkit.core import settings
    c = settings.self_cmd()
    assert os.path.isabs(c.split(" ")[0]), c


def test_the_screen_run_drops_its_own_flag_and_ends_the_log_with_the_exit_status(tmp_path):
    """2026-10-15: long pipeline runs go into GNU screen; the log's last line says how the run ended."""
    from fieldkit import cli
    a = cli.build_parser().parse_args(["pipeline", "run", "firefox-linux", "--screen", "ff158", "--only", "build"])
    cmd = cli.screen_command(a, tmp_path / "x.log", argv=["pipeline", "run", "firefox-linux", "--screen", "ff158",
                                                           "--only", "build"])
    assert "--screen" not in cmd and "ff158" not in cmd and "pipeline run firefox-linux --only build" in cmd
    import shlex                                           # the log path is quoted for sh (a C:\ path on Windows)
    assert cmd.endswith(f'echo "pipeline exit $?" >> {shlex.quote(str(tmp_path / "x.log"))}')


def test_a_pipeline_stage_reports_its_start_and_end_on_stderr_as_it_runs(tmp_path, capsys):
    """2026-10-15: a Firefox build in screen left an empty log for hours; each stage now says when it starts and ends."""
    import sys
    from fieldkit.core.pipeline import Pipeline
    stages = [{"id": "hello", "run": {"cmd": [sys.executable, "-c", "print(1)"]}}]
    Pipeline({"name": "demo", "stages": stages}, state_dir=tmp_path / "st").run(force=True)
    err = capsys.readouterr().err
    assert "demo: stage hello started" in err and "demo: stage hello " in err.split("started", 1)[1]


def test_state_root_of_a_linked_worktree_is_the_main_checkout(tmp_path):
    from fieldkit.core import settings
    main = tmp_path / "Fieldkit"
    (main / "fieldkit").mkdir(parents=True)
    gd = main / ".git" / "worktrees" / "wt1"
    gd.mkdir(parents=True)
    (gd / "commondir").write_text("../..\n", encoding="utf-8")
    wt = main / ".claude" / "worktrees" / "wt1"
    wt.mkdir(parents=True)
    (wt / ".git").write_text(f"gitdir: {gd}\n", encoding="utf-8")
    assert settings.state_root(wt) == main.resolve()
    assert settings.state_root(main) == main                       # .git is a folder: a main checkout
    assert settings.state_root(tmp_path / "nogit") == tmp_path / "nogit"
    (tmp_path / "fieldkit").mkdir(exist_ok=True)                                 # a Fieldkit folder one level up must not take over
    assert settings.state_root(main) == main
    (main / "fieldkit").rmdir()
    assert settings.state_root(wt) == wt                            # not a Fieldkit main checkout: stay put


def test_state_root_follows_only_a_gitdir_line_into_a_fieldkit_git_folder(tmp_path):
    # fieldkit mutate (2026-10-28): each case below kills a mutant the test above let through
    from fieldkit.core import settings
    main = tmp_path / "Fieldkit"
    (main / "fieldkit").mkdir(parents=True)
    gd = main / ".git" / "worktrees" / "wt1"
    gd.mkdir(parents=True)
    wt = tmp_path / "wt1"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {gd}\n", encoding="utf-8")
    assert settings.state_root(wt) == wt                            # no commondir: stay put
    (gd / "commondir").write_text("../..\n", encoding="utf-8")
    (wt / ".git").write_text("gitdir: ../Fieldkit/.git/worktrees/wt1\n", encoding="utf-8")
    assert settings.state_root(wt) == main.resolve()                # a relative gitdir is read from the worktree
    (wt / ".git").write_text(f"GITDIR:{gd}\n", encoding="utf-8")
    assert settings.state_root(wt) == wt                            # not a gitdir line: stay put
    bare = tmp_path / "repos" / "fk.git"
    (tmp_path / "repos" / "fieldkit").mkdir(parents=True)
    (bare / "worktrees" / "wt1").mkdir(parents=True)
    (bare / "worktrees" / "wt1" / "commondir").write_text("../..\n", encoding="utf-8")
    (wt / ".git").write_text(f"gitdir: {bare / 'worktrees' / 'wt1'}\n", encoding="utf-8")
    assert settings.state_root(wt) == wt                            # a bare repository has no main checkout
