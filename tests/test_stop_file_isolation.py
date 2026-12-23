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
    # the home the machine had when the tests began: inside a test the home folder is that test's own empty one
    state = os.environ.get("FIELDKIT_AUTOPILOT_STATE") or os.path.join(conftest._HOME_AT_START, ".fieldkit", "autopilot")
    assert os.path.normcase(conftest._STOP_LEFT) == os.path.normcase(os.path.join(state, "STOP"))
    assert os.path.basename(conftest._STOP_LEFT) == hardlines.STOP_FILE.name == "STOP"


def test_a_stop_file_that_appeared_says_who_wrote_it(tmp_path):
    import conftest
    stop = tmp_path / "STOP"
    assert conftest._stop_text(False, str(stop)) == ""               # nothing there
    stop.write_text("2026-12-23 02:41:03  the owner said stop\n", encoding="utf-8")
    assert conftest._stop_text(False, str(stop)) == "2026-12-23 02:41:03  the owner said stop"
    assert conftest._stop_text(True, str(stop)) == "", "a person's own STOP file is not read out into a test log"


def test_a_command_of_the_tester_path_keeps_its_state_in_its_own_empty_home():
    """Run 51229539375 (2026-12-23, Windows): the STOP file of the machine's own home appeared between 02:41:03 and
    02:41:07 while the sweep ran `fk autopilot-stop` (02:41:02 to 02:41:05) and no other test ran. A command of the
    tester path gets an empty home: what it writes belongs there. `autopilot status` only reads, so it is asked on
    every computer; the stop itself only on a throwaway CI machine."""
    import json
    import conftest
    from fieldkit.method import tester_path
    real = os.path.normcase(os.path.realpath(os.path.dirname(conftest._STOP_LEFT)))
    code, out = tester_path.run_fresh("fieldkit autopilot status")
    assert code == 0 and "{" in out, out
    state = json.loads(out[out.index("{"):out.rindex("}") + 1])["state"]
    # every test has a home of its own now (conftest._own_home_folder): a command that got no empty home of ITS own
    # would answer from this test's home, not from the machine's, so both are asked
    mine = os.path.normcase(os.path.realpath(os.path.join(os.path.expanduser("~"), ".fieldkit", "autopilot")))
    assert os.path.normcase(os.path.realpath(state)) not in (real, mine), \
        f"the command answered from the real folder or this test's home, not from its own empty home: {out}"
    if os.environ.get("CI") and not os.path.exists(conftest._STOP_LEFT):
        # Run 51240888266 (Windows): the same command from the checkout wrote nothing here, and the sweep's own wrote the
        # real file. What the sweep does differently is asked one step at a time; each answer carries the folder the
        # command itself named, so the failing line says whether the command or somebody beside it wrote the file.
        from concurrent.futures import ThreadPoolExecutor

        def left(label, out):
            there, said = os.path.exists(conftest._STOP_LEFT), conftest._stop_text(False)
            conftest._stop_file_left(False)                          # this test wrote it: this test takes it away
            assert not there, f"{label}: `fk autopilot-stop` from an empty home wrote the real STOP file ({said!r}); it answered: {out}"

        left("from the checkout", tester_path.run_fresh("fk autopilot-stop")[1])
        with tester_path.own_copy() as root:
            left("from the sweep's own copy of the code", tester_path.run_fresh("fk autopilot-stop", None, root)[1])
            beside = ["fk autoaccept-list", "fk autopilot-gemini", "fk autopilot-stop", "fk black-theme"]
            with ThreadPoolExecutor(max_workers=3) as ex:
                outs = list(ex.map(lambda c: tester_path.run_fresh(c, None, root), beside))
            left("from the sweep's own copy, three commands at a time", outs[2][1])
