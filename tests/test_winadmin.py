"""I-125: one Windows admin menu; the rows are data and every row names a real fieldkit command."""
from fieldkit.winadmin import cli


def test_menu_numbers_every_row_and_run_by_number_or_key():
    rows = cli.numbered()
    assert [n for n, _ in rows] == list(range(1, len(rows) + 1))
    assert cli.find("1")[1] is cli.find(rows[0][1]["key"])[1] or cli.find("1")[1]["key"] == rows[0][1]["key"]
    assert cli.find("nope") == (None, None)


def test_a_typed_number_runs_that_command_and_a_missing_value_is_asked():
    seen = []
    keys = iter(["2"])
    assert cli.main([], ask=lambda p: next(keys), run=lambda a: seen.append(a) or 0) == 0
    assert seen and seen[0] == cli.numbered()[1][1]["run"].split()
    seen.clear()
    answers = iter(["find", "start menu"])
    cli.main([], ask=lambda p: next(answers), run=lambda a: seen.append(a) or 0)
    assert seen == [["win-kb", "find", "start", "menu"]]


def test_enter_alone_leaves_and_a_row_without_its_value_refuses():
    seen = []
    assert cli.main([], ask=lambda p: "", run=lambda a: seen.append(a)) == 0 and not seen
    assert cli.main(["run", "find"], run=lambda a: seen.append(a)) == 2 and not seen


def test_every_row_runs_a_registered_fieldkit_command():
    import json
    from fieldkit import cli as top
    src = open(top.__file__, encoding="utf-8").read()
    for _, it in cli.numbered():
        assert f'"{it["run"].split()[0]}"' in src, it["key"]
    assert json  # the data file loads with the groups it names
    assert {i["group"] for _, i in cli.numbered()} <= set(cli.load()[0])
