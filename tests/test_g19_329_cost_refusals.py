"""G19.329: each cost or model refusal says when it ends or what to do next."""
from pathlib import Path

LIFE = Path(__file__).resolve().parents[1] / "fieldkit" / "lifecycle"


def test_g19_329_each_cost_refusal_names_when_it_ends_or_the_next_step():
    cost = (LIFE / "costguard.py").read_text(encoding="utf-8")
    models = (LIFE / "models.py").read_text(encoding="utf-8")
    subs = (LIFE / "subslots.py").read_text(encoding="utf-8")
    assert "new jobs start again tomorrow, and only the owner changes the factor" in cost
    assert "`fieldkit models allow` also lets it start, for 24 hours" in models
    assert "make the lifecycle state folder writable, then start the job again" in models
    assert "search with the harness's own file search instead" in subs
    assert "it is tried again on the next start, and nothing is deleted" in subs
