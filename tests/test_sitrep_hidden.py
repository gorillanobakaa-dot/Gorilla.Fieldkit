"""G15.47 (owner order 2026-12-16 04:50): hidden sessions listed, owner asks listed one by one. Each FAIL has a test that
proves it can fail."""
import pytest

from fieldkit import reports, sitrep
from fieldkit.reports import fill
from fieldkit.sitrep import gather, hidden

JOB = {"id": "T-20261216-045300-0b442c", "rows": "finish the two red pull requests", "state": "started", "pr": "none"}
LANGS = ("en", "de", "ro", "es", "it", "pt", "fr")
FACTS = {"hours": 24, "tasks": {"done": [], "running": [{"id": JOB["id"], "title": "T", "status": "started",
                                                         "board": ["| G15.47 | prefilled reports | IN PROGRESS |"]}],
                                  "blocked": [], "died": [], "failed": [], "not-started": []},
         "prs": [], "merged": [], "inbox": [{"n": 4, "title": "Decide: ship the release?", "why": "the 24 h window is over. Nothing blocks it.",
                                              "do": False}],
         "sessions": [], "defects": {"open": 0}, "builds": [], "ideas": [], "progress": {}, "watchers": [], "net": {}, "tidy": {}}


@pytest.fixture(autouse=True)
def _offline(monkeypatch, tmp_path):
    monkeypatch.setattr(fill, "merges", lambda hours, cwd=None: [])
    monkeypatch.setattr(fill, "_stamp", lambda t: tmp_path / f"last-{t}.txt")
    from fieldkit.github import kpi
    monkeypatch.setattr(kpi, "saved_line", lambda: "")


def _example_with(section):
    return sitrep.example().rstrip() + "\n\n# Hidden sessions\n\n" + section + "\n"


def test_a_running_job_left_out_fails_and_a_listed_one_passes():
    base = sitrep.example()
    assert sitrep.check(base)["ok"]                                   # no jobs asked: nothing changes
    bad = sitrep.check(base, jobs=[JOB])
    assert not bad["ok"] and any("Hidden sessions" in p for p in bad["problems"])
    wrong = sitrep.check(_example_with("- Job 111111: other rows, started, PR none."), jobs=[JOB])
    assert any("0b442c" in p for p in wrong["problems"])
    good = sitrep.check(_example_with("- Job 0b442c: two red pull requests, started, PR none."), jobs=[JOB])
    assert good["ok"], good["problems"]


def test_an_ask_that_only_counts_fails_in_every_language():
    for lang in LANGS:
        n = fill.phrases("aar", lang)["n_inbox"].format(n=9)
        text = sitrep.example().replace("1. Say yes or no to moving the 23 tools into the harness one at a time.\n2. Choose: keep the old folder name as a link, or retire it.", f"1. {n}")
        assert not sitrep.check(text)["ok"] and any("only counts" in p for p in sitrep.check(text)["problems"]), lang
    assert sitrep.check(sitrep.example())["ok"]


def test_gathered_report_lists_the_job_and_each_ask_by_itself_in_every_language():
    for lang in LANGS:
        text, chk = gather.render(FACTS, lang)
        assert "0b442c" in text, lang
        assert chk["ok"], (lang, chk["problems"])
        ask = [l for l in text.splitlines() if "[4]" in l][0]
        assert ask.count("{") == 0 and "24 h" in ask, (lang, ask)


def test_aar_draft_has_the_section_in_every_language_and_the_check_fails_without_it():
    for lang in LANGS:
        text = fill.draft("aar", lang, 24, FACTS)
        assert JOB["id"] in text, lang
        assert reports.check(text, "aar", jobs=[JOB])["ok"], (lang, reports.check(text, "aar", jobs=[JOB])["problems"])
    en = fill.draft("aar", "en", 24, FACTS)
    cut = en.split("## Hidden sessions")[0]
    r = reports.check(cut, "aar", jobs=[JOB])
    assert not r["ok"] and any("Hidden sessions" in p for p in r["problems"])


def test_hidden_problems_unit():
    assert hidden.hidden_problems({}, None) == [] and hidden.hidden_problems({}, []) == []
    assert hidden.hidden_problems({"Hidden sessions": ["Job 0b442c: x. PR none."]}, [JOB]) == []
    assert hidden.hidden_problems({"Hidden sessions": ["Job 0b442c: x."]}, [JOB])            # its PR is not said
    assert hidden.hidden_problems({"Hidden sessions": ["Nothing runs."]}, [JOB])


def test_g19_309_the_words_pull_request_pass_the_report_check():
    # The plain words 'pull request' name the job's PR (any case); the FAIL line names every accepted form.
    line = "Job 0b442c: finish the row. no pull request yet."
    assert hidden.hidden_problems({"Hidden sessions": [line]}, [JOB]) == []
    assert hidden.hidden_problems({"Hidden sessions": ["Job 0b442c: x. Pull Request 12."]}, [JOB]) == []
    assert hidden.hidden_problems({"Hidden sessions": ["Job 0b442c: x."]}, [JOB])            # still fails with no PR
    fail = hidden.hidden_problems({"Hidden sessions": ["Job 0b442c: x."]}, [JOB])[0]
    assert "pull request" in fail and "/pull/N" in fail
