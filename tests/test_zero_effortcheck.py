from fieldkit.zero import effortcheck as e


def test_opus_high_warns():
    assert "medium" in e.warning("claude-opus-5-5", "high")


def test_opus_medium_and_sonnet_high_silent():
    assert e.warning("claude-opus-5-5", "medium") == ""
    assert e.warning("claude-sonnet-5-5", "high") == ""
    assert e.warning("claude-opus-5-5", "") == ""


def test_reads_env_then_settings():
    assert e.check({"ANTHROPIC_MODEL": "opus", "CLAUDE_CODE_EFFORT_LEVEL": "xhigh"}, {})
    assert e.check({}, {"model": "opus", "effortLevel": "high"})
    assert e.check({}, {}) == ""
