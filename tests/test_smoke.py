"""G9.4: the smoke check passes what is sound, FAILS what is broken, never starts what could change something, and a
smoke pass never counts as more than "tested"."""
import json

from fieldkit.desk import cards, smoke

CARD = {"safety": "read-only"}
GUARDED = ('import argparse\n\ndef main():\n    argparse.ArgumentParser().parse_args()\n\n'
           'if __name__ == "__main__":\n    main()\n')


def _tool(path, **more):
    return dict({"id": "t", "path": str(path), "entry": ["python", str(path)]}, **more)


def test_broken_cards_fail(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("def (:\n", encoding="utf-8")
    assert smoke.plan_card(_tool(bad), CARD)["status"] == smoke.FAIL
    assert smoke.plan_card(_tool(tmp_path / "gone.py"), CARD)["status"] == smoke.FAIL
    assert smoke.check_cli(["no-such-command"])[0] == smoke.FAIL
    assert smoke.check_cli(["cards", "no-such-action"])[0] == smoke.FAIL
    assert smoke.check_cli(["cards", "smoke"])[0] == smoke.PASS


def test_a_file_broken_after_it_was_compiled_fails(tmp_path):
    """The current compiled file stands for the compile (458 of them, half the check's time); an older one does not."""
    import py_compile
    p = tmp_path / "tool.py"
    p.write_text(GUARDED, encoding="utf-8")
    py_compile.compile(str(p), doraise=True)
    assert smoke.plan_card(_tool(p), {"safety": "irreversible"})["status"] == smoke.PASS
    p.write_text(GUARDED + "def (:\n", encoding="utf-8")
    assert smoke.plan_card(_tool(p), CARD)["status"] == smoke.FAIL


def test_a_tool_not_gathered_here_is_skipped_never_passed(tmp_path):
    gone = tmp_path / "toolbox" / "x" / "x.py"
    assert smoke.plan_card(_tool(gone, repo="owner/x"), CARD)["status"] == smoke.SKIP


def test_only_read_only_probe_safe_files_are_started(tmp_path):
    good = tmp_path / "good.py"
    good.write_text(GUARDED, encoding="utf-8")
    assert "--help" in smoke.plan_card(_tool(good), CARD)["argv"]
    assert "argv" not in smoke.plan_card(_tool(good), {"safety": "irreversible"})
    onload = tmp_path / "onload.py"
    onload.write_text("open('made', 'w').close()\n", encoding="utf-8")
    row = smoke.plan_card(_tool(onload), CARD)
    assert row["status"] == smoke.PASS and row["check"] == "parse" and not (tmp_path / "made").exists()


def test_help_that_dies_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_SCRATCH_ROOT", str(tmp_path / "scratch"))
    monkeypatch.setenv("FIELDKIT_SCRATCH_STATE", str(tmp_path / "state"))
    dies = tmp_path / "dies.py"
    dies.write_text(GUARDED.replace("    argparse", "    raise SystemExit(7)\n    argparse"), encoding="utf-8")
    good = tmp_path / "good.py"
    good.write_text(GUARDED, encoding="utf-8")
    rows = [smoke.plan_card(_tool(p), CARD) for p in (dies, good)]
    smoke._start(rows)
    assert [r["status"] for r in rows] == [smoke.FAIL, smoke.PASS]
    assert not list((tmp_path / "scratch").iterdir()), "its folder goes once the answers are read"


def test_record_and_trust(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "TEST_RESULTS", tmp_path / "test-results.json")
    f = tmp_path / "a.py"
    f.write_text("x = 1\n", encoding="utf-8")
    sha = cards.file_sha(f)
    cards.TEST_RESULTS.write_text(json.dumps({"declared": {"ok": False, "sha256": sha}}), encoding="utf-8")
    rows = [{"id": i, "path": str(f), "status": s, "check": "parse"}
            for i, s in (("declared", smoke.PASS), ("ok", smoke.PASS), ("bad", smoke.FAIL), ("skipped", smoke.SKIP))]
    assert smoke.record(rows) == 2
    res = cards.test_results()
    assert res["declared"] == {"ok": False, "sha256": sha} and "skipped" not in res
    card = {"reviewed": True, "inputs": [], "safety": "read-only", "entry": ["python"], "path": str(f), "tests": []}
    assert cards.trust(dict(card, id="ok"), res) == ("tested", ["only smoke-checked"])
    assert cards.trust(dict(card, id="bad"), res) == ("carded", ["smoke check failed"])
    assert cards.trust(dict(card, id="skipped", tests=[["x"]]), res) == ("carded", ["tests not passed yet"])
