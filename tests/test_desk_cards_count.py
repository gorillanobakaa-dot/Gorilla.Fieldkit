"""The card count is the owner's tools, not other people's code (qwen.4 trial audit, 2026-12-09: 561 vendored Rust files
were counted as tools without a card)."""
from fieldkit import harvest
from fieldkit.desk import cards


def test_vendored_and_build_folders_are_not_tools(tmp_path):
    for rel in ("tool/run.py", "tool/vendor/crate/src/lib.rs", "tool/target/x.py", "tool/.venv/y.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("print(1)\n", encoding="utf-8")
    assert [e["id"] for e in harvest.build(tmp_path)] == ["tool/run.py"]


def test_only_files_a_person_can_start_get_a_card():
    assert cards.runnable("a/src/main.rs") and cards.runnable("a/src/bin/x.rs") and cards.runnable("w/t.ps1")
    assert not cards.runnable("a/src/lib.rs") and not cards.runnable("x/y.h") and not cards.runnable("a/build.rs")
