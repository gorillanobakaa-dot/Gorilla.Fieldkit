"""The PACE ladder: the cable first, SSH when the cable takes nothing, and the net log when neither does."""
from fieldkit.zero import pace

ROWS = [{"id": "air", "path": "ssh", "from": ["[VAIO-LNX]"]}, {"id": "vaio", "path": "cable"}]
ENTRY = {"id": "E-1", "kind": "handover"}


class Cable:
    def __init__(self, ok):
        self.ok = ok

    def devices(self):
        return ["vaio"]

    def push(self, entry, net):
        return [{"channel": "cable", "target": "vaio", "ok": self.ok, "detail": ""}]


def never(*a):
    raise AssertionError("SSH is only the alternate")


def test_the_cable_is_primary():
    assert pace.push(ENTRY, {}, Cable(True), never, ROWS, "[VAIO-LNX]")[0] == "P"


def test_ssh_is_the_alternate_only_from_the_computer_with_the_key():
    sent = []
    rung, out = pace.push(ENTRY, {}, Cable(False), lambda d, t: sent.append(d) or {"ok": True}, ROWS, "[VAIO-LNX]")
    assert (rung, sent) == ("A", ["air"]) and out[-1]["channel"] == "ssh"
    assert pace.push(ENTRY, {}, Cable(False), never, ROWS, "[L15-WIN]")[0] == "C"


def test_a_failing_alternate_leaves_it_in_the_log():
    def broken(*a):
        raise OSError("unreachable")
    assert pace.push(ENTRY, {}, Cable(False), broken, ROWS, "[VAIO-LNX]")[0] == "C"


def test_the_ladder_names_an_unavailable_rung():
    text = "\n".join(pace.lines(pace.ladder(Cable(True), ROWS, "[L15-WIN]")))
    assert "PACE A ssh    not available here" in text
