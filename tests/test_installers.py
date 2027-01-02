"""The files a person opens with a double click (G17.116). GitHub installs them for real (.github/workflows/installers.yml);
here: the first start, a move to a newer version, a setup that fails, and that no release goes out without them."""
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="the launcher of the .deb and the Mac package is a POSIX script")
STUB = """#!/bin/sh
for last; do :; done
[ -f "$FIELDKIT_KIT/broken" ] && { mkdir -p "$last"; echo "no space left"; exit 3; }
mkdir -p "$last/fieldkit" "$last/local" "$last/.venv/bin" "$last/.venv/lib"
v=$(cat "$FIELDKIT_KIT/VERSION")
echo "__version__ = \\"$v\\"" > "$last/fieldkit/__init__.py"
ln -s "$(readlink -f "$(command -v python3)")" "$last/.venv/bin/python"
mkdir -p "$last/.venv/lib/$(basename "$(readlink -f "$last/.venv/bin/python")")"
printf '#!/bin/sh\\necho "fk %s $*"\\n' "$v" > "$last/.venv/bin/fk"; chmod 755 "$last/.venv/bin/fk"
echo "$* index=$PIP_NO_INDEX zip=$FIELDKIT_ZIP_URL" >> "$FIELDKIT_KIT/calls"
"""


def _kit(tmp_path, version="1.2.3"):
    kit = tmp_path / "a kit"
    kit.mkdir(exist_ok=True)
    (kit / "VERSION").write_text(version + "\n", encoding="utf-8")
    (kit / "install.sh").write_text(STUB, encoding="utf-8")
    word = kit / "fk"
    word.write_bytes((ROOT / "packaging" / "fk-launch.sh").read_bytes())
    word.chmod(word.stat().st_mode | stat.S_IXUSR)
    return kit


def _fk(tmp_path, *words, **more):
    env = {"HOME": str(tmp_path / "person"), "PATH": os.environ["PATH"], "FIELDKIT_KIT": str(tmp_path / "a kit"), **more}
    (tmp_path / "person").mkdir(exist_ok=True)
    return subprocess.run([str(tmp_path / "a kit" / "fk"), *words], env=env, capture_output=True, text=True, timeout=60)


@POSIX
def test_the_first_start_sets_up_once_without_a_download(tmp_path):
    kit = _kit(tmp_path)
    r = _fk(tmp_path, "what", "shrink a video")                # no keyboard: nobody is asked, only the menu
    assert (r.returncode, r.stdout) == (0, "fk 1.2.3 what shrink a video\n") and "No download" in r.stderr
    calls = (kit / "calls").read_text(encoding="utf-8")
    assert "--setup --no-rules" in calls and "index=1" in calls and "zip=file://" in calls and "a%20kit" in calls
    again = _fk(tmp_path)
    assert again.stderr == "" and (kit / "calls").read_text(encoding="utf-8") == calls


@POSIX
def test_a_yes_sets_up_everything_and_an_update_keeps_the_answer(tmp_path):
    """Owner, 2 January 2027: a new user gets every watcher, timer, menu and hook this computer has."""
    kit = _kit(tmp_path)
    _fk(tmp_path, FIELDKIT_EVERYTHING="1")
    assert "--setup --rules" in (kit / "calls").read_text(encoding="utf-8")
    mark = tmp_path / "person" / ".fieldkit" / "portable.json"
    for version, answered, want in (("1.3.0", True, "--rules"), ("1.4.0", False, "--no-rules")):
        mark.parent.mkdir(exist_ok=True)
        mark.write_text("{}", encoding="utf-8") if answered else mark.unlink()
        (kit / "calls").unlink()
        _kit(tmp_path, version)
        _fk(tmp_path, FIELDKIT_EVERYTHING="1")
        assert f"--setup {want} " in (kit / "calls").read_text(encoding="utf-8"), version


@POSIX
def test_a_newer_package_moves_the_copy_forward_and_keeps_the_persons_files(tmp_path):
    _kit(tmp_path)
    _fk(tmp_path)
    own = tmp_path / "person" / ".local" / "share" / "Fieldkit"
    (own / "local" / "mine.txt").write_text("mine", encoding="utf-8")
    _kit(tmp_path, "1.10.0")
    assert _fk(tmp_path).stdout.startswith("fk 1.10.0")
    assert (own / "local" / "mine.txt").read_text(encoding="utf-8") == "mine" and not own.with_name("Fieldkit.before").exists()
    _kit(tmp_path, "1.9.0")                                   # `fk update` was faster than the package: never back
    assert _fk(tmp_path).stdout.startswith("fk 1.10.0")


@POSIX
def test_a_setup_that_fails_puts_the_old_copy_back_and_says_where_to_look(tmp_path):
    kit = _kit(tmp_path)
    _fk(tmp_path)
    _kit(tmp_path, "2.0.0")
    (kit / "broken").write_text("", encoding="utf-8")
    r = _fk(tmp_path)
    assert r.returncode == 3 and "no space left" in r.stderr and "Fieldkit-setup.log" in r.stderr
    own = tmp_path / "person" / ".local" / "share" / "Fieldkit"
    assert "1.2.3" in (own / "fieldkit" / "__init__.py").read_text(encoding="utf-8")


@POSIX
def test_removing_keeps_only_the_persons_own_folders(tmp_path):
    _kit(tmp_path)
    _fk(tmp_path)
    own = tmp_path / "person" / ".local" / "share" / "Fieldkit"
    (own / "fieldkit" / "core").mkdir()
    (own / "fieldkit" / "core" / "doctor.py").write_text("", encoding="utf-8")
    (own / ".venv" / "bin" / "python").unlink()
    (own / "local" / "mine.txt").write_text("mine", encoding="utf-8")
    other = tmp_path / "not-fieldkit"
    other.mkdir()
    (other / "a.txt").write_text("a", encoding="utf-8")
    script = str(ROOT / "packaging" / "fk-remove.sh")
    env = {"HOME": str(tmp_path / "person"), "PATH": os.environ["PATH"]}
    r = subprocess.run(["sh", script, str(own)], env=env, capture_output=True, text=True, timeout=60)
    assert [p.name for p in own.iterdir()] == ["local"] and str(own) in r.stdout
    subprocess.run(["sh", script, str(other)], env=env, check=True, timeout=60)
    assert (other / "a.txt").is_file(), "a folder that is not Fieldkit is never touched"


def test_the_quiet_mode_never_says_yes_outside_the_folder():
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "if ($Setup) { Write-Host 'n (-Setup)'; return $false }" in ps
    assert '[ "$SETUP" = 1 ] && { echo "$1 no (--setup)"; return 1; }' in sh
    for step in ("voice\\hook.py", "github\\standing.py", "default_terminal.py"):      # these change things without a question
        line = next(x for x in ps.splitlines() if "Test-Path" in x and step in x)
        assert "-not $Setup" in line, step
    for step in ("voice/hook.py", "github/standing.py"):
        assert '[ "$SETUP" = 0 ]' in next(x for x in sh.splitlines() if x.startswith("if") and step in x), step


def test_no_release_goes_out_without_the_three_installers():
    flows = ROOT / ".github" / "workflows"
    jobs = yaml.safe_load((flows / "release.yml").read_text(encoding="utf-8"))["jobs"]
    assert jobs["installers"]["uses"] == "./.github/workflows/installers.yml"
    assert "installers" in jobs["candidate"]["needs"] and "needs.installers.result == 'success'" in jobs["candidate"]["if"]
    own = yaml.safe_load((flows / "installers.yml").read_text(encoding="utf-8"))
    assert "workflow_call" in (own.get("on") or own[True]) and own["jobs"]["install"]["needs"] == "build"
    named = yaml.safe_load((ROOT / ".github" / "fieldkit-release.yaml").read_text(encoding="utf-8"))["installers"]
    made = [re.sub(r"\$\{?version\}?|\{#AppVersion\}", "{version}", (ROOT / p).read_text(encoding="utf-8")) for p in
            ("packaging/windows/fieldkit.iss", "packaging/linux/build-deb.sh", "packaging/macos/build-pkg.sh")]
    for name, text in zip(named, made):
        assert name.removesuffix(".exe") in text, name


def test_every_installer_is_used_by_a_new_user_who_says_yes_to_everything():
    """The check of everything runs on Windows, Linux and the Mac, with a whole package in a pull request too."""
    jobs = yaml.safe_load((ROOT / ".github/workflows/installers.yml").read_text(encoding="utf-8"))["jobs"]
    checks = {m["name"]: m["check"].split()[-1] for m in jobs["install"]["strategy"]["matrix"]["include"]}
    for name in ("windows", "linux-everything", "macos"):
        text = (ROOT / checks[name]).read_text(encoding="utf-8")
        assert "portable check --machine" in text, name
        assert "a new user does not get everything" in text and "my-own-hook" in text, name
    assert "readybin pack" in str(jobs["whole"]["steps"]) and jobs["build"]["needs"] == "whole"


def test_an_update_on_windows_ends_the_watchers_before_it_copies_a_file():
    """The third install of a new computer ended with 5: a watcher still used the Python that was replaced."""
    setup = (ROOT / "packaging/windows/fieldkit.iss").read_text(encoding="utf-8")
    before = setup.split("function PrepareToInstall", 1)[1].split("\nend;", 1)[0]
    assert "'-Rest') = 0" in before and "Nothing was changed" in before
    assert setup.count('Name: "{app}\\python.old*"') == 2, 'the old Python is taken out later'
    assert setup.split("[Files]\n", 1)[1].split("Source: ", 2)[1].startswith('"run-setup.ps1"')
    used = (ROOT / ".github/installers/verify-windows.ps1").read_text(encoding="utf-8")
    assert "an update ran over an open program" in used and "no watcher ran: this update proves nothing" in used


def test_each_installer_check_proves_every_item_of_the_checklist():
    kinds = yaml.safe_load((ROOT / "fieldkit/method/installer_checklist.yaml").read_text(encoding="utf-8"))["kinds"]
    for kind, script in (("windows", "verify-windows.ps1"), ("deb", "verify-debian.sh"), ("macos", "verify-macos.sh")):
        text = (ROOT / ".github" / "installers" / script).read_text(encoding="utf-8")
        for item in kinds[kind]:
            assert re.search(rf"(check|Mark '){'' if kind == 'windows' else ' '}{item['id']}\b", text), (script, item["id"])


def test_a_source_release_may_carry_exactly_the_installers_it_names(tmp_path):
    from fieldkit.method import releasecandidate as rc
    files = ["fieldkit-v1.2.3.zip", "fieldkit_1.2.3_amd64.deb"]
    for n in files:
        (tmp_path / n).write_bytes(n.encode())
    sums = tmp_path / "SHA256SUMS-v1.2.3.txt"
    digest = {n: rc.file_digest(tmp_path / n) for n in files}
    sums.write_text("".join(f"{digest[n]}  {n}\n" for n in reversed(files)), encoding="utf-8")
    assets = {**digest, sums.name: rc.file_digest(sums)}
    named = {"installers": ["fieldkit_{version}_amd64.deb"]}
    assert rc.source_archive_assets(assets, tmp_path, "1.2.3", named) == assets
    with pytest.raises(rc.Refused, match="exactly"):
        rc.source_archive_assets(assets, tmp_path, "1.2.3")
    with pytest.raises(rc.Refused, match="exactly"):
        rc.source_archive_assets({k: v for k, v in assets.items() if not k.endswith(".deb")}, tmp_path, "1.2.3", named)
