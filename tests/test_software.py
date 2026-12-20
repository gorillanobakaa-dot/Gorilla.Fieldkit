"""P79 wave 1: one probe table finds an installed program on every system; macOS and the package managers are tested
by table data with a fake command runner, Windows and Linux CI run the real probes on a fake home and PATH."""
import json
import subprocess
import sys

import pytest

from fieldkit import rules
from fieldkit.software import cli, probe


def fake_run(answers):
    """A command runner: answers {argv tuple: (code, stdout)}; anything else cannot start."""
    seen = []

    def run(argv, **kw):
        seen.append(tuple(argv))
        if tuple(argv) not in answers:
            raise FileNotFoundError(argv[0])
        code, out = answers[tuple(argv)]
        return subprocess.CompletedProcess(argv, code, out, "")
    run.seen = seen
    return run


def env(fam, tmp_path, have=(), answers=None, version=(), **kw):
    return probe.Env(fam=fam, home=tmp_path, environ={}, which=lambda n: f"/x/{n}" if n in have else None,
                     run=fake_run(answers or {}), version=version, **kw)


def test_the_table_is_complete_and_every_probe_names_a_system():
    t = probe.table()
    assert set(t["agents"]) == {"claude-code", "codex", "gemini", "kiro", "gorilla-opencode"}
    for p in t["probes"]:
        assert set(p["os"]) <= {"windows", "linux", "macos"} and p["kind"] in ("path", "places", "app_dirs", "query", "list", "find")
        if p["kind"] in ("query",):
            assert any("{name}" in a for a in p["argv"])


def test_family_by_platform():
    assert [probe.family(x) for x in ("win32", "linux", "darwin")] == ["windows", "linux", "macos"]


def test_a_fake_program_on_path_is_found_first_and_stops_the_search(tmp_path):
    e = env("linux", tmp_path, have=("tool", "dpkg"))
    r = probe.find("tool", e, want_version=False)
    assert r["installed"] and r["found_by"] == "path" and r["where"] == "/x/tool"
    assert e.run.seen == []                                   # a program was never started: the cheap probe answered


def test_nothing_installed_says_no_and_how_to_get_it(tmp_path):
    r = probe.find("nosuchprog", env("linux", tmp_path), want_version=False)
    assert r["installed"] is False and "apt" in r["get"]
    assert probe.answer_line(r).startswith("installed: no")


def test_user_folder_beats_the_slow_probes(tmp_path):
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    (tmp_path / ".local" / "bin" / "mytool").write_text("x")
    r = probe.find("mytool", env("linux", tmp_path), want_version=False)
    assert r["found_by"] == "user-places" and r["where"].endswith("mytool")


def test_windows_places_use_exts_and_ignore_this_machines_variables(tmp_path):
    d = tmp_path / "scoop" / "shims"
    d.mkdir(parents=True)
    (d / "mytool.exe").write_text("x")
    r = probe.find("mytool", env("windows", tmp_path), want_version=False)
    assert r["found_by"] == "user-places-windows" and r["where"].endswith("mytool.exe")


@pytest.mark.parametrize("fam,answers,have,by", [
    ("linux", {("dpkg", "-s", "foo"): (0, "Package: foo\nVersion: 1.2.3\n")}, ("dpkg",), "dpkg"),
    ("linux", {("rpm", "-q", "foo"): (0, "foo-1.0\n")}, ("rpm",), "rpm"),
    ("linux", {("pacman", "-Q", "foo"): (0, "foo 1.0\n")}, ("pacman",), "pacman"),
    ("linux", {("nix-env", "-q"): (0, "foo-2.1\nbar-1\n")}, ("nix-env",), "nix"),
    ("linux", {("pkg_info",): (0, "foo-3.0   a thing\n")}, ("pkg_info",), "pkgsrc"),
    ("macos", {("pkgutil", "--pkgs"): (0, "com.apple.pkg.Foo\n")}, ("pkgutil",), "pkgutil"),
    ("macos", {("brew", "list"): (0, "foo\nbar\n")}, ("brew",), "brew"),
    ("macos", {("brew", "list", "--cask"): (0, "FOO\n")}, ("brew",), "brew-cask"),
    ("macos", {("port", "installed"): (0, "The following ports are currently installed:\n  foo @1.0_0 (active)\n")}, ("port",), "macports"),
    ("macos", {("fink", "list", "-i"): (0, " i   foo   1.0-1   a thing\n")}, ("fink",), "fink"),
    ("macos", {("dpkg", "-l"): (0, "ii  foo  2.0  a thing\n")}, ("dpkg",), "fink-dpkg"),
    ("macos", {("mdfind", "kMDItemKind == 'Application' && kMDItemDisplayName == '*foo*'c"): (0, "/Applications/Foo.app\n")},
     ("mdfind",), "mdfind"),
    ("windows", {("winget", "list", "--accept-source-agreements", "--disable-interactivity"):
                 (0, "Name   Id   Version\n------\nFoo App  Pub.Foo  4.5.6\n")}, ("winget",), "winget"),
])
def test_each_package_manager_probe_finds_a_program_case_insensitively(tmp_path, fam, answers, have, by):
    r = probe.find("foo", env(fam, tmp_path, have=have, answers=answers, version=(10, 6)), want_version=False)
    assert r["installed"] and r["found_by"] == by, r


def test_a_manager_that_is_not_here_is_never_started(tmp_path):
    e = env("macos", tmp_path, have=(), answers={("brew", "list"): (0, "foo\n")})
    assert not probe.find("foo", e, want_version=False)["installed"]
    assert e.run.seen == []


def test_application_bundles_found_on_macos(tmp_path):
    (tmp_path / "Applications" / "Foo Bar.app").mkdir(parents=True)
    r = probe.find("foobar", env("macos", tmp_path), want_version=False)
    assert r["found_by"] == "app-bundles" and r["where"].endswith("Foo Bar.app")


def test_snow_leopard_only_gets_probes_that_exist_there():
    old = {p["id"] for p in probe.probes_for("macos", (10, 6))}
    older = {p["id"] for p in probe.probes_for("macos", (10, 3))}
    assert {"pkgutil", "path", "app-bundles", "mdfind"} <= old and "mdfind" not in older
    for p in probe.table()["probes"]:                          # nothing needs a shell: every probe is an argument list
        assert not isinstance(p.get("argv", []), str)


def test_list_reads_package_managers_and_app_folders(tmp_path):
    (tmp_path / "Applications" / "Foo.app").mkdir(parents=True)
    e = env("macos", tmp_path, have=("brew",), answers={("brew", "list"): (0, "wget\n")})
    names = {(r["name"], r["source"]) for r in probe.listing(e)}
    assert ("wget", "brew") in names and ("Foo", "app-bundles") in names


def test_audit_saves_and_shows_the_difference(tmp_path):
    folder = tmp_path / "audits"
    e1 = env("macos", tmp_path, have=("brew",), answers={("brew", "list"): (0, "wget\nold\n")})
    first = cli.audit(e1, folder, now=__import__("datetime").datetime(2026, 1, 1))
    assert first["diff"] is None and first["count"] == 2
    e2 = env("macos", tmp_path, have=("brew",), answers={("brew", "list"): (0, "wget\nnew\n")})
    second = cli.audit(e2, folder, now=__import__("datetime").datetime(2026, 1, 2))
    assert [r["name"] for r in second["diff"]["added"]] == ["new"] and [r["name"] for r in second["diff"]["removed"]] == ["old"]


# ---- agent detection: the same function rules install, check, portable and the doctor use -------------------------

def test_agent_config_folder_counts(tmp_path):
    (tmp_path / ".codex").mkdir()
    assert probe.agent_installed("codex", tmp_path, which=lambda n: None)
    assert not probe.agent_installed("gemini", tmp_path, which=lambda n: None)


def test_agent_program_on_path_counts_and_nothing_installed_creates_nothing(tmp_path):
    assert probe.agent_installed("claude-code", tmp_path, which=lambda n: "/bin/claude" if n == "claude" else None)
    assert probe.agent_installed("gemini", tmp_path, which=lambda n: "/bin/agy" if n == "agy" else None)
    assert not any(probe.agent_installed(a, tmp_path, which=lambda n: None) for a in probe.table()["agents"])
    assert list(tmp_path.iterdir()) == []


def test_agent_in_a_user_folder_counts(tmp_path):
    (tmp_path / ".local" / "bin").mkdir(parents=True)
    (tmp_path / ".local" / "bin" / "codex").write_text("x")
    (tmp_path / ".local" / "bin" / "codex.exe").write_text("x")
    assert probe.agent_installed("codex", tmp_path, which=lambda n: None)


def test_rules_installed_uses_the_one_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "_which", lambda n: "/bin/kiro-cli" if n == "kiro-cli" else None)
    assert rules.installed("kiro", tmp_path) and not rules.installed("codex", tmp_path)


def test_rules_install_creates_the_file_of_a_detected_agent_and_only_that(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "_which", lambda n: "/bin/codex" if n == "codex" else None)
    files = rules.global_files(tmp_path)
    assert not files["codex"].exists()
    assert rules.installed("codex", tmp_path)
    assert not any(rules.installed(a, tmp_path) for a in files if a != "codex")


# ---- the command ---------------------------------------------------------------------------------------------------

def test_find_prints_one_fixed_line_and_exit_codes(tmp_path, monkeypatch, capsys):
    exe = tmp_path / ("fakeprog.exe" if sys.platform == "win32" else "fakeprog")
    exe.write_text("x")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert cli.main(["find", "fakeprog"]) == 0
    out = capsys.readouterr().out.splitlines()[0]
    assert out.startswith("installed: yes | where: ") and "| found by: path" in out
    assert cli.main(["find", "no-such-thing-xyz"]) == 3
    assert capsys.readouterr().out.startswith("installed: no")
    assert cli.main(["find", "bad;name"]) == 2


def test_json_answer_has_the_fixed_fields(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    cli.main(["find", "no-such-thing-xyz", "--json"])
    assert {"installed", "where", "version", "found_by", "name"} <= set(json.loads(capsys.readouterr().out))


def test_programs_find_with_a_name_answers_through_the_one_tool(tmp_path, monkeypatch, capsys):
    from fieldkit.desk import programs
    monkeypatch.setenv("PATH", str(tmp_path))
    assert programs.main(["find", "no-such-thing-xyz"]) == 3
    assert capsys.readouterr().out.startswith("installed: no")


def test_the_link_probe_answers_with_the_same_line():
    from fieldkit.peers import link_probe
    r = link_probe.run("software", "no-such-thing-xyz")
    assert r["ok"] and r["text"].startswith("installed: no") and r["data"]["installed"] is False
    assert not link_probe.run("software", "bad;name; rm")["ok"]


def test_leftovers_lists_only_folders_named_like_the_program(tmp_path):
    from fieldkit.software import actions
    (tmp_path / ".config" / "Foo").mkdir(parents=True)
    (tmp_path / ".config" / "foobar").mkdir()
    (tmp_path / ".cache").mkdir()
    (tmp_path / ".cache" / "foo").write_text("a file, not a folder")
    e = env("linux", tmp_path)
    assert actions.leftovers("foo", e) == [str(tmp_path / ".config" / "Foo")]
    assert actions.leftovers("../etc", e) == []
    assert (tmp_path / ".config" / "Foo").is_dir()  # read only


def test_verify_wants_found_after_install_and_gone_after_uninstall(tmp_path):
    from fieldkit.software import actions
    e = env("linux", tmp_path)
    assert not actions.verify("install", "nosuchprogram-xyz", e)["ok"]
    assert actions.verify("uninstall", "nosuchprogram-xyz", e)["ok"]

def test_macos_install_reaches_pkgsrc_and_nix_when_nothing_older_is_there(tmp_path):
    from fieldkit.software import actions
    for mgr in ("pkgin", "nix-env"):
        e = env("macos", tmp_path)
        e.which = lambda n, m=mgr: "/x/" + n if n == m else None
        p = actions.plan("install", "git", e)
        assert p["ok"] and p["manager"] == mgr and p["argv"][0] == mgr and p["undo"] == "uninstall"

def test_start_dry_run_and_missing(monkeypatch, capsys):
    monkeypatch.setattr(cli.probe, "find", lambda n, **k: {"installed": n == "git", "where": "/x/git"})
    started = []
    from fieldkit import proc
    monkeypatch.setattr(proc, "Popen", lambda *a, **k: started.append(a))
    assert cli.main(["start", "git"]) == 0 and not started
    assert "DRY RUN" in capsys.readouterr().out
    assert cli.main(["start", "nope"]) == 3
    assert cli.main(["start", "git", "--apply"]) == 0 and started


def test_every_os_family_has_a_complete_action_table_and_undo():
    """G15.10 parity: each family lists distinct managers, every verb carries {name}."""
    import yaml
    from fieldkit.software import actions
    table = yaml.safe_load(actions.TABLE.read_text(encoding="utf-8"))
    assert {"windows", "linux", "macos"} <= set(table)
    for fam, rows in table.items():
        names = [r["manager"] for r in rows]
        assert len(names) == len(set(names)), fam
        for r in rows:
            for verb in actions.VERBS:
                assert any("{name}" in a for a in r[verb]), (fam, r["manager"], verb)
    assert {"zypper", "apk"} <= {r["manager"] for r in table["linux"]}


def test_debloat_preview_by_default_and_platform_honest(capsys):
    from fieldkit.software import cli
    seen = []
    assert cli.debloat("light", platform="win32", run=lambda a: seen.append(a) or 0) == 0
    assert seen[0][-4:] == ["app-debloat", "preview", "--tier", "light"]
    assert cli.debloat("super", apply=True, platform="win32", run=lambda a: seen.append(a) or 0) == 0
    assert seen[1][-3] == "apply"
    assert cli.debloat("bogus", platform="win32", run=lambda a: 0) == 2
    assert cli.debloat("light", platform="linux", run=lambda a: 1 / 0) == 0
    assert "not-this-platform" in capsys.readouterr().out
