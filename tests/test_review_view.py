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
    assert len(out) <= v.SCREEN_LINES + 2 and "fk review --project" in out[-1] and "P0 50" in out[0]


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
