"""G12.11: a release goes only through its project's written procedure, and fails before any queue."""
import inspect

import pytest

from fieldkit.cookbook import steps
from fieldkit.method import releasedoor, ship, shiprelease

SLUG = "gorillanobakaa-dot/Gorilla.Opencode"


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path))
    return tmp_path


def _at_publish(project="gorilla-opencode"):
    _, proc = releasedoor.project_of(SLUG)
    pub = next(s for s in proc["steps"] if releasedoor.PUBLISH.search(s["run"]))
    for s in proc["steps"]:
        if s["id"] == pub["id"]:
            break
        steps._write(project, "release", {"event": "done", "step": s["id"]})
    return pub


def test_every_project_with_a_publish_step_has_a_door():
    for slug in (SLUG, "gorillanobakaa-dot/Gorilla.Fieldkit", "gorillanobakaa-dot/Gorilla.Web"):
        pid, proc = releasedoor.project_of(slug)
        assert pid and proc, slug


def test_unknown_repository_has_no_door():
    assert releasedoor.project_of("someone/else") == (None, None)


def test_publish_refused_before_the_publish_step_with_the_exact_next_command(journal):
    r = releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)
    assert r["state"] == "use-the-procedure"
    assert r["next"].startswith("fieldkit cookbook next gorilla-opencode release")


def test_publish_open_at_the_publish_step(journal):
    _at_publish()
    assert releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG) is None


def test_hotfix_never_opens_the_door(journal):
    r = releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)
    assert r and "hotfix" not in r["error"]


def test_wrong_version_refused_at_the_publish_step(journal):
    _at_publish()
    steps.values("gorilla-opencode", "release", {"v": "0.1.184"})
    assert releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)


def test_tag_step_needs_a_run_in_progress(journal):
    assert releasedoor.door(".", "v0.1.185", publish=False, slug=SLUG)
    steps._write("gorilla-opencode", "release", {"event": "done", "step": "R0"})
    assert releasedoor.door(".", "v0.1.185", publish=False, slug=SLUG) is None


def test_router_turns_back_a_hand_typed_release(journal, monkeypatch):
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: SLUG)
    r = releasedoor.refusal_for_command("fieldkit ship gh-release v0.1.185 -- --candidate c.yaml", ".")
    assert r["route"] == "release-outside-the-procedure" and "cookbook next" in r["use"]
    assert releasedoor.refusal_for_command("fieldkit ship status", ".") is None


def test_the_tool_router_itself_turns_it_back(journal, monkeypatch):
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: SLUG)
    r = toolrouter.route("fieldkit ship gh-release v0.1.185 -- --candidate c.yaml", ".")
    assert r and r["route"] == "release-outside-the-procedure"


def test_the_door_and_cheap_checks_come_before_queueing_and_network():
    """Order inside the code, so a stopped release stops in seconds."""
    src = inspect.getsource(shiprelease.release)
    assert src.index("releasedoor.door") < src.index('"fetch"') < src.index("check-runs") < src.index("releasegate")
    assert src.index('row("version"') < src.index("check-runs") and src.index('row("notes"') < src.index("check-runs")
    gsrc = inspect.getsource(ship.gh_release)
    assert gsrc.index("releasedoor.door") < gsrc.index("not found") < gsrc.index("releasecandidate.publish(")
