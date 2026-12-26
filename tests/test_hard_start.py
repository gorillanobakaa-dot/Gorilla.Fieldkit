"""G19.168: `task start` itself (not only jobmodel.decide) gives a hard job the allowed stronger model and says so.
Each test calls tasks.start with an injected launch and reads the record and the printed line."""
import pytest

from fieldkit.lifecycle import jobmodel, modelexception as me, models, tasks

NOW = 1_790_000_000
OPUS55, OPUS56, SONNET = "claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5"


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setattr(models, "mandate_allows", lambda m, today=None: (False, "no mandate"))
    monkeypatch.setattr(jobmodel, "_journal", lambda dec: None)


def grant(monkeypatch, on):
    """The owner's `models allow opus-5-5` (a standing worker choice) is live, or nothing is."""
    ex = {"until": "2027-01-11", "by": "owner-at-terminal", "why": "t"}
    monkeypatch.setattr(me, "active", lambda m, now=None: ex if on and "opus-5-5" in m else None)
    monkeypatch.setattr(me, "standing", lambda now=None: (
        {"agent": "claude", "model": OPUS55, "helper": "claude-haiku-5-5", "thinking": "high", "until": "2027-01-11"}
        if on else None))


def start(tmp_path, extra="", **kw):
    p = tmp_path / "b.md"
    p.write_text(f"# Alpha bravo hard\nTHE REAL QUESTION: does it ship?\nACCEPT: file b.md exists\n{extra}\nPlan G15.4.",
                 encoding="utf-8")
    return tasks.start(p, cwd=tmp_path, launch=lambda a: {"pid": 7, "log": "L"}, now=NOW,
                       worktree=lambda repo, tid: (tmp_path / "wt", "own"), **kw)


def test_hard_with_a_standing_grant_starts_on_the_allowed_opus_and_says_so(tmp_path, monkeypatch, capsys):
    grant(monkeypatch, True)
    rec = start(tmp_path, difficulty="hard")
    assert rec["model"] == OPUS55 and f"hard job starts on {OPUS55}" in capsys.readouterr().err


def test_a_hard_line_in_the_brief_counts_like_the_option(tmp_path, monkeypatch, capsys):
    grant(monkeypatch, True)
    rec = start(tmp_path, extra="difficulty: hard")
    assert rec["model"] == OPUS55 and "hard job starts on" in capsys.readouterr().err


def test_hard_with_nothing_allowed_starts_sonnet_and_says_why(tmp_path, monkeypatch, capsys):
    grant(monkeypatch, False)
    rec = start(tmp_path, difficulty="hard")
    err = capsys.readouterr().err
    assert rec["model"] == SONNET and "no stronger model is allowed" in err and SONNET in err


def test_a_short_name_means_the_allowed_model(tmp_path, monkeypatch):
    grant(monkeypatch, True)
    assert start(tmp_path, model="opus", agent="claude", thinking="high", require_choice=True)["model"] == OPUS55


def test_a_refused_exact_id_names_the_spelling_that_works(tmp_path, monkeypatch):
    grant(monkeypatch, True)
    with pytest.raises(ValueError) as e:
        start(tmp_path, model=OPUS56, agent="claude", thinking="high")
    assert f"use --model {OPUS55}" in str(e.value)


def test_extreme_advice_is_not_a_model_that_is_refused(tmp_path, monkeypatch):
    grant(monkeypatch, True)
    with pytest.raises(ValueError) as e:
        start(tmp_path, difficulty="extreme")
    assert OPUS56 not in str(e.value).split("use")[-1]
