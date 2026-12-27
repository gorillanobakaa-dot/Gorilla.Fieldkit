"""Gorilla.Analytics (I-57): the rules, the paced client, the watermark and the hand-off. No network: GitHub is faked."""
import hashlib
import time
import io
import json
import os
import urllib.error
from pathlib import Path

import pytest

from fieldkit.analytics import classify, collect, engine_py, handoff
from fieldkit.analytics.ghclient import Client, Paused, ReadOnly

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "rust" / "gorilla-analytics" / "tests" / "golden.jsonl"


def golden():
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("case", golden(), ids=lambda c: c["kind"])
def test_python_rules_give_the_golden_answers(case):
    i = case["in"]
    v = engine_py.classify(i["excerpt"], i["annotations"], i["failed_steps"], i["job_name"])
    assert (v["kind"], v["norm"], v["tests"]) == (case["kind"], case["norm"], case["tests"])
    assert v["key"] == case["key"]            # written down, not worked out again with the formula under test


def test_golden_covers_every_kind_but_cargo_and_pytest_e():
    kinds = {c["kind"] for c in golden()}
    assert kinds >= set(engine_py.KINDS) - {"cargo-fail", "pytest-e"}


def test_fnv1a_is_the_published_constant():
    assert engine_py.fnv1a("") == 0xcbf29ce484222325
    assert engine_py.fnv1a("a") == 0xaf63dc4c8601ec8c


def test_numbers_paths_and_hashes_do_not_split_a_cluster():
    a = engine_py.classify("##[error]timeout after 30s at /srv/work/x/a.py 3f9a2b1c0d", [], [], "")
    b = engine_py.classify("##[error]timeout after 45s at D:\\a\\x\\a.py 77aa00bb11", [], [], "")
    assert a["key"] == b["key"]
    assert a["norm"] == "timeout after #s at <abs>/a.py <h>"


def test_a_pure_number_is_not_a_hash():
    assert engine_py.normalize("ID 4821993") == "ID #"


def test_bare_error_prefix_is_generic_not_an_exception():
    assert engine_py.kind_of("Error: boom")[0] == engine_py.KINDS.index("generic")
    assert engine_py.kind_of("ValueError: boom")[0] == engine_py.KINDS.index("exception")


def test_best_kind_wins_and_generic_exit_code_falls_back_to_the_step():
    v = engine_py.classify("Error: x\nFAILED tests/t.py::test_a - E\n", [], [], "")
    assert v["kind"] == "pytest-failed"
    v = engine_py.classify("##[error]Process completed with exit code 1.", ["Process completed with exit code 1."],
                           ["Run tests"], "j")
    assert v["line"] == "step failed: Run tests"


def _jobs(n=60):
    return [json.dumps({"repo": f"o/r{i % 3}", "run_id": i, "job_id": 1000 + i, "created": f"2026-12-{1 + i % 28:02d}",
                        "excerpt": f"FAILED tests/t.py::test_{'abcdefg'[i % 7]} - E", "failed_steps": ["s"]})
            for i in range(n)] + ["not json"]


def test_clusters_cross_repositories_and_keep_three_earliest_samples():
    clusters, jobs, bad = engine_py.run(_jobs())
    assert bad == 1 and len(jobs) == 60 and len(clusters) == 7
    c = clusters[0]
    assert set(c["repos"]) == {"o/r0", "o/r1", "o/r2"}
    created = [s["created"] for s in c["samples"]]
    assert len(created) == 3 and created == sorted(created)


def test_lines_match_rust_str_lines():
    assert engine_py._lines("a\r\nb\n") == ["a", "b"]
    assert engine_py._lines("a\nb\r") == ["a", "b\r"]


# -- the client -------------------------------------------------------------------------------------------------------

class FakeResp:
    def __init__(self, status, body=b"", headers=None):
        self.status, self._body, self.headers = status, body, headers or {}

    def read(self):
        return self._body

    def __iter__(self):
        return iter(io.BytesIO(self._body))


def opener(answers, seen):
    def _open(req, timeout=60, follow=True):
        seen.append(req)
        status, body, headers = answers.pop(0)
        if status >= 400 or (status in (301, 302) and not follow):
            if status in (301, 302):
                raise urllib.error.HTTPError(req.full_url, status, "redirect", headers, io.BytesIO(b""))
            raise urllib.error.HTTPError(req.full_url, status, "err", headers, io.BytesIO(body))
        return FakeResp(status, body, headers)
    return _open


def client(tmp_path, answers, seen, **kw):
    return Client(token="t0ken", cache=tmp_path, opener=opener(answers, seen), sleep=lambda s: None, min_interval=0,
                  **kw)


def test_etag_304_returns_the_stored_body_and_costs_nothing(tmp_path):
    seen = []
    rl = {"X-RateLimit-Remaining": "4000", "X-RateLimit-Reset": "9999999999"}
    c = client(tmp_path, [(200, b'{"a": 1}', {"ETag": '"x1"', **rl}), (304, b"", rl)], seen)
    assert c.get("repos/o/r")[1] == {"a": 1}
    assert c.get("repos/o/r")[1] == {"a": 1}
    assert seen[1].get_header("If-none-match") == '"x1"'
    assert (c.calls, c.free) == (1, 1)


def test_an_answer_nobody_asks_for_is_forgotten_and_one_still_asked_for_stays(tmp_path):
    rl = {"X-RateLimit-Remaining": "4000", "X-RateLimit-Reset": "9999999999"}
    now = [time.time()]
    new = (200, b'{"a": 1}', {"ETag": '"x1"', **rl})
    c = client(tmp_path, [new, new, (304, b"", rl), new, new], [], clock=lambda: now[0])
    c.get("kept")
    c.get("left")
    kept, left = (tmp_path / "http" / (hashlib.sha1(f"https://api.github.com/{n}".encode()).hexdigest() + ".json")
                  for n in ("kept", "left"))
    assert kept.exists() and left.exists()
    now[0] += 1.5 * 86400
    c.get("kept")                                             # not changed, but asked for again
    now[0] += 86400
    c.get("third")                                            # a day has passed: the old answers go
    assert kept.exists() and not left.exists()
    os.utime(kept, (1, 1))
    c.get("fourth")                                           # looked at once a day, not at every answer
    assert kept.exists()


def test_the_reserve_is_never_spent(tmp_path):
    seen = []
    c = client(tmp_path, [(200, b"{}", {"X-RateLimit-Remaining": "1400", "X-RateLimit-Reset": "9999999999"})], seen,
               reserve=1500)
    c.get("a")
    with pytest.raises(Paused) as e:
        c.get("b")
    assert e.value.reset == 9999999999 and len(seen) == 1


def test_another_process_reading_the_shared_limit_stops_too(tmp_path):
    (tmp_path / "ratelimit.json").write_text(json.dumps({"core": {"remaining": 10, "reset": 9999999999}}))
    with pytest.raises(Paused):
        client(tmp_path, [], []).get("a")


def test_budget_stops_the_round_until_the_reset(tmp_path):
    c = client(tmp_path, [(200, b"{}", {"X-RateLimit-Remaining": "4000", "X-RateLimit-Reset": "9999999999"})], [],
               budget=1)
    c.get("a")
    with pytest.raises(Paused) as e:
        c.get("b")
    assert e.value.reset == 9999999999          # --wait resumes in the next hour, not at once


def test_default_round_takes_a_fifth_of_the_hour():
    from fieldkit.analytics import ghclient
    assert ghclient.BUDGET <= 1000 and ghclient.RESERVE >= 2500


def test_retry_after_is_honoured(tmp_path):
    waits, seen = [], []
    c = Client(token="t", cache=tmp_path, opener=opener([(429, b"slow down", {"Retry-After": "7"}), (200, b"[]", {})],
                                                        seen), sleep=waits.append, min_interval=0)
    assert c.get("a")[0] == 200
    assert 7 in waits


def test_read_only(tmp_path):
    c = client(tmp_path, [], [])
    with pytest.raises(ReadOnly):
        c.graphql("mutation { deleteRef(input: {}) { clientMutationId } }")
    with pytest.raises(ReadOnly):
        c._send("https://api.github.com/repos/o/r/actions/runs/1", method="DELETE")
    with pytest.raises(ReadOnly):
        c.get("https://example.com/x")


def test_log_redirect_is_followed_without_the_token(tmp_path):
    seen = []
    c = client(tmp_path, [(302, b"", {"Location": "https://blob.example/log"}), (200, b"line1\r\nline2\n", {})], seen)
    assert list(c.log_lines("repos/o/r/actions/jobs/1/logs")) == ["line1", "line2"]
    assert seen[0].get_header("Authorization") == "Bearer t0ken"
    assert seen[1].get_header("Authorization") is None


# -- the watermark ----------------------------------------------------------------------------------------------------

class FakeGH:
    """A GitHub of failed runs; Paused after `stop_after` calls."""

    def __init__(self, ids, stop_after=None):
        self.ids, self.calls, self.stop_after = ids, 0, stop_after
        self.free = 0
        self.waited_s = 0.0

    def _tick(self):
        self.calls += 1
        if self.stop_after is not None and self.calls > self.stop_after:
            raise Paused("budget", 123)

    def get(self, path, params=None):
        self._tick()
        if path.endswith("/actions/runs"):
            if params["status"] != "failure" or params["page"] > 1:
                return 200, {"workflow_runs": []}, {}
            runs = [{"id": i, "node_id": f"N{i}", "name": "CI", "created_at": f"2026-12-0{i % 9 + 1}"}
                    for i in sorted(self.ids, reverse=True)]
            return 200, {"workflow_runs": runs}, {}
        return 404, None, {}

    def graphql(self, query, variables=None):
        self._tick()
        nodes = [{"databaseId": int(n[1:]), "checkSuite": {"checkRuns": {"nodes": [
            {"databaseId": 9000 + int(n[1:]), "name": "test", "conclusion": "FAILURE",
             "steps": {"nodes": [{"name": "pytest", "conclusion": "FAILURE"}]},
             "annotations": {"nodes": [{"message": f"FAILED tests/t.py::test_{n}", "annotationLevel": "FAILURE"}]}}]}}}
                 for n in variables["ids"]]
        return 200, {"data": {"nodes": nodes}}

    def log_lines(self, path):
        raise AssertionError("annotations named the test: no log is read")


def _raw_ids(root):
    p = root / "raw" / "o__r.jsonl"
    return [json.loads(x)["run_id"] for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def test_watermark_moves_only_when_the_queue_is_empty_and_no_run_is_skipped(tmp_path):
    gh = FakeGH(list(range(1, 26)), stop_after=3)        # 2 listings + 1 GraphQL batch, then paused
    r = collect.collect_repo(gh, "o/r", tmp_path)
    assert r["paused"] and r["watermark"] == 0 and r["left"] == 15
    assert not (tmp_path / "watermarks.json").exists()
    gh.stop_after = None
    r = collect.collect_repo(gh, "o/r", tmp_path)
    assert r["watermark"] == 25 and not r["paused"]
    assert _raw_ids(tmp_path) == list(range(1, 26))
    gh.ids.append(30)
    collect.collect_repo(gh, "o/r", tmp_path)
    assert _raw_ids(tmp_path) == list(range(1, 26)) + [30]   # only the fresh failure is read
    assert json.loads((tmp_path / "watermarks.json").read_text())["o/r"]["run_id"] == 30


def test_partial_graphql_batch_recovers_only_missing_runs_over_rest(tmp_path):
    class PartialGH(FakeGH):
        job_requests = []

        def graphql(self, query, variables=None):
            status, body = super().graphql(query, variables)
            ok, missing, no_suite, empty = body["data"]["nodes"]
            empty["checkSuite"]["checkRuns"]["nodes"] = []
            body["data"]["nodes"] = [ok, None, {"databaseId": no_suite["databaseId"]}, empty]
            return status, body | {"errors": [{"message": "partial result"}]}

        def get(self, path, params=None):
            if path.endswith("/jobs"):
                run_id = int(path.split("/")[-2])
                self.job_requests.append(run_id)
                return 200, {"jobs": [{"id": 9000 + run_id, "name": "REST test", "conclusion": "failure"}]}, {}
            if path.endswith("/annotations"):
                return 200, [{"message": "FAILED tests/t.py::test_rest"}], {}
            return super().get(path, params)

    gh = PartialGH([1, 2, 3, 4])
    result = collect.collect_repo(gh, "o/r", tmp_path)
    raw = tmp_path / "raw" / "o__r.jsonl"
    jobs = [json.loads(line) for line in raw.read_text(encoding="utf-8").splitlines()]
    assert gh.job_requests == [2, 3]
    assert [(job["run_id"], job["job_id"]) for job in jobs] == [(1, 9001), (2, 9002), (3, 9003), (4, "")]
    assert result["watermark"] == 4


def test_excerpt_keeps_error_lines_and_the_tail():
    lines = [f"noise {i}" for i in range(1000)]
    lines[10] = "FAILED tests/t.py::test_x - boom"
    text = collect.excerpt_from(lines)
    assert "FAILED tests/t.py::test_x" in text and "noise 999" in text and "noise 500" not in text


# -- signatures and hand-off ------------------------------------------------------------------------------------------

def test_only_unsigned_clusters_are_new_and_a_handed_one_is_not_new_again(tmp_path):
    clusters, _, _ = engine_py.run(_jobs(14))
    fake = lambda text, s: {"matches": [{"id": "sig-a", "set": "x"}]} if "test_a" in text else {"matches": []}
    classify.mark(classify.match_signatures(clusters, fake), {})
    assert sum(c["status"] == "known" for c in clusters) == 1
    started = []

    def run(cmd, **kw):
        started.append(cmd)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    res = handoff.handoff(tmp_path, clusters, start=2, agent="opencode", run=run)
    assert len(res["briefs"]) == 6 and len(res["started"]) == 2
    assert all("--agent" in c and "opencode" in c for c in started)
    classify.mark(clusters, json.loads((tmp_path / "handed.json").read_text()))
    assert sum(c["status"] == "handed-off" for c in clusters) == 2
    for c in clusters:                                    # even if a caller forgets to mark them
        c["status"] = "known" if c.get("signature") else "new"
    again = handoff.handoff(tmp_path, clusters, start=10, run=run)
    assert len(again["started"]) == 4                     # the two already handed off are never started twice
    assert not set(again["started"]) & set(res["started"])


def test_brief_names_the_reward():
    clusters, _, _ = engine_py.run(_jobs(7))
    text = handoff.brief(clusters[0] | {"stub": "- id: CHANGEME\n  pattern: 'x'\n"})
    assert "gate:" in text and "CI" in text and clusters[0]["key"] in text


def test_python_engine_is_used_and_said_when_rust_is_absent(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "o__r.jsonl").write_text("\n".join(_jobs(10)) + "\n", encoding="utf-8")
    last, clusters = classify.classify(tmp_path, engine="python", triage_text=lambda t, s: {"matches": []})
    assert last["engine"]["engine"] == "python" and last["clusters"] == 7 and last["new"] == 7
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("# Gorilla.Analytics")


def test_the_cli_is_wired_and_status_needs_no_network(tmp_path, monkeypatch, capsys):
    from fieldkit.analytics import cli
    monkeypatch.setenv("FIELDKIT_ANALYTICS_DIR", str(tmp_path))
    assert cli.main(["status", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["next"].startswith("fieldkit analytics run")


def test_a_cache_file_held_by_another_process_never_fails_the_github_call(tmp_path, monkeypatch):
    """2026-12-15: two sessions shared ratelimit.tmp; os.replace raised WinError 5 and every `fk gh` call failed.
    Each writer has its own temp file; a target still held is skipped, never raised."""
    from fieldkit.analytics import ghclient
    target = tmp_path / "ratelimit.json"
    calls = []

    def held(src, dst):
        calls.append(src)
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(ghclient.os, "replace", held)
    monkeypatch.setattr(ghclient.time, "sleep", lambda s: None)
    assert ghclient._put(target, "{}") is False
    assert len(calls) > 1 and all(str(os.getpid()) in Path(c).name for c in calls)
    assert not list(tmp_path.glob("*.tmp"))


def test_two_writers_use_two_temp_files(tmp_path):
    from fieldkit.analytics import ghclient
    target = tmp_path / "entry.json"
    assert ghclient._put(target, '{"a": 1}') is True
    assert target.read_text(encoding="utf-8") == '{"a": 1}'


def test_g19_319_a_paused_crawl_is_in_the_status_line_and_a_cut_listing_says_so(tmp_path):
    import argparse
    from fieldkit.analytics import cli

    class Pages(FakeGH):
        def get(self, path, params=None):
            self._tick()
            runs = [{"id": 10_000 - (params["page"] - 1) * 100 - i, "node_id": "N1"} for i in range(100)]
            return 200, {"workflow_runs": runs}, {}

    runs = collect.list_new_runs(Pages([]), "o/r", 0)
    assert len(runs) == 100 * collect.MAX_PAGES and runs.cut      # the case is there: cut at the cap
    assert collect.list_new_runs(FakeGH([1, 2]), "o/r", 0).cut is False

    gh = FakeGH(list(range(1, 26)), stop_after=3)
    a = argparse.Namespace(repos="o/r", budget=3, reserve=0, no_logs=True)
    orig = cli.Client
    cli.Client = lambda **k: gh
    try:
        res, lines, nxt = cli.cmd_collect(a, tmp_path)
    finally:
        cli.Client = orig
    assert res["paused"] and res["rounds_needed"] >= 1
    assert any("PAUSED:" in x and "resume job" in x and "more round" in x for x in lines)
