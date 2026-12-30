"""G19.565 steps 4 and 5: open steps become rows of their own; two changes to one row file join step by step."""
from fieldkit.lifecycle import stepcut
from fieldkit.method import mergedriver as md

ROW_FILE_TEXT = "---\nstate: PARTLY\nplan: G19\n---\n# R\n\n1. DONE: a.\n2. OPEN: b\n   more\n3. OPEN: c.\n4. OPEN: d.\n5. OPEN: the public release.\n\nDone when: x.\n"


def test_three_open_steps_are_cut_into_rows_of_their_own():
    row, new = stepcut.cut("G19.900", ROW_FILE_TEXT)
    assert sorted(new) == ["G19.900-step2.md", "G19.900-step3.md", "G19.900-step4.md"]
    assert "2. CUT: its own row G19.900-step2" in row and "5. OPEN: the public release." in row
    assert "   more" in new["G19.900-step2.md"] and "1. OPEN: b" in new["G19.900-step2.md"]


def test_a_row_with_two_open_steps_is_left_alone():
    text = ROW_FILE_TEXT.replace("3. OPEN: c.", "3. DONE: c.").replace("4. OPEN: d.", "4. DONE: d.")
    assert stepcut.cut("G19.900", text) == (text, {})


def test_a_step_only_time_can_fill_is_neither_cut_nor_counted():
    count = "OPEN: programs a day. Read it from the journal and write the number, with the date, here."
    one = ROW_FILE_TEXT.replace("4. OPEN: d.", f"4. {count}")
    assert stepcut.cut("G19.900", one) == (one, {})
    row, new = stepcut.cut("G19.900", ROW_FILE_TEXT.replace("5. OPEN: the public release.", f"5. {count}"))
    assert len(new) == 3 and f"5. {count}" in row


def test_two_changes_to_different_steps_of_one_row_join():
    ours = ROW_FILE_TEXT.replace("2. OPEN: b", "2. DONE: b")
    theirs = ROW_FILE_TEXT.replace("3. OPEN: c.", "3. DONE: c.")
    out = md.merge_planrow(ROW_FILE_TEXT, ours, theirs)
    assert "2. DONE: b" in out and "3. DONE: c." in out


def test_a_step_one_side_marks_done_wins_over_a_changed_open_text():
    ours = ROW_FILE_TEXT.replace("4. OPEN: d.", "4. DONE: d, on main.")
    theirs = ROW_FILE_TEXT.replace("4. OPEN: d.", "4. OPEN: d, reworded.")
    assert "4. DONE: d, on main." in md.merge_planrow(ROW_FILE_TEXT, ours, theirs)


def _rule_world(monkeypatch, tmp_path, text):
    from types import SimpleNamespace
    from fieldkit.lifecycle import slotfill
    sent = []
    p = SimpleNamespace(repo=str(tmp_path), ship_flips=lambda files, rows: sent.append((files, rows)) or (True, "sent"))
    monkeypatch.setattr(slotfill, "main_file_rows", lambda repo: [slotfill.row_of_text("G19.900", text)])
    monkeypatch.setattr(slotfill, "git_main_text", lambda repo, path: text)
    monkeypatch.setattr(slotfill, "zero_marks", lambda path=None: {})
    return p, sent


def test_the_keeper_rule_ships_the_row_and_its_step_rows_once(monkeypatch, tmp_path):
    p, sent = _rule_world(monkeypatch, tmp_path, ROW_FILE_TEXT)
    st = {}
    acts = stepcut.rule(p, {}, st, {})
    assert len(acts) == 1 and len(sent) == 1
    files, rows = sent[0]
    assert rows == ["G19.900"] and "docs/plan/rows/G19.900-step2.md" in files and "docs/plan/rows/G19.900.md" in files
    assert stepcut.rule(p, {}, st, {}) == [] and len(sent) == 1   # the same text is not sent twice


def test_a_row_in_an_open_request_or_waiting_for_the_release_is_left_whole(monkeypatch, tmp_path):
    p, sent = _rule_world(monkeypatch, tmp_path, ROW_FILE_TEXT)
    p.row_requests = lambda: {"G19.900": 4680}
    assert stepcut.rule(p, {}, {}, {}) == [] and not sent
    p, sent = _rule_world(monkeypatch, tmp_path, ROW_FILE_TEXT.replace("plan: G19", "plan: G19\nwaits: release"))
    assert stepcut.rule(p, {}, {}, {}) == [] and not sent


def test_the_keeper_rule_waits_while_a_shipment_moves(monkeypatch, tmp_path):
    from fieldkit.lifecycle import flipship
    p, sent = _rule_world(monkeypatch, tmp_path, ROW_FILE_TEXT)
    flipship.folder(tmp_path).mkdir(parents=True)
    (flipship.folder(tmp_path) / "x.json").write_text("{}")
    assert stepcut.rule(p, {}, {}, {}) == [] and not sent
