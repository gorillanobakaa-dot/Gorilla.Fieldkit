"""G15.50: one labelled line per item, project grouping at scale, the impact page, the dry check."""
from fieldkit import review_view as v


def E(i, project="Fieldkit", kind="inbox", **raw):
    return {"type": kind, "ref": f"#{i}", "title": f"title {i}", "command": raw.pop("cmd", ""), "words": False,
            "raw": {"project": project, "added": "2026-12-18 10:00:00", **raw}}


def test_row_has_kind_project_date():
    r = v.row(E(1))
    assert r.split()[0] == "JOB" and "Fieldkit" in r and "2026-12-18" in r


def test_idea_says_parked_with_date():
    assert "parked 2026-12-18" in v.row(E(2, kind="idea"))


def test_decide_kind():
    assert v.kind_of(E(3, options=[{"key": "1"}])) == "DECIDE"


def test_overview_fits_screen_at_scale():
    es = [E(i, project=f"P{i % 20}", kind="idea" if i % 3 == 0 else "inbox") for i in range(1000)]
    out = v.overview(es)
    assert len(out) <= v.SCREEN_LINES + 4
    assert any("fk review --project" in x for x in out) and "P0 50" in out[0]


def test_filter_by_project_and_kind():
    es = [E(1, "A"), E(2, "B"), E(3, "A", kind="idea")]
    out = v.overview(es, project="a", kind="idea")
    assert any("title 3" in x for x in out) and not any("title 1" in x for x in out)


def test_jobs_before_ideas():
    assert v.kind_of(v.select([E(1, kind="idea"), E(2)])[0]) == "JOB"


def test_impact_page_headings_filled():
    t = "\n".join(v.impact_page(E(4, cmd="fieldkit x")))
    for h in ("What happens when you press yes", "What gets added", "Merging speed", "Other projects", "Good", "Bad",
              "If you say no", "Can it be undone", "NOT measured"):
        assert h in t


def test_dry_check_fails_missing_patch(tmp_path):
    assert "missing" in v.dry_problem(E(5, cmd=f"git apply {tmp_path / 'no.patch'}"))
    assert v.dry_problem(E(6, cmd="fieldkit status")) == ""


def test_idea_command_refused():
    assert v.dry_problem(E(7, kind="idea", cmd="rm x"))


def test_layout_three_regions_and_states():
    from fieldkit.ui import layout
    out = layout.screen("T", {"project": "A"}, ["a", "b"], "2 shown", focus=1, marked=(0,))
    assert out[0] == "T" and out[1] == "Filter: project=A" and out[2].startswith("  [x]") and out[3].startswith("> [ ]")
    assert "Next:" in layout.screen("T", {}, [], "s")[-3] or any("Next:" in x for x in layout.screen("T", {}, [], "s"))
    assert "too small" in layout.screen("T", {}, ["a"], "s", width=10)[0]
    assert len(layout.keymap()) == len(layout.KEYS) + 1


def test_agent_parity_json_without_terminal():
    import json
    es = [E(1, "A"), E(2, "B", kind="idea")]
    rows = v.as_json(es)
    assert json.dumps(rows) and {r["kind"] for r in rows} == {"JOB", "IDEA"} and rows[0]["show"].startswith("fk review --show")


class _FakeIb:
    def __init__(self):
        self.log = []

    def option_answer(self, raw, words):
        return ""

    def done(self, n, note="", approved=None, answer="", exit_code=0):
        self.log.append(("done", n))

    def keep_approved(self, n, answer=""):
        self.log.append(("keep", n))


def _apply(monkeypatch, cmd, rc, tail):
    from fieldkit import review
    ib = _FakeIb()
    monkeypatch.setattr(review, "_inbox", lambda: ib)
    monkeypatch.setattr(review, "left_to_owner", lambda raw: "")
    monkeypatch.setattr(v, "dry_problem", lambda e: "")
    monkeypatch.setattr(review, "run_approved",
                        lambda raw, say=print, run=None: {"status": "ran", "rc": rc, "ran": True, "tail": tail})
    said = []
    e = {"type": "inbox", "ref": "#9", "words": False, "raw": {"n": 9, "command": cmd}}
    review.apply([e], "a", "", say=said.append)
    return ib.log, "\n".join(said)


def test_failed_approved_command_stays_open(monkeypatch):
    log, said = _apply(monkeypatch, "fieldkit x", 1, "boom")
    assert log == [("keep", 9)] and "still open: it failed" in said


def test_command_that_asks_is_copy_this(monkeypatch):
    log, said = _apply(monkeypatch, "fieldkit ship doctor", 1, "Apply? [y/N]: EOFError")
    assert log == [("keep", 9)] and "COPY THIS" in said


def test_ok_command_closes(monkeypatch):
    log, _ = _apply(monkeypatch, "fieldkit x", 0, "")
    assert log == [("done", 9)]
