# Version: 1.0.0 · updated 26-10-23-02-23
"""fk: short plain-English names for long commands, always showing the full command (owner, 2026-10-23)."""
import json
import subprocess
import sys

import pytest

from fieldkit import aliases as A


def test_every_public_short_name_runs_a_real_command():
    """A renamed command must break here, not silently in a person's hands."""
    names, _ = A.load(local="/nonexistent")
    assert names, "no aliases"
    for name, entry in names.items():
        assert entry.get("does"), f"{name}: says nothing about what it does"
        words, missing = A.expand(entry, [], {slot: "x" for slot, _ in A.SLOT.findall(entry["run"])})
        assert not missing, name
        r = subprocess.run([sys.executable, "-m", "fieldkit", *words, "--help"], capture_output=True, text=True,
                           timeout=120, cwd=A.ROOT)
        assert r.returncode == 0, f"{name}: fieldkit {' '.join(words)} --help -> {r.returncode}: {r.stderr[-300:]}"


def test_no_private_value_in_the_public_file():
    text = A.PUBLIC.read_text(encoding="utf-8")
    assert "macair" not in text and "/home/" not in text and "/Users/" not in text


def test_values_fill_slots_in_order_then_defaults_then_the_rest_is_appended():
    e = {"run": "mac screen-text {mac} --tty {tty}"}
    assert A.expand(e, ["air", "/dev/ttys001", "--lines", "5"], {}) == \
        (["mac", "screen-text", "air", "--tty", "/dev/ttys001", "--lines", "5"], [])
    assert A.expand(e, ["/dev/ttys001"], {"mac": "air"})[0][:3] == ["mac", "screen-text", "/dev/ttys001"]   # in order
    assert A.expand({"run": "privacy scan {path=.} --git"}, [], {})[0] == ["privacy", "scan", ".", "--git"]
    assert A.expand({"run": "mac doctor {mac}"}, [], {}) == (["mac", "doctor", "{mac}"], ["mac"])
    assert A.expand({"run": "mac doctor {mac}"}, [], {"mac": "air"})[0] == ["mac", "doctor", "air"]


def test_a_local_name_wins_and_brings_defaults(tmp_path):
    pub, loc = tmp_path / "p.yaml", tmp_path / "l.yaml"
    pub.write_text("aliases:\n  ready: {run: 'doctor --lean', does: 'd'}\n")
    loc.write_text("defaults:\n  mac: air\naliases:\n  ready: {run: 'doctor', does: 'mine'}\n  mine: {run: 'next', does: 'm'}\n")
    names, defaults = A.load(pub, loc)
    assert names["ready"]["does"] == "mine" and "mine" in names and defaults == {"mac": "air"}


def test_the_names_are_parsed_once_while_the_files_are_the_same(tmp_path, monkeypatch):
    """Every command parsed 159 KB of names; one build of the command tree parsed them 85 times (2026-12-23)."""
    import yaml
    pub, gen = tmp_path / "a.yaml", tmp_path / "g.yaml"
    pub.write_text("aliases:\n  one: {run: 'size find', does: 'x'}\n", encoding="utf-8")
    gen.write_text("aliases:\n  two: {run: 'size hash', does: 'y'}\n", encoding="utf-8")
    real, parsed = yaml.load, []

    def counted(stream, Loader):
        parsed.append(1)
        return real(stream, Loader=Loader)

    monkeypatch.setattr(yaml, "load", counted)
    first = A.load_all(pub, tmp_path / "none.yaml", gen)[0]
    first["one"]["run"] = "changed by a caller"
    again = A.load_all(pub, tmp_path / "none.yaml", gen)[0]
    assert sorted(again) == ["one", "two"] and again["one"]["run"] == "size find" and len(parsed) == 2
    # the same length, written at once: the content decides, not the clock
    pub.write_text("aliases:\n  six: {run: 'size find', does: 'x'}\n", encoding="utf-8")
    assert sorted(A.load_all(pub, tmp_path / "none.yaml", gen)[0]) == ["six", "two"] and len(parsed) == 3


def test_fk_prints_the_full_command_before_running_it(monkeypatch, capsys, env_restored):
    env_restored("FIELDKIT_PLAIN_USAGE")                 # A.main sets it for the command it runs
    monkeypatch.setattr(A, "load", lambda *a: ({"ready": {"run": "doctor --lean", "does": "d"}}, {}))
    seen = []
    rc = A.main(["ready"], run=lambda argv: seen.append(argv) or type("R", (), {"returncode": 0})())
    assert rc == 0 and capsys.readouterr().out.startswith("ready = d; doing it now (full command: fieldkit doctor --lean)")
    assert seen[0][1:] == ["-m", "fieldkit", "doctor", "--lean"]
    assert A.main(["ready", "--show"], run=lambda argv: 1 / 0) == 0          # --show never runs


def test_unknown_names_and_missing_values_are_said_in_words(monkeypatch, capsys):
    monkeypatch.setattr(A, "load", lambda *a: ({"ready": {"run": "doctor --lean", "does": "d"},
                                              "mac": {"run": "mac doctor {mac}", "does": "m"}}, {}))
    assert A.main(["redy"]) == 2 and "Did you mean: ready" in capsys.readouterr().out
    assert A.main(["mac"]) == 2 and "needs: mac" in capsys.readouterr().out


def test_the_list_and_json_show_every_full_command(monkeypatch, capsys):
    monkeypatch.setattr(A, "load_all", lambda *a: ({"ready": {"run": "doctor --lean", "does": "complete?"}}, {}))
    assert A.main(["--all"]) == 0 and "fk ready" in capsys.readouterr().out
    assert A.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ready": {"run": "fieldkit doctor --lean", "does": "complete?"}}


@pytest.mark.parametrize("flag", ["--version", "-version", "-V", "-v", "version", "-release", "--release"])
def test_fk_and_fieldkit_version_flags(flag, capsys):
    from fieldkit import __version__, cli

    assert A.main([flag]) == 0
    assert capsys.readouterr().out.strip() == f"fieldkit {__version__}"
    assert A.main([flag, "--json"]) == 0
    fk_data = json.loads(capsys.readouterr().out)
    assert fk_data["program"] == "fieldkit" and fk_data["version"] == __version__ and fk_data["root"]

    assert cli.main([flag]) == 0
    assert capsys.readouterr().out.strip() == f"fieldkit {__version__}"
    assert cli.main([flag, "--json"]) == 0
    cli_data = json.loads(capsys.readouterr().out)
    assert cli_data["program"] == "fieldkit" and cli_data["version"] == __version__ and cli_data["root"]


def test_build_and_ff_are_the_front_doors_of_the_build_family():
    """P79.7: fk build and fk ff exist and run emerge."""
    names, _ = A.load(local="/nonexistent")
    assert A.expand(names["build"], [], {})[0] == ["emerge", "list"]
    assert A.expand(names["ff"], [], {})[0][:2] == ["emerge", "plan"]
    assert A.expand(names["ff"], ["status", "firefox-debian"], {})[0] == ["emerge", "status", "firefox-debian"]
