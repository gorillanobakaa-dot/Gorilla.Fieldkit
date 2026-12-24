"""The faults of the Gorilla.Web window stay in its cookbook, each with a check on the source (owner, 2026-12-24)."""
import pytest

from fieldkit.cookbook import registry, schema

BOOK = registry.PROJECTS / "gorilla-web" / "cookbook.yaml"


def _walk(procedure):
    """The steps in the order a reader is led through them, so a step that nobody reaches does not count."""
    steps = {s["id"]: s for s in schema.procedure(schema.load(BOOK), procedure)["steps"]}
    seen, at = [], next(iter(steps))
    while at and at not in [s["id"] for s in seen]:
        seen.append(steps[at])
        at = steps[at].get("next")
    return seen, steps


@pytest.mark.parametrize("must", ["text_cursor.blink = false", "fn no_page_is_a_dead_end",
                                  "fn a_damaged_file_never_stops_the_window", "fn said("])
def test_a_window_change_passes_every_known_fault(must):
    seen, steps = _walk("window")
    assert len(seen) == len(steps) and any(must in s["check"] for s in seen)


def test_a_release_checks_its_page_before_the_tag():
    checks = [s["check"] for s in _walk("release")[0]]
    page = [i for i, c in enumerate(checks) if "release-page check releases/notes" in c]
    tag = [i for i, c in enumerate(checks) if "ls-remote --exit-code --tags" in c]
    assert page and tag and page[0] < tag[0]
