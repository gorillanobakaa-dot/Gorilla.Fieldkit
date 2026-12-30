"""The kept copy of a repository's pull requests: one question per round for what changed (lifecycle/prmirror.py)."""
import pytest

from fieldkit.lifecycle import jobtruth, prmirror


def _row(n, state="OPEN", at="2026-12-28T10:00:00Z", branch=None, base="main", fork=False):
    return {"url": f"https://github.com/o/r/pull/{n}", "state": state, "number": n, "headRefOid": f"h{n}",
            "headRefName": branch or f"b{n}", "updatedAt": at, "baseRefName": base, "isCrossRepository": fork}


class Gh:
    def __init__(self, whole, changed=()):
        self.whole, self.changed, self.asked = list(whole), list(changed), []

    def __call__(self, *words):
        self.asked.append(words)
        return self.changed if "--search" in words else self.whole


def test_the_first_look_reads_the_whole_list_and_the_next_asks_only_what_changed(tmp_path):
    # 2026-12-28: 37 questions a round (19 pr view, 18 pr list --head) for what one question of 0.7 s answers
    p = tmp_path / "m.json"
    gh = Gh([_row(1), _row(2, "CLOSED")])
    copy = prmirror.refresh(gh, "o/r", p)
    assert copy.whole and len(copy) == 2 and "--search" not in gh.asked[0]
    gh.changed = [_row(3, at="2026-12-28T11:30:00Z"), _row(2, "MERGED", "2026-12-28T11:00:00Z")]
    copy = prmirror.refresh(gh, "o/r", p)
    assert len(gh.asked) == 2 and "updated:>=2026-12-28T10:00:00Z sort:updated-desc" in gh.asked[1]
    assert copy.whole and copy.states() == {1: "OPEN", 2: "MERGED", 3: "OPEN"} and len(copy) == 3
    prmirror.refresh(gh, "o/r", p)
    assert "updated:>=2026-12-28T11:30:00Z sort:updated-desc" in gh.asked[2]      # from the newest change seen


def test_a_row_comes_back_from_its_line_as_github_gave_it(tmp_path):
    rows = [_row(1), _row(11, "MERGED", branch="feat/ü", base="b1"), _row(12, "CLOSED", branch="b1", fork=True)]
    prmirror.refresh(Gh(rows), "o/r", tmp_path / "m.json")
    copy = prmirror.kept("o/r", tmp_path / "m.json")
    assert copy.rows() == rows and [copy.get(r["url"]) for r in rows] == rows
    assert copy.get("https://github.com/o/r/pull/2") is None and copy.get("https://github.com/o/other/pull/1") is None
    assert copy.of_branch("o/r", "b1") == [rows[0], rows[2]], "the base of request 11 has the same name and is no head"
    assert copy.of_branch("o/other", "b1") == []


def test_a_round_that_brought_nothing_new_writes_nothing(tmp_path, monkeypatch):
    # 2026-12-30: 1.4 MB were written again in each round; the newest change is in every answer
    p = tmp_path / "m.json"
    gh = Gh([_row(1), _row(2, at="2026-12-28T11:00:00Z")])
    prmirror.refresh(gh, "o/r", p)
    wrote, real = [], prmirror._save
    monkeypatch.setattr(prmirror, "_save", lambda *a: wrote.append(1) or real(*a))
    gh.changed = [_row(2, at="2026-12-28T11:00:00Z")]
    prmirror.refresh(gh, "o/r", p)
    assert not wrote
    gh.changed = [_row(2, "MERGED", "2026-12-28T12:00:00Z")]
    prmirror.refresh(gh, "o/r", p)
    assert wrote and prmirror.kept("o/r", p).states()[2] == "MERGED"


def test_five_thousand_requests_are_one_text_and_not_five_thousand_tables(tmp_path):
    import tracemalloc
    p = tmp_path / "m.json"
    prmirror.refresh(Gh([_row(n, "MERGED", branch=f"fix/a-long-branch-name-{n}") for n in range(5000)]), "o/r", p)
    tracemalloc.start()
    try:
        copy = prmirror.kept("o/r", p)
        assert copy.get("https://github.com/o/r/pull/4999")["number"] == 4999
        held = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    assert held < 2 * len(copy.text), "the copy costs its text and little more (as tables: about ten times that)"


def test_a_full_page_of_changes_may_be_cut_so_the_whole_list_is_read(tmp_path, monkeypatch):
    p = tmp_path / "m.json"
    gh = Gh([_row(1)])
    prmirror.refresh(gh, "o/r", p)
    monkeypatch.setattr(prmirror, "PAGE", 2)
    gh.changed, gh.whole = [_row(2), _row(3)], [_row(1), _row(2), _row(3), _row(4)]
    copy = prmirror.refresh(gh, "o/r", p)
    assert copy.whole and len(copy) == 4 and "--search" not in gh.asked[-1]


def test_a_copy_that_dropped_its_oldest_rows_is_not_whole_and_reads_the_list_again(tmp_path, monkeypatch):
    p = tmp_path / "m.json"
    monkeypatch.setattr(prmirror, "KEEP", 2)
    gh = Gh([_row(2), _row(3), _row(1, at="2026-12-01T00:00:00Z")])
    copy = prmirror.refresh(gh, "o/r", p)
    assert not copy.whole and sorted(copy.states()) == [2, 3]
    assert copy.get(prmirror.WHOLE) is None and prmirror.stored_index("o/r", p) is None
    prmirror.refresh(gh, "o/r", p)
    assert "--search" not in gh.asked[-1]                  # not whole: nothing is taken for granted


def test_github_not_answering_or_a_row_without_a_field_leaves_the_copy_as_it_was(tmp_path):
    p = tmp_path / "m.json"
    prmirror.refresh(Gh([_row(1)]), "o/r", p)
    before = p.read_text(encoding="utf-8")

    def down(*words):
        raise OSError("gh is down")
    with pytest.raises(OSError):
        prmirror.refresh(down, "o/r", p)
    short = {k: v for k, v in _row(2).items() if k != "baseRefName"}
    with pytest.raises(KeyError):
        prmirror.refresh(Gh([], [short]), "o/r", p)
    assert p.read_text(encoding="utf-8") == before


def test_a_whole_copy_answers_none_for_a_branch_and_another_repository_is_still_asked(monkeypatch):
    alone = []
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: alone.append(argv) or [])
    copy = prmirror.Copy("o/r").joined([_row(1)], True)
    assert jobtruth._of_branch(copy, "o/r", "b1")[0]["number"] == 1 and alone == []
    assert jobtruth._of_branch(copy, "o/r", "gone") == [] and alone == []
    assert jobtruth._of_branch(copy, "o/other", "b1") == [] and len(alone) == 1
    copy.whole = False
    assert jobtruth._of_branch(copy, "o/r", "gone") == [] and len(alone) == 2


def test_ship_status_reads_the_whole_kept_copy_and_asks_github_nothing(tmp_path):
    # G19.511 step 5: shiprefs.pr_index (18 s on 4,000 PRs) answers from the keeper's copy
    row = _row(1, "MERGED", branch="x")
    prmirror.refresh(Gh([row]), "o/r", tmp_path / "m.json")
    assert prmirror.stored_index("o/r", tmp_path / "m.json") == {"x": [row]}
    assert prmirror.stored_index("other/r", tmp_path / "m.json") is None


def test_pr_index_prefers_the_kept_copy(monkeypatch):
    from fieldkit.method import shiprefs
    monkeypatch.setattr(prmirror, "stored_index", lambda slug, p=None: {"b": [{"number": 1}]})
    assert shiprefs.pr_index(lambda a: pytest.fail("asked GitHub"), "o/r") == {"b": [{"number": 1}]}
