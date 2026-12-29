from fieldkit.method import notice


def test_a_planted_disagreement_is_found():
    rows = {"X.1": "OWNER: waits for the yes (inbox 5, inbox 6)", "X.2": "OWNER: (inbox 7)", "X.3": "OPEN", "X.4": "PARKED (inbox 5)"}
    found = notice.pairs(rows, approved=lambda n: n in (5, 6))
    assert [f["row"] for f in found] == ["X.1"]            # X.2 has an unapproved item, X.3 is not waiting, X.4 is parked
    assert found[0]["items"] == [5, 6] and found[0]["id"] == notice.ID


def test_rows_are_read_from_row_files(tmp_path):
    d = tmp_path / "docs" / "plan" / "rows"
    d.mkdir(parents=True)
    (d / "A.1.md").write_text("---\nstate: OWNER (inbox 3)\n---\n# A.1\n", encoding="utf-8")
    assert notice.rows_of(tmp_path) == {"A.1": "OWNER (inbox 3)"}
