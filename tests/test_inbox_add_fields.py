"""G15.50: an owner item needs KIND, PROJECT, plain line and both effects; a command that would prompt is refused."""
import pytest

from fieldkit.autopilot import inbox

FULL = dict(project="Fieldkit", plain="Fix the thing.", approve_effect="It is fixed.", leave_effect="Nothing changes.")


@pytest.fixture(autouse=True)
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(inbox, "_refresh", lambda: None)
    inbox.INBOX.mkdir()


@pytest.mark.parametrize("field", ["project", "plain", "approve_effect", "leave_effect"])
def test_missing_field_is_refused_and_named(field):
    facts = {k: v for k, v in FULL.items() if k != field}
    r = inbox.add("t", "w", kind="hardline", explain=facts)
    assert r["routed"] == "refused" and "needs" in r["why"]


def test_prompting_command_is_refused():
    r = inbox.add("t", "w", "fieldkit ship doctor --loosen", kind="hardline", explain=FULL)
    assert r["routed"] == "refused" and "--yes" in r["why"]


def test_complete_item_passes_the_new_checks():
    r = inbox.add("t", "w", "fieldkit ship doctor --loosen --yes", kind="hardline", explain=FULL)
    assert "needs" not in r.get("why", "") and "--yes" not in r.get("why", "")
