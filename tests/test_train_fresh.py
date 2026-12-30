"""G12.5: the train tests a lone PR again when main moved where it matters; a red main names one merge and is reverted."""
from fieldkit.method import batch, mainred


def test_main_unchanged_needs_no_second_run():
    assert batch.needs_fresh_run((0, [])) is False


def test_readme_and_docs_moves_need_a_second_run():          # the two 2026-12-21 reds: README / METHODS.md vs another file
    assert batch.needs_fresh_run((3, ["README.md"])) is True
    assert batch.needs_fresh_run((1, ["docs/METHODS.md"])) is True


def test_state_only_moves_do_not():
    assert batch.needs_fresh_run((5, ["state/x.json", "local/a"])) is False


def test_unreadable_compare_fails_closed():
    assert batch.needs_fresh_run(None) is True


def test_rules_always_behind_meet():
    assert batch.needs_fresh_run((0, []), {"fresh_rule": "always"}) is True
    assert batch.needs_fresh_run((2, ["state/x"]), {"fresh_rule": "behind"}) is True


def test_lone_pr_waits_for_company_then_goes(monkeypatch):
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): [])
    monkeypatch.setattr(batch, "journal", lambda *a, **k: None)
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000) == 10
    seen = [{"kind": "company-wait", "pr": 7, "seen": 1000}]
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): seen)
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000 + 300) == 5
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000 + 601) == 0


def test_company_wait_reads_back_what_the_real_journal_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    batch.journal(".", "company-wait", pr=7)                  # a row from before the repair: a date in words only
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000) == 10
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000 + 300) == 5
    assert batch.company_wait(".", 7, {"company_min": 10}, now=1000 + 601) == 0


def test_revert_target_one_code_merge_or_the_bisect_culprit():
    a = {"pr": 1, "sha": "a", "full": "A", "plan_only": False}
    b = {"pr": 2, "sha": "b", "full": "B", "plan_only": False}
    plan = {"pr": 3, "sha": "c", "full": "C", "plan_only": True}
    assert mainred.revert_target({"merges": [a, plan]}) == a
    assert mainred.revert_target({"merges": [a, b]}) is None
    assert mainred.revert_target({"merges": [a, b], "bisect": {"culprit": 2}}) == b


class _P:
    def __init__(self):
        self.calls = []

    def open_revert(self, sha, pr, line):
        self.calls.append((sha, pr))
        return True, "opened"


def test_revert_rule_once_per_streak():
    r = {"first_red": "abcdef123", "url": "u", "merges": [{"pr": 9, "sha": "s", "full": "S", "plan_only": False}]}
    p, seen = _P(), {}
    assert mainred.rule_main_revert(p, r, {"now": 1}, seen)
    assert not mainred.rule_main_revert(p, r, {"now": 2}, seen)
    assert p.calls == [("S", 9)]


def test_a_newer_red_takes_nothing_back_and_is_read_first():
    """2026-12-22: the first red of the streak was repaired; the newest one had another cause."""
    r = {"state": "red", "pending": False, "first_red": "a" * 40, "newest_red": "b" * 40, "last_green": "c" * 40,
         "url": "https://old", "newest_url": "https://new", "bisect": {"culprit": 9, "sha": "s" * 40},
         "merges": [{"pr": 9, "sha": "s", "full": "S", "plan_only": False}]}
    p = _P()
    assert mainred.rule_main_revert(p, r, {"now": 1}, {}) == [] and p.calls == []
    text = mainred.brief(r, "R7")
    assert "read this one FIRST" in text and "https://new" in text and "only this one goes back" not in text
    same = dict(r, newest_red="a" * 40)
    assert mainred.rule_main_revert(p, same, {"now": 1}, {}) and p.calls == [("S", 9)]
    assert "read this one FIRST" not in mainred.brief(same, "R7") and "only this one goes back" in mainred.brief(same, "R7")


def test_company_wait_first_sight_is_written_once_per_pull_request_whoever_asks(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    pol = {"company_min": 10}
    assert batch.company_wait(".", 7, pol, now=1000) == 10        # the train asks first
    assert batch.company_wait(".", 8, pol, now=1100) == 10        # another pull request has its own clock
    assert batch.company_wait(".", 7, pol, now=1000 + 300) == 5   # a later train run asks again: no new first sight
    assert batch.company_wait(".", 7, pol, now=1000 + 540) == 1
    rows = [x for x in batch.read_journal(".") if x.get("kind") == "company-wait"]
    assert sorted(x["pr"] for x in rows) == [7, 8], rows          # case is there: one row each, never a restart
