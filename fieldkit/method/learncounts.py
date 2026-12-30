"""G19.551 step 13: the four counts of the learning harness, each read in this process by the command that already
counts it (`fieldkit lessons proofs|wire|check`). None = "not measured yet", never 0. Used as floor sources by
projects/fieldkit/project.yaml (goals.floors)."""
from pathlib import Path


def unrecorded(root):
    """(a) mistakes found without a record: nothing counts it yet (`lessons notice` finds pairs but does not open the
    record by itself: row G19.558) -> None."""
    return None


def untested_rules(root):
    """(b) rules on the don't list that name no test or proof (`fieldkit lessons proofs`); may only shrink."""
    from . import ruleproofs
    return float(len(ruleproofs.count(Path(root))["dont"][1]))


def lessons_not_taken(root):
    """(c) lessons marked every_project that a project's cookbook does not name (`fieldkit lessons wire`)."""
    from . import lessonwire, mistakes
    tab = lessonwire.table(mistakes.load().get("entries") or [], Path(root))
    return float(sum(len(v["not_taken"]) for v in tab.values()))


def seen_again(root):
    """(d) slips of the last 7 days that repeat a mistake whose check was already written (`lessons check`)."""
    from . import lessons
    return float(lessons.conduct_repeats(root=Path(root)))
