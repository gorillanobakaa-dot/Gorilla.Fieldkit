"""G19.203: the two-track documentation is a named step of every project, at the start and in the brief."""
import json
from pathlib import Path

import yaml

from fieldkit.cookbook import cli
from fieldkit.project import starter

ROOT = Path(__file__).resolve().parent.parent


def test_every_project_cookbook_has_the_procedure_with_its_four_steps():
    books = sorted((ROOT / "projects").glob("*/cookbook.yaml"))
    assert len(books) >= 6
    for b in books:
        procs = {p["id"]: p for p in yaml.safe_load(b.read_text(encoding="utf-8"))["procedures"]}
        assert "document-two-tracks" in procs, b.parent.name
        assert [s["id"] for s in procs["document-two-tracks"]["steps"]] == ["D1", "D2", "D3", "D4"], b.parent.name


def test_a_new_project_gets_both_starting_documents(tmp_path):
    r = starter.new("demo", tmp_path, goal="Sort photos by date")
    assert {"docs/FOR-EVERYONE.md", "docs/FOR-DEVELOPERS.md"} <= set(r["wrote"])
    for name in ("FOR-EVERYONE.md", "FOR-DEVELOPERS.md"):
        text = (tmp_path / "demo" / "docs" / name).read_text(encoding="utf-8")
        assert "Sort photos by date" in text and "document-two-tracks" in text


def test_the_session_brief_names_the_procedure(capsys, monkeypatch):
    monkeypatch.setattr(cli.registry, "by_cwd", lambda cwd: {"id": "gorilla-web"})
    monkeypatch.setattr(cli, "build", lambda proj: {})
    monkeypatch.setattr(cli, "render", lambda p, n: "BRIEF")
    cli.hook(json.dumps({"cwd": "x"}))
    assert "fieldkit cookbook next gorilla-web document-two-tracks" in capsys.readouterr().out


def _steps():
    from fieldkit.cookbook import twotracks
    return twotracks.procedure()["steps"]


def test_no_step_reads_fieldkits_own_groups():
    for s in _steps():
        for cmd in (s["run"], s["check"]):
            assert not cmd.startswith(("fieldkit docs plan", "fieldkit docs render", "fieldkit docs check")), cmd
    for b in (ROOT / "projects").glob("*/cookbook.yaml"):
        procs = {p["id"]: p for p in yaml.safe_load(b.read_text(encoding="utf-8"))["procedures"]}
        assert procs["document-two-tracks"]["steps"] == _steps() or procs["document-two-tracks"]["steps"][0]["systems"] == ["linux"], b


def test_the_write_check_fails_on_starting_text_and_passes_when_filled(tmp_path):
    starter.new("demo", tmp_path, goal="Sort photos by date")
    d = tmp_path / "demo"
    assert not [f for f in starter.check(d)["findings"] if "not written" in f]   # plain check: starting text is allowed
    assert len([f for f in starter.check(d, written=True)["findings"] if "not written" in f]) == 2
    for n in ("FOR-EVERYONE.md", "FOR-DEVELOPERS.md"):
        p = d / "docs" / n
        p.write_text(p.read_text(encoding="utf-8").replace(starter.STARTING, ""), encoding="utf-8")
    assert not [f for f in starter.check(d, written=True)["findings"] if "not written" in f]


def test_the_command_printed_in_a_new_project_runs(tmp_path):
    starter.new("demo", tmp_path, goal="g")
    text = (tmp_path / "demo" / "docs" / "FOR-EVERYONE.md").read_text(encoding="utf-8")
    assert "fieldkit cookbook next fieldkit document-two-tracks" in text
    book = yaml.safe_load((ROOT / "projects/fieldkit/cookbook.yaml").read_text(encoding="utf-8"))
    assert "document-two-tracks" in [p["id"] for p in book["procedures"]]   # the project the line names has the procedure


def test_the_skeleton_for_a_new_cookbook_has_the_procedure():
    from fieldkit.cookbook import skeleton
    book = yaml.safe_load(skeleton.files("zed", "Zed", "p", "o/zed", "zed")["cookbook.yaml"])
    assert "document-two-tracks" in [p["id"] for p in book["procedures"]]


def _all_steps(project, proc):
    d = yaml.safe_load((ROOT / "projects" / project / "cookbook.yaml").read_text(encoding="utf-8"))
    return {s["id"]: s for p in d["procedures"] if p["id"] == proc for s in p["steps"]}


def test_opencode_release_composes_before_the_helpers_table():
    """2026-12-27: composing after R2 wrote over the page and lost the built-in table (0 helper blocks left; the other
    order was run on the 0.1.194 files: helpers --check 0, release-page check OK). The three inputs are files the
    Gorilla OpenCode repository has, one set per version."""
    s = _all_steps("gorilla-opencode", "release")
    assert s["R1"]["next"] == "R1C" and s["R1C"]["next"] == "R2" and s["R2"]["next"] == "R3"
    run = s["R1C"]["run"]
    assert "fieldkit release-page compose" in run and "helpers --write" in s["R2"]["run"]
    for name in ("ReleaseNotes/openings/v{v}.md", "Changelogs/v{v}-release-notes.layman.md",
                 "Changelogs/v{v}-release-notes.developer.md", "--out ReleaseNotes/GITHUB-RELEASE-NOTES-v{v}.md"):
        assert name in run, name


def test_debian_kernel_install_ends_when_the_kernel_runs_and_the_page_has_its_own_procedure():
    install = _all_steps("debian-kernel", "install")
    assert install["I2"]["next"] is None and "I3" not in install
    s = _all_steps("debian-kernel", "release-page")
    assert s["K1"]["next"] == "K2" and "opening.md" in s["K1"]["does"]
    run = s["K2"]["run"]
    for name in ("--opening releases/notes/v{v}/opening.md", "--layman releases/notes/v{v}/layman.md",
                 "--developer releases/notes/v{v}/developer.md"):
        assert name in run, name
    assert "release-page check" in s["K2"]["check"] and "docs/FOR-" not in run


def test_step_d3_never_composes_a_page_from_the_two_documents():
    """The page check refuses docs/FOR-*.md (no markers, no How to install): D3 must not compose from them."""
    from fieldkit.cookbook.twotracks import procedure
    d3 = [s for s in procedure()["steps"] if s["id"] == "D3"][0]
    assert "release-page compose" not in d3["run"] and "page.md" not in d3["run"] + d3["check"]
    for name in ("debian-kernel", "fieldkit", "firefox", "gorilla-opencode", "gorilla-tpfancontrol", "gorilla-web"):
        s = _all_steps(name, "document-two-tracks")
        assert s["D3"]["run"] == d3["run"], name
