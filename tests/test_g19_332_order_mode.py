from fieldkit.lifecycle import sessionmode, subslots


def test_g19_332_an_order_for_another_session_is_checked_against_that_sessions_mode():
    assert subslots.RUNNING["economy"] == 1          # the case: the owner's guard allows one, not four
    assert sessionmode.readers_at_once("1") == 1
    assert sessionmode.readers_at_once("5b") == subslots.RUNNING["time-sensitive"]
    assert sessionmode.readers_at_once("3") == 4
    assert "at most 1 reader at once" in sessionmode.order_line("1")
    assert "at most 4 readers at once" in sessionmode.order_line("3")


def test_g19_332_an_order_asking_more_readers_than_the_mode_allows_is_refused_with_the_number():
    why = sessionmode.order_refusal("Audit the code with 4 readers at once.", "1")
    assert why and "ASKS 4 AT ONCE" in why and "at most 1 reader at once" in why
    assert sessionmode.order_refusal("run in parallel 4 workers", "1")
    assert sessionmode.order_refusal("Audit with 4 readers at once.", "3") is None      # Fast allows 4
    assert sessionmode.order_refusal("Audit one file at a time.", "1") is None
