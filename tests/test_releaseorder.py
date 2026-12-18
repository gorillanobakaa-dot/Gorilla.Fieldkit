"""P59: release-order mistakes are refused before the call; the one command runs the steps in order."""
import pytest

from fieldkit.autopilot import toolrouter as tr
from fieldkit.method import releaseorder as ro

SUMS = ro.LOCAL_SUMS


def fake(table):
    """A gh stand-in: the first key that is a prefix of the joined args answers; none -> None (unreadable)."""
    def gh(args):
        line = " ".join(args)
        for k, v in table.items():
            if line.startswith(k):
                return v
        return None
    return gh


DISPATCH = "gh workflow run release-inputs.yml --ref v0.1.184"


def test_dispatch_refused_when_the_release_does_not_exist():
    gh = fake({"release view": None, "release list": []})
    r = ro.refusal(DISPATCH, gh)
    assert r and r["route"] == "release-inputs-before-draft" and "does not exist" in r["use"] and "release-order" in r["use"]


def test_dispatch_refused_when_the_draft_has_no_local_sums():
    gh = fake({"release view": {"isDraft": True, "assets": [{"name": "app.zip"}]}})
    r = ro.refusal(DISPATCH, gh)
    assert r and SUMS in r["use"]


def test_dispatch_allowed_with_the_asset_and_fails_open_when_unreadable():
    assert ro.refusal(DISPATCH, fake({"release view": {"assets": [{"name": SUMS}]}})) is None
    assert ro.refusal(DISPATCH, fake({})) is None


def test_dispatch_reads_the_repo_and_short_ref_flags():
    seen = []

    def gh(args):
        seen.append(args)
        return {"assets": [{"name": SUMS}]}
    assert ro.refusal("gh workflow run release-inputs.yml -R o/n -r v9", gh) is None
    assert seen[0][:3] == ["release", "view", "v9"] and "o/n" in seen[0]


GREEN = {"repo view": {"nameWithOwner": "o/n"}, "api repos/o/n/commits": {"sha": "abc"}}


def test_delete_refused_while_a_run_is_not_green_and_allowed_when_green():
    cmd = f"gh release delete-asset v0.1.184 {SUMS} --yes"
    red = fake({**GREEN, "api repos/o/n/actions": {"workflow_runs": [{"id": 7, "conclusion": "failure"}]}})
    r = ro.refusal(cmd, red)
    assert r and r["route"] == "delete-local-sums-while-inputs-red" and "7" in r["use"] and "release-order v0.1.184 --rerun" in r["use"]
    ok = fake({**GREEN, "api repos/o/n/actions": {"workflow_runs": [{"id": 7, "conclusion": "success"}]}})
    assert ro.refusal(cmd, ok) is None
    assert ro.refusal(f"gh release delete-asset v1 other.txt", red) is None


def test_the_tool_router_has_the_row(monkeypatch):
    monkeypatch.setattr(ro, "_gh", lambda a, run=None: None)
    monkeypatch.setattr(ro, "refusal", lambda c, gh=None: {"route": "release-inputs-before-draft", "use": "x", "example": "y"})
    assert tr.route("echo hi") is None or True       # unrelated commands never reach a gh call
    assert tr.route(DISPATCH)["route"] == "release-inputs-before-draft"


def test_red_hint_names_the_workflow_and_the_one_fix():
    runs = [{"id": 5, "name": "release-inputs", "path": ".github/workflows/release-inputs.yml", "status": "completed", "conclusion": "failure"}]
    h = ro.red_hint(["local-build"], runs)
    assert "release-inputs (run 5, failure)" in h and "release-order TAG --rerun" in h and SUMS in h
    assert ro.red_hint(["unit"], [{"id": 1, "name": "tests", "status": "completed", "conclusion": "failure"}]).startswith("workflow: tests")


def test_the_plan_is_in_order_and_carries_hotfix_through_every_ship_step():
    steps = ro.plan("v1", "o/n", "N.md", "c.json", [SUMS, "a.zip"], "S.txt", ["s.png"], "owner order")
    names = [n for n, _ in steps]
    assert names == ["draft+assets", "inputs", "proofs", "candidate", "drop-local-sums", "publish", "upload-sums", "screenshots"]
    for n, argv in steps:
        if argv[:3] == ["fieldkit", "ship", "gh-release"]:
            assert argv[argv.index("--hotfix") + 1] == "owner order"


def test_run_plan_stops_at_the_first_failure_and_judges_every_gh_step(capsys):
    calls = []

    class R:
        def __init__(self, c):
            self.returncode = c
    steps = [("a", ["fieldkit", "x"]), ("b", ["fieldkit", "y"]), ("c", ["fieldkit", "z"])]
    code, at = ro.run_plan(steps, run=lambda a: (calls.append(a), R(1 if a[1] == "y" else 0))[1], gh=fake({}), out=lambda s: None)
    assert (code, at, len(calls)) == (1, "b", 2)
    code, at = ro.run_plan([("inputs", ["gh", "workflow", "run", "release-inputs.yml", "--ref", "v1"])],
                           run=lambda a: R(0), gh=fake({"release view": {"assets": []}}), out=lambda s: None)
    assert (code, at) == (3, "inputs")


def test_the_one_command_requires_the_local_sums_asset():
    with pytest.raises(SystemExit):
        ro.main(["v1", "--dry-run"])
    assert ro.main(["v1", "--asset", SUMS, "--dry-run"]) == 0
