"""G14.46: a side session uses the owner's chosen Antigravity model, not the parent's; argv[0] stays the program."""
import base64

from fieldkit.antigravity import session_start as ss


def test_owner_choice_beats_parent_model(monkeypatch):
    monkeypatch.setattr(ss, "owner_model", lambda remembered=None: "gemini-4-hydrogen-low")
    env = {"ANTIGRAVITY_MODEL": "gemini-4-carbon-medium"}
    assert ss.resolve_model(None, env=env) == "gemini-4-hydrogen"


def test_explicit_model_still_wins(monkeypatch):
    monkeypatch.setattr(ss, "owner_model", lambda remembered=None: "gemini-4-hydrogen-low")
    assert ss.resolve_model("neon") == "gemini-4-neon-medium"


def test_owner_model_picks_side_then_newest_and_ignores_other_agents():
    rem = {
        "build": {"agent": "claude", "model": "claude-sonnet-5-5", "at": "2026-12-14 10:00:00"},
        "review": {"agent": "agy", "model": "gemini-4-carbon-medium", "at": "2026-12-01 10:00:00"},
        "docs": {"agent": "antigravity", "model": "gemini-4-hydrogen-low", "at": "2026-12-10 10:00:00"},
    }
    assert ss.owner_model(rem) == "gemini-4-hydrogen-low"
    rem["side"] = {"agent": "agy", "model": "gemini-4-neon-medium", "at": "2026-11-01 10:00:00"}
    assert ss.owner_model(rem) == "gemini-4-neon-medium"
    assert ss.owner_model({}) == ""
    assert ss.owner_model({"x": {"agent": "agy", "model": "not a model!"}}) == ""


def test_windows_launch_keeps_program_separate_from_arguments():
    argv = ["C:/Program Files/agy/agy.exe", "--model", "gemini-4-hydrogen", "-i", "do it\nnow"]
    launch, _ = ss.launch_visible_argv(argv, "t", platform_name="win32", which=lambda n: None)
    enc = launch[-1].split("-EncodedCommand', '")[1].split("'")[0]
    inner = base64.b64decode(enc).decode("utf-16-le")
    assert "& 'C:/Program Files/agy/agy.exe' @(" in inner
    assert "'--model', 'gemini-4-hydrogen'" in inner
