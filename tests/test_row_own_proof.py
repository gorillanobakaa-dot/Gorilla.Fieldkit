"""A batch job sends one pull request and finds other rows finished on main: each of those closes on its own proof
(2026-12-22: 14 finished rows stayed open and were given out again)."""
import pytest

from fieldkit.lifecycle import slotfill

NOTE = ("Already on main: G1.1 (95365ebf2 carries PR 2018), G1.2 c4fceb8c2, G1.3-5 PR 2312. New PRs: 2363 files. "
        "G1.7 needs a week of logs. P132: pinned on main; guard test PR 2354. "
        "ROWS: G1.1=done G1.2=done G1.3=done G1.4=done G1.6=done G1.7=blocked:week P132=done")


@pytest.mark.parametrize("row,proof", [("G1.1", "95365ebf2"), ("G1.2", "c4fceb8c2"), ("G1.3", "/2312"), ("G1.4", "/2312"),
                                       ("P132", "/2354"),
                                       ("G1.5", ""),      # named in the text, no word in ROWS
                                       ("G1.6", ""),      # called done, no proof of its own
                                       ("G1.7", "")])     # blocked
def test_only_the_rows_own_part_of_the_note_proves_it(row, proof):
    assert slotfill.row_evidence(NOTE, row) == proof.replace("/", "PR ")


def test_a_note_about_one_row_goes_the_old_way():
    assert slotfill.row_evidence("G1.1 c4fceb8c2. ROWS: G1.1=done", "G1.1") == ""


def test_the_rows_found_done_are_closed_and_the_others_stay_open(tmp_path):
    folder = tmp_path / "docs" / "plan" / "rows"
    folder.mkdir(parents=True)
    rows = ("G1.1", "G1.2", "G1.6", "G1.7")
    for r in rows:
        (folder / f"{r}.md").write_text("---\nstate: OPEN\nplan: a\n---\nText.\n", encoding="utf-8")
    shipped = {}

    class P:
        repo = str(tmp_path)

        def plan_files(self):
            return "", ""

        def pr_merged(self, n):
            return {"merged": True, "sha": "abcdef1234", "text": "files: 12 cards"}

        def ship_flips(self, files, names):
            shipped.update(files)
            return True, "pr"

    st = {"rows": {r: {"job": "J1"} for r in rows}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/2363", "note": NOTE}}, "now": 1}
    slotfill.rule_plan_flip(P(), {}, st, ctx)
    assert sorted(shipped) == ["docs/plan/rows/G1.1.md", "docs/plan/rows/G1.2.md"]
    assert "state: DONE: verified already on main (c4fceb8c2) by job J1" in shipped["docs/plan/rows/G1.2.md"]
    assert not st["rows"]["G1.6"].get("closed") and not st["rows"]["G1.7"].get("closed")
