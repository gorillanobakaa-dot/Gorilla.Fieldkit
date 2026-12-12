"""P53 stage G, router rows: G3.5 (Explore on Haiku), G3.6 (go build / go test), G3.7 (PowerShell .Hash), G3.9 (direct
pfind / size find), G8.11 (ci-wait takes a run id)."""
import pytest

from fieldkit.autopilot import say
from fieldkit.autopilot import toolrouter as tr
from fieldkit.method import train


@pytest.fixture(autouse=True)
def _no_local_tests_switch(monkeypatch):
    monkeypatch.delenv(tr.LOCAL_TESTS_ENV, raising=False)


# -- G3.5
def _spawn(**ti):
    return {"tool_name": "Agent", "session_id": "g35", "tool_input": dict({"prompt": "find the parser"}, **ti)}


@pytest.mark.parametrize("model", [None, "sonnet", "opus"])
def test_an_explore_spawn_is_moved_to_haiku_instead_of_refused(model, monkeypatch):
    monkeypatch.setattr(tr, "_mode_spawn", lambda call: None)
    ti = {"subagent_type": "Explore", **({"model": model} if model else {})}
    out = tr.verdict(_spawn(**ti))["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow"
    assert out["updatedInput"]["model"] == "haiku" and out["updatedInput"]["effort"] == "low"
    assert out["updatedInput"]["prompt"] == "find the parser"


def test_the_session_mode_still_judges_the_rewritten_spawn(monkeypatch):
    seen = []
    monkeypatch.setattr(tr, "_mode_spawn", lambda call: seen.append(call["tool_input"]["model"]) or tr._deny("used up"))
    out = tr.verdict(_spawn(subagent_type="Explore"))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and seen == ["haiku"]


def test_other_spawns_and_other_agents_are_not_rewritten():
    assert tr.explore_on_haiku(_spawn(subagent_type="general-purpose", model="sonnet")) is None
    assert tr.explore_on_haiku(_spawn(subagent_type="Explore", model="haiku")) is None
    out = tr.verdict(_spawn(subagent_type="Explore"), spawn_rewrite=False)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"


# -- G3.6
@pytest.mark.parametrize("cmd", ["go build ./cmd/opencode", "cd x && go install ./...",
                                 "python -m fieldkit guard -- go build ./...", "bash -c 'go build .'"])
def test_a_hand_run_go_build_is_refused_with_emerge(cmd):
    r = tr.route(cmd)
    assert r["route"] == "go-build-by-hand"
    assert tr.message(r, cmd).splitlines()[1].strip() == "python -m fieldkit emerge list"
    assert tr.rewrite(cmd) is None                          # guarding it does not make it a recipe build


@pytest.mark.parametrize("cmd", ["grep -n 'go build' notes.md", "echo 'go install is refused'", "go version",
                                 "python -m fieldkit emerge run gorilla-opencode"])
def test_talk_about_go_build_is_not_a_build(cmd):
    r = tr.route(cmd)
    assert not r or r["route"] != "go-build-by-hand", r


def test_a_go_test_refusal_names_ci_wait():
    said = tr.message(tr.route("go test ./..."), "go test ./...")
    assert "ship push --auto" in said and "ship ci-wait" in said
    assert "ci-wait" not in tr.message(tr.route("cargo test"), "cargo test")


# -- G3.7: the string the trial failed on is a plain read: neither refused nor rewritten into `size hash`
@pytest.mark.parametrize("cmd", [
    "(Get-FileHash .\\gorilla-opencode.exe -Algorithm SHA256).Hash",
    "(Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\\x y\\a.exe').Hash.ToLower()",
])
def test_a_powershell_hash_expression_is_left_alone(cmd):
    assert tr.verdict({"tool_name": "PowerShell", "tool_input": {"command": cmd}}) is None
    assert say.exact_command("hash-by-hand", cmd, "") is None


# -- G3.9
def test_a_refused_search_names_the_direct_tool():
    assert say.search_command("grep -rn TODO src/net") == "pfind --content -- TODO src/net"
    assert say.search_command('grep -rn --include="*.rs" main crates') == "pfind --content --ext rs -- main crates"
    assert say.search_command("ls -R") == "fieldkit size find --paths ."
    assert "python -m" not in tr.PFIND_ROUTE["example"] and "agent run" not in say.DO["text-search-in-tree"]


# -- G8.11
class _Gh:
    slug = "o/r"

    def __init__(self, pulls):
        self.pulls, self.asked = pulls, []

    def _json(self, *args):
        self.asked.append(args[1])
        return {"head_sha": "abc"} if "/actions/runs/" in args[1] else self.pulls


def test_a_run_id_is_turned_into_its_pull_request():
    gh = _Gh([{"number": 7, "state": "closed"}, {"number": 5, "state": "open"}])
    assert train.pr_of_run(gh, 18123456789) == 5
    assert gh.asked == ["repos/o/r/actions/runs/18123456789", "repos/o/r/commits/abc/pulls"]


def test_a_run_of_no_pull_request_says_so():
    with pytest.raises(RuntimeError, match="no pull request"):
        train.pr_of_run(_Gh([]), 18123456789)


def test_a_hand_watched_run_gets_the_ci_wait_command():
    assert say.exact_command("ci-wait-by-hand", "gh run watch 18123456789", "") == \
        "python -m fieldkit ship ci-wait 18123456789"
