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

    def keep_approved(self, n, answer="", needs_terminal=False, not_run=""):
        self.log.append(("keep", n))


def _apply(monkeypatch, cmd, rc, tail):
    from fieldkit import review
    ib = _FakeIb()
    monkeypatch.setattr(review, "_inbox", lambda: ib)
    monkeypatch.setattr(review, "left_to_owner", lambda raw: "")
    monkeypatch.setattr(v, "dry_problem", lambda e, said=False: "")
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


def test_interactive_verb_gets_yes_and_lint_says_so():
    c = "fieldkit ship doctor --slug a/b --loosen"
    assert "--yes" in v.prompt_problem(c) and v.prompt_problem(c + " --yes") == ""
    assert v.with_yes(c).endswith("--yes") and v.with_yes("fieldkit status") == "fieldkit status"


def test_approve_all_asks_once_one_summary(monkeypatch):
    from fieldkit import review
    ib = _FakeIb()
    monkeypatch.setattr(review, "_inbox", lambda: ib)
    monkeypatch.setattr(review, "left_to_owner", lambda raw: "")
    monkeypatch.setattr(v, "dry_problem", lambda e, said=False: "")
    monkeypatch.setattr(review, "run_approved",
                        lambda raw, say=print, run=None: {"status": "ran", "rc": raw["n"] % 2, "ran": True, "tail": "x"})
    es = [{"type": "inbox", "ref": f"#{i}", "words": False, "raw": {"n": i, "command": "c"}} for i in range(60)]
    said = []
    review.apply(es, "a", "", say=said.append)
    assert sum("SUMMARY" in x for x in said) == 1 and "30 done, 30 still open" in said[-1]
    assert not any("Apply?" in x or "[y/N]" in x for x in said)


def test_loosen_yes_needs_the_token(monkeypatch, tmp_path):
    from fieldkit.method import shipdoctor
    monkeypatch.delenv("FK_REVIEW_APPROVED", raising=False)
    assert shipdoctor.review_approved() is False


def test_a_yes_runs_though_main_moved_elsewhere_and_waits_when_the_answer_code_is_old(tmp_path, monkeypatch):
    """2026-12-24: the owner's yes ran nothing and left the list, because main was a few unrelated commits ahead."""
    import subprocess

    from fieldkit import review
    from fieldkit.autopilot import inbox
    from fieldkit.core import installed

    from inbox_labels import LABELS
    repo = tmp_path / "copy"
    (repo / "fieldkit").mkdir(parents=True)

    def git(*a):
        subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)

    def moved(name):
        (repo / name).write_text(name + str(len(ran)), encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", name)
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        git("reset", "-q", "--hard", "HEAD~1")
    ran = []
    git("init", "-q")
    (repo / "a").write_text("a", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "a")
    monkeypatch.setattr(review, "ROOT", repo)
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    monkeypatch.setattr(installed, "running_behind", lambda *a, **k: "WARNING: this fieldkit runs OLD code")

    def answer():
        e = next(x for x in review.entries(tmp_path) if x["type"] == "inbox")
        said = []
        review.apply([e], "a", "", tmp_path, say=said.append,
                     run=lambda c, **k: ran.append(c) or subprocess.CompletedProcess(c, 0, "", ""))
        return said
    inbox.add("Sync it", "why", "fieldkit sync", kind="hardline", explain=LABELS)
    (repo / "fieldkit" / "x").write_text("x", encoding="utf-8")
    moved("fieldkit/review.py")
    said = answer()
    assert not ran and "NOT run" in said[0] and "OLD code" in said[0]
    assert not inbox.items("open")[0].get("approved")            # it still waits for the owner, in sight
    moved("other.txt")
    answer()
    assert ran and inbox.items("done")[0]["approved"] is True
