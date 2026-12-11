"""E10 test 2 (owner as the ADHD/layman tester, 2026-12-11): `fk status` leads to the status, not to a leak check.
Where the words are found (goals.yaml), the status page (sitrep with a plan block), and the placeholder echo."""
import pytest

from fieldkit import plan_progress
from fieldkit.desk import finder, findlist
from fieldkit.sitrep import gather

REPORT = {"started": "2026-12-08 04:31", "started_rows": 50, "window": {"per_day": -4.0},
          "now": {"total": 110, "done": 60, "dropped": 10, "open": 40, "added": 60, "removed": 0,
                  "done_original": 45, "done_added": 15}}


def goals():
    return findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "goals.yaml")["goals"]


@pytest.mark.parametrize("phrase", ["status", "how far", "how are we doing", "what is left", "what is done", "jobs running",
                                    "stare", "cat mai e", "unde suntem", "ce s-a facut"])
def test_status_words_lead_to_the_sitrep_first(phrase):
    assert phrase in goals()["sitrep"] or phrase in goals()["command:plan progress"] or phrase in goals()["command:task status"]
    assert phrase in goals()["sitrep"] or phrase in goals()["command:task status"]


@pytest.mark.parametrize("phrase", ["progress", "how much is done", "percent done", "progres", "cat s-a facut"])
def test_progress_words_lead_to_the_plan_progress(phrase):
    assert phrase in goals()["command:plan progress"]


def test_the_status_alias_runs_the_sitrep_with_its_progress_block():
    aliases = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "aliases.yaml")
    assert "sitrep gather --render" in str(aliases["aliases"]["status"]["run"]) if "aliases" in aliases \
        else "sitrep gather --render" in str(aliases["status"]["run"])


def test_percent_lines_say_overall_first_rows_and_added_rows():
    p = plan_progress.percent_lines(REPORT)
    assert (p["all"], p["first"], p["added"], p["live"], p["left"]) == (60, 90, 25, 100, 40)
    empty = dict(REPORT, now=dict(REPORT["now"], total=0, dropped=0, added=0))
    assert plan_progress.percent_lines(empty)["added"] == 0                      # no division by zero


def facts(**kw):
    t = {k: [] for k in ("running", "blocked", "died", "done", "failed", "not-started")}
    return dict({"at": "2026-12-11 18:00", "hours": 24, "tasks": t, "prs": [], "merged": [], "sessions": [], "builds": [],
                 "inbox": [], "ideas": [], "defects": {}, "watchers": [], "net": {}, "tidy": {}}, **kw)


def test_the_status_page_has_the_percent_and_the_problem_lines():
    p = plan_progress.percent_lines(REPORT)
    text = gather.build_text(facts(progress=p, tasks=dict(facts()["tasks"], died=[{"title": "Job X", "id": "abcdef123456"}])))
    assert "60% of the plan is done: 60 of 100 rows, 40 left." in text
    assert "Of the first rows 90% are done; of the added rows 25%." in text and "shrinking by 4 rows a day" in text
    assert "Died with no report: Job X" in text and "Look at the log of: Job X." in text
    assert "What I need from you" in text and "Where we started" in text
    assert "% of the plan" not in gather.build_text(facts())                     # no plan facts: no plan lines


def test_the_status_page_speaks_romanian_too():
    assert "60% din plan e gata" in gather.build_text(facts(progress=plan_progress.percent_lines(REPORT)), lang="ro")


def test_a_label_printed_by_a_page_is_not_a_search():
    assert finder.is_placeholder(["TASK:", "the", "build-harness", "task"])
    assert not finder.is_placeholder(["status"]) and not finder.is_placeholder(["task:", "x"]) and not finder.is_placeholder([])
    assert "fk status" in finder.placeholder_hint(["TASK:"])
    assert finder.main(["--", "TASK:", "the", "build-harness", "task"]) == 2


def test_a_page_never_prints_a_label_a_person_would_type_back():
    said = finder.page({"id": "x", "title": "Does x", "entry": ["fieldkit", "x"], "safety": "read-only",
                        "inputs": [{"name": "task", "help": "the build-harness task"},
                                   {"name": "deep", "flag": "--deep", "help": "look deeper"}]})
    assert "TASK" not in said and "--deep: look deeper" in said and "the build-harness task" in said
