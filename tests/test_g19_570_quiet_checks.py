"""G19.570 item 709: a room helper that fails open leaves one FAILOPEN line in the hook log."""
from fieldkit.autopilot import hardlines, room


def test_a_broken_rotate_helper_leaves_one_line_and_does_not_raise(tmp_path, monkeypatch):
    monkeypatch.setattr(hardlines, "STATE", tmp_path)
    from fieldkit.tokens import rotate

    def boom(call, event):
        raise RuntimeError("rotate broke")
    monkeypatch.setattr(rotate, "hook_line", boom)
    assert room._rotate({}, "UserPromptSubmit", "ctx") == "ctx"
    log = (tmp_path / "hook.log").read_text(encoding="utf-8")
    assert "FAILOPEN" in log and "room._rotate" in log and "rotate broke" in log
