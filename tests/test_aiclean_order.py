"""G19.199: a clean start runs in the order map, harvest, clean, record; each later step refuses out of order."""
import pytest

from fieldkit.aiclean import cli, order


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.mapper.out_root", lambda: str(tmp_path))
    return str(tmp_path)


def test_the_order_is_data():
    assert [r["id"] for r in order.steps()] == ["map", "harvest", "clean", "record"]


def test_each_step_refuses_while_an_earlier_one_is_open(root, capsys):
    for step, first in (("harvest", "map"), ("clean", "map"), ("record", "map")):
        assert order.check(step, root) == 3
        assert "NEXT: " + order.steps()[0]["command"] in capsys.readouterr().err
    order.mark("map", root)
    assert order.check("clean", root) == 3
    assert "NEXT: fieldkit aiclean order done harvest" in capsys.readouterr().err
    order.mark("harvest", root)
    assert order.check("clean", root) == 0
    assert order.check("record", root) == 3
    assert "fieldkit aiclean slate" in capsys.readouterr().err


def test_slate_out_of_order_changes_nothing(root, capsys, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: pytest.fail("cleaner ran"))
    assert cli.main(["slate"]) == 3
    assert "NEXT:" in capsys.readouterr().err


def test_slate_in_order_marks_clean_and_record_opens(root, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: 0)
    order.mark("map", root)
    order.mark("harvest", root)
    assert cli.main(["slate"]) == 0
    assert order.check("record", root) == 0


def test_preview_needs_no_order(root, monkeypatch):
    monkeypatch.setattr("fieldkit.aiclean.cleaner.main", lambda a: 0)
    assert cli.main(["slate", "--preview"]) == 0
    assert order.done(root) == set()
