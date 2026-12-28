from fieldkit.zero import listen


def test_woken_turn_output_orders_the_alarm_into_the_chat(tmp_path, monkeypatch):
    monkeypatch.setattr(listen, "_dir", lambda: tmp_path)
    diary = tmp_path / "keeper.jsonl"
    diary.write_text("", encoding="utf-8")
    seen = []

    def sleep(_):
        diary.write_text('{"what": "SLOTS IDLE woke Zero"}\n', encoding="utf-8")

    assert listen.listen(every=0, out=seen.append, sleep=sleep, rounds=3) == 0
    assert seen[0].startswith("ORDER: show these three lines")
    assert any("SLOTS IDLE woke Zero" in x for x in seen)


def _setup(tmp_path, monkeypatch, reply):
    import json
    monkeypatch.setattr(listen, "_dir", lambda: tmp_path)
    monkeypatch.setattr(listen.alarmscreen if hasattr(listen, "alarmscreen") else __import__("fieldkit.github.alarmscreen", fromlist=["x"]),
                        "_lang", lambda: "en")
    (tmp_path / "keeper.jsonl").write_text("", encoding="utf-8")
    listen.alarm_lines(["SLOTS IDLE woke Zero"])
    first = json.loads((tmp_path / listen.SHOWN).read_text(encoding="utf-8"))["first"]
    tp = tmp_path / "t.jsonl"
    tp.write_text(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": reply.replace("FIRST", first)}]}}) + "\n", encoding="utf-8")
    return str(tp), first


def test_woken_turn_without_the_first_line_is_refused_once_then_passes(tmp_path, monkeypatch):
    tp, first = _setup(tmp_path, monkeypatch, "working on it")
    assert first in listen.unshown(tp)
    assert listen.unshown(tp) == ""
    assert (tmp_path / listen.MISSES).is_file()


def test_woken_turn_with_the_first_line_passes(tmp_path, monkeypatch):
    tp, _ = _setup(tmp_path, monkeypatch, "FIRST ok")
    assert listen.unshown(tp) == ""
    assert not (tmp_path / listen.MISSES).exists()
