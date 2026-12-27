from fieldkit.method import ship


def test_g19_321_a_connection_refused_push_is_queued_and_tried_again():
    assert not ship.refused_not_network("fatal: unable to connect to github.com: Connection refused")
    assert not ship.refused_not_network("ssh: connect to host github.com port 22: Connection refused")
    # a real refusal stays a refusal, never retried
    assert ship.refused_not_network("! [rejected] x -> x (non-fast-forward)")
    assert ship.refused_not_network("error: failed to push some refs to 'origin'")
    assert ship.refused_not_network("remote: Permission denied")
