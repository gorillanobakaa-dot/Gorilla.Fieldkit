"""A test that leaves the owner's STOP file behind is the one that fails, and a person's own STOP is never touched."""
import os


def test_a_stop_file_left_by_a_test_is_seen_once_and_goes(tmp_path):
    import conftest
    stop = str(tmp_path / "STOP")
    assert conftest._stop_file_left(False, stop) is False            # nothing there: nothing to say
    (tmp_path / "STOP").write_text("left", encoding="utf-8")
    assert conftest._stop_file_left(False, stop) is True, "the test that left it is the one that fails"
    assert not os.path.exists(stop) and conftest._stop_file_left(False, stop) is False


def test_a_stop_file_that_was_there_before_the_test_is_a_persons_own_and_stays(tmp_path):
    import conftest
    (tmp_path / "STOP").write_text("the owner stopped the autopilot", encoding="utf-8")
    assert conftest._stop_file_left(True, str(tmp_path / "STOP")) is False
    assert (tmp_path / "STOP").read_text(encoding="utf-8") == "the owner stopped the autopilot"


def test_the_watched_file_is_the_one_fieldkit_uses_with_nothing_replaced():
    import conftest
    from fieldkit.autopilot import hardlines
    state = os.environ.get("FIELDKIT_AUTOPILOT_STATE") or os.path.join(os.path.expanduser("~"), ".fieldkit", "autopilot")
    assert os.path.normcase(conftest._STOP_LEFT) == os.path.normcase(os.path.join(state, "STOP"))
    assert os.path.basename(conftest._STOP_LEFT) == hardlines.STOP_FILE.name == "STOP"
