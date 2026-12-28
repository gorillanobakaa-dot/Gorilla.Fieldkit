"""G19.318: five places that passed an error over now leave one line; each fallback stays."""
import json

from fieldkit import proc as fkproc
from fieldkit.analytics import ghclient
from fieldkit.build import isolation
from fieldkit.buildh import herald
from fieldkit.cookbook import cli, pending
from fieldkit.lifecycle import slotfill


def test_g19_318_each_passed_over_error_leaves_one_line(monkeypatch, capsys):
    # W158: the spoken notice fails -> the line is printed, the notice text still came out first
    def boom(*a, **k):
        raise RuntimeError("no voice")
    monkeypatch.setattr(herald, "say", boom)
    lines = []
    isolation.finished("x", out=lines.append)
    assert lines[0].startswith("TEST FINISHED") and "RuntimeError: no voice" in lines[1]

    # W168: no token -> anonymous fallback ("" returned) and one line naming the fix
    for n in ("GH_ANALYTICS_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(n, raising=False)

    class Failed:
        returncode, stdout = 1, ""
    monkeypatch.setattr(fkproc, "run", lambda *a, **k: Failed())
    slotfill.round_begin()
    try:
        assert ghclient._token() == ""
    finally:
        slotfill.round_end()
    assert "GH_TOKEN" in capsys.readouterr().err

    # W169: a probe that raises is "not answering" and the item carries the error text
    item = {"probe": "x", "device": "d"}

    def raising(c):
        raise OSError("no shell")
    assert pending.probe(item, runner=raising) is False
    assert item["probe_error"] == "OSError: no shell"
    assert pending.probe(item, runner=lambda c: 0) is True and "probe_error" not in item

    # W173: a failed vision line is said on stderr and the hook still ends well
    from fieldkit.project import starter

    def bad(cwd):
        raise ValueError("bad vision")
    monkeypatch.setattr(starter, "hook_line", bad)
    cli.hook(json.dumps({"cwd": "/nowhere"}))
    assert "ValueError: bad vision" in capsys.readouterr().err


def test_g19_318_no_install_keeps_its_cause(monkeypatch):
    from fieldkit.briefs import producers
    from fieldkit.buildh import install

    def boom():
        raise OSError("disk gone")
    monkeypatch.setattr(install, "find_install", boom)
    c = producers.Context("T-none", owner="", workdir="", steps=[])   # no task file on disk: nothing else is read
    assert c.install is None and c.install_error == "OSError: disk gone"
