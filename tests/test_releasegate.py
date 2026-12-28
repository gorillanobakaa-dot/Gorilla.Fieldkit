"""Release windows and the logged hotfix quota."""
import json

import pytest

from fieldkit.method import releasegate as rg, ship

NOW = 1_800_000_000.0
H = 3600.0


def _state(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("FIELDKIT_HOTFIX", raising=False)


def test_refuses_inside_the_window(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    r = rg.guard("o/r", "v2", last=("v1", NOW - 3 * H), now=NOW, hours=24)
    assert not r["ok"] and r["state"] == "batch-window"
    assert "batch the fixes" in r["next"] and "--hotfix" in r["next"]


def test_allows_outside_the_window_or_first_release(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    assert rg.guard("o/r", "v2", last=("v1", NOW - 25 * H), now=NOW, hours=24)["ok"]
    assert rg.guard("o/r", "v1", last=("v1", NOW - 1 * H), now=NOW, hours=24)["ok"]   # the release itself: more files
    assert rg.guard("o/r", "v2", now=NOW, hours=24)["ok"]                              # conftest: no release yet


def test_hotfix_limit_and_retry_are_deterministic(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    for version in range(2, 12):
        stamp = NOW + version
        r = rg.guard("o/r", f"v{version}-linux", "security fix", last=("v1-linux", NOW - H), now=stamp)
        assert r["ok"] and r["state"] == "hotfix"
    recent = [("v11-linux", NOW), ("v1-windows", NOW)]
    refused = rg.guard("o/r", "v12-linux", "another", last=recent, now=NOW + H)
    assert not refused["ok"] and refused["state"] == "hotfix-used"
    assert "10 of 10" in refused["error"]
    assert rg.guard("o/r", "v2-linux", "retry", last=recent, now=NOW + H)["ok"]
    rows = [json.loads(l) for l in (tmp_path / "releasegate" / "hotfixes.jsonl").read_text().splitlines()]
    assert len(rows) == 10 and rows[0] == {
        "why": "security fix", "tag": "v2-linux", "repo": "o/r", "t": NOW + 2}

    assert rg.guard("o/r", "v12-windows", "another OS", last=recent, now=NOW + H)["ok"]
    assert rg.guard("o/s", "v12-linux", "another repo", last=recent, now=NOW + H)["ok"]
    stamp = NOW + 24 * H + 2
    assert rg.guard("o/r", "v12-linux", "oldest expired", last=("v11-linux", stamp - H), now=stamp)["ok"]


def test_hotfix_fails_closed_when_the_ledger_is_unreadable(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    log = tmp_path / "releasegate" / "hotfixes.jsonl"
    log.parent.mkdir()
    log.write_text("partial record\n", encoding="utf-8")
    result = rg.guard("o/r", "v2", "retry", last=("v1", NOW - H), now=NOW)
    assert not result["ok"] and result["state"] == "hotfix-ledger-error"
    assert log.read_text(encoding="utf-8") == "partial record\n"


def test_candidate_reserves_only_blocked_platforms_and_only_when_all_have_room(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    monkeypatch.setattr(rg, "hotfix_limit", lambda: 1)
    windows = ("v1-win64", NOW - H)
    mac = ("v1-macos", NOW - H)
    platforms = ["debian", "windows", "darwin"]
    refused = rg.guard("o/r", "v2", last=[windows, mac], now=NOW, platforms=platforms)
    assert "mac, windows" in refused["error"]
    assert rg.guard("o/r", "v2-windows", "broken", last=[windows], now=NOW)["ok"]
    assert rg.guard("O/R", "v3", "broken", last=[windows, mac], now=NOW, platforms=platforms)["state"] == "hotfix-used"
    assert rg.guard("o/r", "v3", "broken", last=[mac], now=NOW, platforms=platforms)["ok"]
    assert rg.guard("o/r", "v3", "retry", last=[mac], now=NOW, platforms=platforms)["ok"]
    log = tmp_path / "releasegate" / "hotfixes.jsonl"
    assert [json.loads(line).get("systems") for line in log.read_text().splitlines()] == [None, ["mac"]]


def test_platform_candidates_treat_older_unscoped_releases_as_covering_the_matrix():
    assert not rg.guard("o/r", "v2", last=[("v1-rc1", NOW - H)], now=NOW, platforms=["debian"])["ok"]
    assert rg.guard("o/r", "v2", last=[("v1-windows", NOW - H)], now=NOW, platforms=["debian"])["ok"]


def test_public_quota_ignores_attempts_and_uses_shared_history(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path / "publisher-a")
    published = [("v1-windows", NOW - 25 * H), ("v2-windows", NOW - 3 * H)]
    monkeypatch.setattr(rg, "_gh_published", lambda slug: list(published))
    for version in range(3, 15):
        tag = f"v{version}"
        verdict = rg.guard("o/r", tag, "broken", now=NOW, platforms=["windows"], published_only=True)
        assert verdict["ok"]
        rg.record_hotfix_attempt("o/r", tag, "broken", verdict["systems"])
    assert len(rg._hotfixes()) == 12

    published.extend((f"v{version}-windows", NOW - H + version) for version in range(3, 11))
    _state(monkeypatch, tmp_path / "publisher-b")
    assert rg.guard("o/r", "v15", "last slot", now=NOW, platforms=["windows"], published_only=True)["ok"]
    published.append(("v15-windows", NOW - 15))
    denied = rg.guard("o/r", "v16", "broken", now=NOW, platforms=["windows"], published_only=True)
    assert denied["state"] == "hotfix-used" and "10 of 10" in denied["error"]
    assert rg.guard("o/r", "v15-windows", "retry", now=NOW, platforms=["windows"], published_only=True)["ok"]
    assert rg.guard("o/r", "v16", "broken", now=NOW, platforms=["debian"], published_only=True)["ok"]


def test_signed_publisher_lock_is_shared_between_checkouts(monkeypatch, tmp_path):
    monkeypatch.setattr(rg.Path, "home", lambda: tmp_path)
    _state(monkeypatch, tmp_path / "checkout-a")
    with rg.publication_slot(slug="owner/repo", single_publisher=True):
        _state(monkeypatch, tmp_path / "checkout-b")
        with rg.publication_slot(slug="owner/unrelated", single_publisher=True):
            pass
        with pytest.raises(ValueError, match="another ship command"):
            with rg.publication_slot(slug="Owner/Repo", single_publisher=True, wait_s=0):
                pytest.fail("the second checkout acquired the lock")
    with rg.publication_slot(slug="owner/repo", single_publisher=True):
        pass


def test_a_busy_slot_is_waited_for_until_its_holder_ends(monkeypatch, tmp_path):
    monkeypatch.setattr(rg.Path, "home", lambda: tmp_path)
    _state(monkeypatch, tmp_path / "checkout-a")
    holder = rg.publication_slot(slug="owner/repo", single_publisher=True)
    holder.__enter__()
    naps = []

    def sleep(s):
        naps.append(s)
        holder.__exit__(None, None, None)         # the holder ends during the first wait
    with rg.publication_slot(slug="owner/repo", single_publisher=True, sleep=sleep):
        assert naps == [2]


def test_gh_release_list_has_no_clock(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    seen = {}

    def run(cmd, **kw):
        seen.update(kw)
        return type("R", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()
    monkeypatch.setattr(rg.fkproc, "run", run)
    rg._gh_recent("o/r")
    assert "timeout" not in seen


def test_gh_failure_fails_closed(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)

    def boom(slug):
        raise RuntimeError("no gh")
    monkeypatch.setattr(rg, "_gh_last", boom)
    assert rg.guard("o/r", "v2")["state"] == "gate-unreadable"


def test_min_hours_comes_from_data():
    assert rg.min_hours() == 24.0


def test_gh_release_stops_at_the_gate_and_never_creates(tmp_path, monkeypatch):
    from fieldkit.core import sync
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    called = []
    r = ship.gh_release(str(tmp_path), "v2", (), mandate=lambda *a, **k: ("allow", "ok", None),
                        run=lambda *a, **k: called.append(a),
                        gate=lambda slug, tag, hotfix: {"ok": False, "state": "batch-window", "tag": tag, "error": "x", "next": "y"})
    assert not r["ok"] and r["state"] == "batch-window" and not called


def test_a_non_github_remote_has_no_releases_to_count():
    assert rg.guard("/tmp/some/remote/Repo", "v1")["state"] == "gate-not-github"


def test_each_operating_system_has_its_own_window(monkeypatch, tmp_path):
    """Owner 2026-11-17: Linux, Windows, macOS, FreeBSD, Android and ChromeOS may each publish the same day; only a
    second release for the SAME system inside the window is refused."""
    _state(monkeypatch, tmp_path)
    recent = [("v160.0.0-linux", NOW - 1 * H)]
    assert rg.guard("o/r", "v160.0.0-windows", last=recent, now=NOW, hours=24)["ok"]
    assert rg.guard("o/r", "v157.0.0-mac", last=recent, now=NOW, hours=24)["ok"]
    for other in ("freebsd", "android", "chromeos"):
        assert rg.guard("o/r", f"v160.0.0-{other}", last=recent, now=NOW, hours=24)["ok"], other
    six = recent + [("v160.0.0-windows", NOW - 0.5 * H), ("v157.0.0-mac", NOW - 0.2 * H)]
    r = rg.guard("o/r", "v160.0.1-linux", last=six, now=NOW, hours=24)
    assert not r["ok"] and r["state"] == "batch-window" and "v160.0.0-linux" in r["error"] and "linux" in r["error"]
    assert not rg.guard("o/r", "v158.0-win64-build3", last=six, now=NOW, hours=24)["ok"]   # win64 is windows
    assert not rg.guard("o/r", "v2.0.0", last=[("v1.9.0", NOW - H)], now=NOW, hours=24)["ok"]  # a plain project: as before


def test_system_of_reads_the_tag_suffix():
    assert rg.system_of("v160.0.0-linux") == "linux"
    assert rg.system_of("v158.0-win64-build2") == "windows"
    assert rg.system_of("macbook-air") == "mac"
    assert rg.system_of("v1.2.3") == "" and rg.system_of("v158.0-2") == ""


def test_every_place_that_publishes_a_release_goes_through_the_gate():
    """Drift guard (2026-11-15): a new `gh release create` or tag push that skips releasegate would bring back one
    release per fix. Every module that runs one must call releasegate.guard."""
    import re
    from pathlib import Path
    root = Path(rg.__file__).resolve().parents[1]
    publishers = []
    for f in root.rglob("*.py"):
        if f.name in ("mandate.py", "hardlines.py", "releasegate.py"):      # they describe or block, never publish
            continue
        t = f.read_text(encoding="utf-8", errors="replace")
        if re.search(r'\[\s*"gh",\s*"release",\s*"create"|\("release", "create"|\["release", "create"|"release", "create", tag', t):
            publishers.append(f)
    assert publishers, "the scan found no publisher: fix the pattern"
    missing = [str(f.relative_to(root)) for f in publishers if "releasegate" not in f.read_text(encoding="utf-8", errors="replace")]
    assert not missing, f"publishes a release without the one-release-per-batch gate: {missing}"


def test_a_recipe_makes_its_draft_through_the_release_door(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from fieldkit.emerge import stages
    from fieldkit.method import releasecandidate as rc
    calls, made = [], []

    class GitHub:
        def __init__(self, slug):
            self.slug = slug

        def release(self, tag):
            return {"id": 7, "draft": True} if made else None

        def api(self, path, *a):
            return {"assets": [{"name": "old.zip"}]}

        def gh(self, *a):
            calls.append(a)
    monkeypatch.setattr(rc, "GitHub", GitHub)
    monkeypatch.setattr(rc, "create_draft", lambda gh, tag, title, notes: made.append((gh.slug, tag, title, notes)))
    for n in ("old.zip", "new.zip"):
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "page.md").write_bytes(b"Hello\r\nthere\r\n")
    monkeypatch.setattr(stages, "files_of", lambda files: [(tmp_path, tmp_path / n) for n in files])
    out = stages.draft_release(SimpleNamespace(dry_run=False), "o/r", "v1", "One", tmp_path / "page.md", ["old.zip", "new.zip"])
    assert out["ok"], out
    assert made == [("o/r", "v1", "One", "Hello\nthere")]
    assert [a[:3] for a in calls] == [("release", "upload", "v1")] and calls[0][3].endswith("new.zip")


def test_gh_recent_skips_draft_and_zero_timestamps_and_uses_utc(monkeypatch):
    """Windows mktime overflows on gh's 0001-01-01T00:00:00Z draft timestamp (2026-11-18)."""
    import calendar
    import time
    from types import SimpleNamespace

    payload = json.dumps([
        {"tagName": "leakgate-ci-160", "publishedAt": "0001-01-01T00:00:00Z"},
        {"tagName": "v0.10.0-draft", "publishedAt": "2026-11-18T01:00:00Z", "isDraft": True},
        {"tagName": "v0.9.4", "publishedAt": "2026-11-10T07:25:29Z", "isDraft": False},
    ])
    monkeypatch.setattr(rg.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=payload, stderr=""))
    got = rg._gh_recent("o/r")
    want_ts = calendar.timegm(time.strptime("2026-11-10T07:25:29", "%Y-%m-%dT%H:%M:%S"))
    assert got == [("v0.9.4", want_ts)]


def test_unreadable_config_fails_closed(monkeypatch, tmp_path):
    """F4.4: a broken releasegate.yaml must refuse the release, never fall back to defaults."""
    _state(monkeypatch, tmp_path)
    monkeypatch.setattr(rg.Path, "read_text", lambda self, *a, **k: (_ for _ in ()).throw(OSError("denied")))
    r = rg.guard("o/r", "v2", last=("v1", NOW - 25 * H), now=NOW)
    assert not r["ok"] and r["state"] == "gate-config-unreadable"
    with pytest.raises(rg.ConfigUnreadable):
        rg.min_hours()


def test_non_mapping_config_fails_closed(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    monkeypatch.setattr(rg, "load_yaml", lambda text: ["not", "a", "mapping"])
    r = rg.guard("o/r", "v2", last=("v1", NOW - 25 * H), now=NOW)
    assert not r["ok"] and r["state"] == "gate-config-unreadable"


def test_published_history_stops_after_three_rows_older_than_two_windows():
    seen = []

    def listing():
        for i in range(100):
            seen.append(i)
            yield f"v{i}", NOW - i * 10 * H

    out = list(rg._until_old(listing(), NOW, 48 * H))
    assert [t for t, _ in out] == [f"v{i}" for i in range(8)] and len(seen) == 8


def test_g19_288_ship_status_shows_the_hotfix_limit_in_force(tmp_path, monkeypatch):
    import subprocess
    from fieldkit.method import releasegate, ship
    g = lambda *a: subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    g("init", "-q", "-b", "work")
    monkeypatch.setattr(releasegate, "hotfix_limit", lambda: 7)
    rep = ship.status(str(tmp_path), fetch=False)
    assert rep["branch"] == "work" and rep["hotfix_limit"] == 7


def test_g19_338_a_broken_hotfix_limit_fails_closed_not_to_one(monkeypatch):
    from fieldkit.method import releasegate as rg
    monkeypatch.setattr(rg, "_cfg", lambda: {"hotfix_limit": "ten"})
    with pytest.raises(rg.ConfigUnreadable, match="hotfix_limit"):          # the case is there: the value is broken
        rg.hotfix_limit()
    r = rg.guard("o/r", tag="v1", hotfix="why", last=("v0", 0), now=10.0, hours=24)
    assert r["ok"] is False and r["state"] == "gate-config-unreadable"


def test_g19_338_a_failed_publish_gives_its_hotfix_slot_back_and_both_paths_name_their_source(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path)
    ledger = tmp_path / "releasegate" / "hotfixes.jsonl"
    assert rg.guard("o/r", "v2-linux", "fix", last=("v1-linux", NOW - H), now=NOW)["ok"]
    assert rg.guard("o/r", "v3-linux", "fix", last=("v1-linux", NOW - H), now=NOW)["ok"]
    assert len(ledger.read_text().splitlines()) == 2
    assert rg.give_back_hotfix("o/r", "v2-linux") is True
    rows = [json.loads(l) for l in ledger.read_text().splitlines()]
    assert [r["tag"] for r in rows] == ["v3-linux"]
    assert rg.give_back_hotfix("o/r", "v9-linux") is False
    recent = [("v1-linux", NOW)]
    for i in range(4, 13):
        rg.guard("o/r", f"v{i}-linux", "fix", last=recent, now=NOW)
    local = rg.guard("o/r", "v99-linux", "x", last=recent, now=NOW)
    assert local["state"] == "hotfix-used" and "local ledger" in local["error"]
    pub = [(f"v{i}-linux", NOW - i) for i in range(11)]   # the first of a chain is no hotfix: 11 releases = 10 hotfixes
    hist = rg.guard("o/r", "v99-linux", "x", last=pub, now=NOW, published_only=True)
    assert hist["state"] == "hotfix-used" and "GitHub history" in hist["error"]


def test_g19_339_a_release_wait_past_an_hour_says_so_and_a_failed_room_note_is_logged(tmp_path, monkeypatch, capsys):
    import json
    import sys
    import types

    from fieldkit.method import releasecandidate as rc, releasegate

    monkeypatch.setenv("FIELDKIT_STATE_DIR", str(tmp_path))
    boom = types.ModuleType("fieldkit.zero.net")
    boom.append = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("room down"))
    monkeypatch.setitem(sys.modules, "fieldkit.zero.net", boom)
    monkeypatch.setattr("fieldkit.zero.net", boom, raising=False)
    releasegate._record("o/r", "v1", "why", 1.0)
    said = capsys.readouterr().err
    assert "room down" in said and "the room note of the hotfix v1 failed" in said, said     # what failed, of which release
    failed = (tmp_path / "releasegate" / "hotfix-note-failures.jsonl").read_text(encoding="utf-8")
    assert json.loads(failed.splitlines()[0])["failed"] == "room note"
    assert len((tmp_path / "releasegate" / "hotfixes.jsonl").read_text(encoding="utf-8").splitlines()) == 1

    assert releasegate.backoff() == (60, 4)
    assert rc.retry_delay(429, {}, "", 0, 9) == 960
    rc.note_wait("o/r", "releases", 7200, 5.0)
    assert "over one hour" in capsys.readouterr().err
    wait = json.loads((tmp_path / "releasegate" / "waits.jsonl").read_text(encoding="utf-8"))
    assert wait["wait_s"] == 7200
