"""G19.504 step 2: the sitrep names the folder of the roadmap."""
from fieldkit.sitrep import gather


def test_roadmap_line_names_the_folder(tmp_path, monkeypatch):
    from fieldkit.roadmap import cli
    out = tmp_path / "Desk" / "ROADMAP.md"
    monkeypatch.setattr(cli, "load_jobs", lambda: {"fk": {"out": str(out)}})
    line = gather.roadmap_line()
    assert line is not None and str(out.parent) in line


def test_roadmap_line_none_without_jobs(monkeypatch):
    from fieldkit.roadmap import cli
    monkeypatch.setattr(cli, "load_jobs", lambda: {})
    assert gather.roadmap_line() is None
