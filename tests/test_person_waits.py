from fieldkit.lifecycle import person_waits as pw


def test_every_wait_says_what_ends_it():
    rows = pw.waits()
    assert len(rows) > 4
    assert all(w.get("what") and w.get("ends") for w in rows)


def test_list_is_four_lines_and_loses_nothing():
    rows = [{"what": f"w{i}", "ends": f"e{i}"} for i in range(9)]
    out = pw.lines(rows)
    assert len(out) == 4 and out[:3] == ["w0 -> e0", "w1 -> e1", "w2 -> e2"]
    assert "+6 more" in out[3]  # 3 shown + 6 counted = 9
    assert "fieldkit/lifecycle/person_waits.yaml" in out[3]  # the named place exists, no dead command
    assert pw.lines(rows[:4]) == [f"w{i} -> e{i}" for i in range(4)]


def test_waits_from_skills_and_mandate_are_listed():
    ids = {w["id"] for w in pw.waits()}
    assert {"mandate-ends", "old-mac-sudo", "auto-accept-off"} <= ids
