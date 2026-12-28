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

        def on_main(self, commit="", paths=()):
            return "yes"

        def ship_flips(self, files, names):
            shipped.update(files)
            return True, "pr"

    st = {"rows": {r: {"job": "J1"} for r in rows}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/2363", "note": NOTE}}, "now": 1}
    slotfill.rule_plan_flip(P(), {}, st, ctx)
    assert sorted(shipped) == ["docs/plan/rows/G1.1.md", "docs/plan/rows/G1.2.md"]
    assert "state: DONE: verified already on main (c4fceb8c2) by job J1" in shipped["docs/plan/rows/G1.2.md"]
    assert not st["rows"]["G1.6"].get("closed") and not st["rows"]["G1.7"].get("closed")


# --- G17.78: the proof a job names is asked of main before the row is closed on it ---------------------------------

def _flip(tmp_path, says, asked=None, woken=None, prs=None):
    """One row G1.2 whose job names commit c4fceb8c2; main answers `says`. -> (shipped files, state, acts)."""
    folder = tmp_path / "docs" / "plan" / "rows"
    folder.mkdir(parents=True, exist_ok=True)
    for r in ("G1.1", "G1.2"):
        (folder / f"{r}.md").write_text("---\nstate: OPEN\nplan: a\n---\nText.\n", encoding="utf-8")
    shipped = {}

    class P:
        repo = str(tmp_path)

        def plan_files(self):
            return "", ""

        def pr_merged(self, n):
            return (prs or {}).get(n, {"merged": False, "state": "OPEN", "sha": "", "text": ""})

        def on_main(self, commit="", paths=()):
            if asked is not None:
                asked.append(commit or tuple(paths))
            return says

        def wake_zero(self, text):
            if woken is not None:
                woken.append(text)

        def ship_flips(self, files, names):
            shipped.update(files)
            return True, "pr"

    st = {"rows": {"G1.2": {"job": "J1"}, "G1.1": {"job": "J1", "closed": 1}}}
    note = "Already on main: G1.2 c4fceb8c2, G1.1 PR 2018. ROWS: G1.1=done G1.2=done"
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/2363", "note": note}}, "now": 1}
    acts = slotfill.rule_plan_flip(P(), {}, st, ctx)
    acts += slotfill.rule_plan_flip(P(), {}, st, ctx)          # the next round
    return shipped, st, acts


def test_a_named_commit_that_main_does_not_have_closes_nothing_and_is_asked_once(tmp_path):
    asked = []
    shipped, st, acts = _flip(tmp_path, "no", asked)
    assert shipped == {} and not st["rows"]["G1.2"].get("closed")
    assert asked == ["c4fceb8c2"], "the next round does not ask again"
    assert sum("c4fceb8c2 is not on main" in str(a) for a in acts) == 1


def test_main_that_cannot_be_asked_now_writes_nothing_and_is_asked_again(tmp_path):
    asked = []
    shipped, st, _ = _flip(tmp_path, "later", asked)
    assert shipped == {} and st["rows"]["G1.2"] == {"job": "J1"} and asked == ["c4fceb8c2", "c4fceb8c2"]


def test_a_commit_of_another_project_is_closed_as_not_checked_and_zero_is_told(tmp_path):
    woken = []
    shipped, st, _ = _flip(tmp_path, "elsewhere", woken=woken)
    text = shipped["docs/plan/rows/G1.2.md"]
    assert "state: DONE: named by job J1 (c4fceb8c2), NOT checked: this project does not have commit c4fceb8c2" in text
    assert "verified" not in text and st["rows"]["G1.2"]["closed"] and len(woken) == 1 and "G1.2" in woken[0]


class _Asks:
    def __init__(self, pr=None, main="yes"):
        self.pr, self.main, self.asked = pr, main, []

    def pr_merged(self, n):
        self.asked.append(n)
        return self.pr or {}

    def on_main(self, commit="", paths=()):
        self.asked.append(commit or list(paths))
        return self.main


@pytest.mark.parametrize("pr,answer", [({"merged": True, "state": "MERGED"}, "yes"), ({"merged": False, "state": "OPEN"}, "no"),
                                       ({"merged": False, "state": "CLOSED"}, "no"), ({}, "later"),
                                       ({"merged": False, "sha": ""}, "later")])
def test_a_named_pull_request_counts_only_when_it_is_merged(pr, answer):
    p = _Asks(pr)
    assert slotfill.evidence_holds(p, "PR 2312")[0] == answer and p.asked == [2312]
    assert slotfill.evidence_holds(_Asks(pr), "https://github.com/o/r/pull/2312")[0] == answer


def test_what_is_asked_of_main_is_what_the_note_names():
    p = _Asks()
    assert slotfill.evidence_holds(p, "merge commit abcdef1234")[0] == "yes"
    assert slotfill.evidence_holds(p, "fieldkit/x.py and tests/test_x.py tests")[0] == "yes"
    assert p.asked == ["abcdef1234", ["fieldkit/x.py", "tests/test_x.py"]]
    assert slotfill.evidence_holds(_Asks(main="no"), "fieldkit/x.py with its test") == ("no", "main does not have fieldkit/x.py")
    assert slotfill.evidence_holds(_Asks(main="elsewhere"), "2147749088")[0] == "no", "a plain number is no commit"
    assert slotfill.evidence_holds(_Asks(main="elsewhere"), "c4fceb8c2")[0] == "elsewhere"
    assert slotfill.evidence_holds(object(), "c4fceb8c2")[0] == "later", "a keeper that cannot ask never says yes"
    assert slotfill.evidence_holds(_Asks(), "nothing named")[0] == "no"


def _git(cwd, *a):
    import subprocess
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=job", *a], cwd=str(cwd),
                       check=True, capture_output=True, text=True)
    return r.stdout.strip()


def test_on_main_asks_the_real_git(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "x.py").write_text("a = 1\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "on main")
    assert slotfill.on_main(tmp_path, commit="abcdef1234") == "later", "no origin/main yet: nothing can be asked"
    merged = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", merged)
    (tmp_path / "fieldkit" / "y.py").write_text("b = 2\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "not merged")
    side = _git(tmp_path, "rev-parse", "HEAD")
    assert slotfill.on_main(tmp_path, commit=merged[:9]) == "yes"
    assert slotfill.on_main(tmp_path, commit=side[:9]) == "no"
    assert slotfill.on_main(tmp_path, commit="0123456789abcdef0123456789abcdef01234567") == "elsewhere"
    assert slotfill.on_main(tmp_path, paths=["fieldkit/x.py"]) == "yes"
    assert slotfill.on_main(tmp_path, paths=["x.py", "fieldkit"]) == "yes", "a bare file name, and a folder"
    assert slotfill.on_main(tmp_path, paths=["fieldkit/x.py", "fieldkit/y.py"]) == "no", "y.py is only on the side branch"
    assert slotfill.on_main(tmp_path, paths=["tests/test_x.py."]) == "no"


# --- G17.113: a row whose every finding has its verdict closes by itself -------------------------------------------

@pytest.mark.parametrize("said,whole", [
    (["repaired in a74f42239"], True), (["untrue: gone", "repaired"], True), (["repaired", "not judged yet"], False),
    (["partly. Stage 1 done"], False), (["Needs a decision: keep it?"], False), ([""], False), ([], False)])
def test_a_row_is_judged_when_no_finding_waits(said, whole):
    text = "---\nstate: OPEN\nplan: a\n---\nText.\n" + "".join(f"\n## F\n\nVerdict: {v}\n" for v in said)
    assert slotfill.row_of_text("G1.1", text)["judged"] is whole


def test_the_keeper_closes_the_judged_rows_and_sends_none_twice(tmp_path):
    """2026-12-24: twelve rows had every verdict written, stood OPEN and were given to new jobs."""
    folder = tmp_path / "docs" / "plan" / "rows"
    folder.mkdir(parents=True)
    for row, state, said in (("G1.1", "OPEN", "untrue: gone"), ("G1.2", "OPEN", "not judged yet"),
                             ("G1.3", "'PARTLY: the owner looks'", "repaired"), ("G1.4", "OPEN", "repaired")):
        (folder / f"{row}.md").write_text(f"---\nstate: {state}\nplan: a\n---\nText.\n\nVerdict: {said}\n", encoding="utf-8")
    shipped = {}

    class P:
        repo = str(tmp_path)

        def plan_rows(self):
            return slotfill.file_rows(folder)

        def row_requests(self):
            return {"G1.4": 7}                              # sent in the last pass, not merged yet

        def ship_flips(self, files, names):
            shipped.update(files)
            return True, "pr"

    acts = slotfill.rule_plan_flip(P(), {}, {"rows": {}}, {"led": {}, "now": 1})
    assert sorted(shipped) == ["docs/plan/rows/G1.1.md"] and "every finding below has its verdict" in shipped["docs/plan/rows/G1.1.md"]
    assert [a["key"] for a in acts] == ["row:G1.1", "ship:G1.1"]


# --- G19.486: a job of several rows, one pull request each: each row is decided by its own ---------------------------

def test_g19_486_a_row_is_ticked_by_its_own_pull_request_not_by_the_jobs_last_one(tmp_path):
    """2026-12-28: G19.317's pull request merged at 22:09; the job's pr field named 3637, open; the row waited 3 hours."""
    folder = tmp_path / "docs" / "plan" / "rows"
    folder.mkdir(parents=True)
    for r in ("G1.1", "G1.2"):
        (folder / f"{r}.md").write_text("---\nstate: OPEN\nplan: a\n---\nText.\n", encoding="utf-8")
    asked = []

    class P:
        repo = str(tmp_path)

        def plan_files(self):
            return "", ""

        def pr_merged(self, n):
            asked.append(n)
            return {101: {"merged": True, "state": "MERGED", "sha": "abcdef1234", "text": "G1.1: the first step"}}.get(
                n, {"merged": False, "state": "OPEN", "sha": "", "text": "G1.2"})

        def ship_flips(self, files, names):
            return True, "pr"

    st = {"rows": {r: {"job": "J1"} for r in ("G1.1", "G1.2")}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/102",
                          "note": "ROWS: G1.1=partly:101 G1.2=done:102"}}, "now": 1}
    out = slotfill.rule_plan_flip(P(), {}, st, ctx)
    assert st["rows"]["G1.1"]["job"] == "", "its own pull request is merged: the row is work again"
    assert any("G1.1" in a["what"] and "PR 101" in a["what"] for a in out), out
    assert st["rows"]["G1.2"]["job"] == "J1", "the other row still waits on its own, open one"
    assert slotfill.flip_request({"status": "done", "pr": "x/pull/102", "note": "ROWS: G1.1=blocked:why G1.2=done"}, "G1.2") == 102


def test_g19_132_a_closed_unmerged_request_is_asked_once_not_every_round():
    asked = []

    class P:
        repo = "."

        def plan_files(self):
            return "", ""

        def pr_merged(self, n):
            asked.append(n)
            return {"merged": False, "state": "CLOSED", "sha": "", "text": ""}

    st = {"rows": {"G1.1": {"job": "J1"}}}
    ctx = {"led": {"J1": {"status": "done", "pr": "https://github.com/o/r/pull/2665", "note": "ROWS: G1.1=done:2665"}}, "now": 1}
    for _ in range(3):
        slotfill.rule_plan_flip(P(), {}, st, ctx)
    assert len(asked) == 1
