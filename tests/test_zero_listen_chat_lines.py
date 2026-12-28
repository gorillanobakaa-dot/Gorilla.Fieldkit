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
