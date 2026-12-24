"""G12.11: a release goes only through its project's written procedure, and fails before any queue."""
import inspect
from pathlib import Path

import pytest

from fieldkit.cookbook import steps
from fieldkit.method import releasedoor, releasedraft, ship, shiprelease

SLUG = "gorillanobakaa-dot/Gorilla.Opencode"


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_COOKBOOK_STATE", str(tmp_path))
    return tmp_path


def _at_publish(project="gorilla-opencode"):
    _, proc = releasedoor.project_of(SLUG)
    pub = next(s for s in proc["steps"] if releasedoor.PUBLISH.search(s["run"]))
    for s in proc["steps"]:
        if s["id"] == pub["id"]:
            break
        steps._write(project, "release", {"event": "done", "step": s["id"]})
    return pub


def test_every_project_with_a_publish_step_has_a_door():
    for slug in (SLUG, "gorillanobakaa-dot/Gorilla.Fieldkit", "gorillanobakaa-dot/Gorilla.Web"):
        pid, proc = releasedoor.project_of(slug)
        assert pid and proc, slug


def test_unknown_repository_has_no_door():
    assert releasedoor.project_of("someone/else") == (None, None)


def test_publish_refused_before_the_publish_step_with_the_exact_next_command(journal):
    r = releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)
    assert r["state"] == "use-the-procedure"
    assert r["next"].startswith("fieldkit cookbook next gorilla-opencode release")


def test_publish_open_at_the_publish_step(journal):
    _at_publish()
    assert releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG) is None


def test_hotfix_never_opens_the_door(journal):
    r = releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)
    assert r and "hotfix" not in r["error"]


def test_wrong_version_refused_at_the_publish_step(journal):
    _at_publish()
    steps.values("gorilla-opencode", "release", {"v": "0.1.184"})
    assert releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)


def test_tag_step_needs_a_run_in_progress(journal):
    assert releasedoor.door(".", "v0.1.185", publish=False, slug=SLUG)
    steps._write("gorilla-opencode", "release", {"event": "done", "step": "R0"})
    assert releasedoor.door(".", "v0.1.185", publish=False, slug=SLUG) is None


def test_router_turns_back_a_hand_typed_release(journal, monkeypatch):
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: SLUG)
    r = releasedoor.refusal_for_command("fieldkit ship gh-release v0.1.185 -- --candidate c.yaml", ".")
    assert r["route"] == "release-outside-the-procedure" and "cookbook next" in r["use"]
    assert releasedoor.refusal_for_command("fieldkit ship status", ".") is None


def test_a_refused_release_names_the_route_that_corrects_a_published_page(journal, monkeypatch):
    """G17.20 (2026-12-20): the corrected Gorilla OpenCode v0.1.190 page could not go out: the refusal named no route."""
    from fieldkit.autopilot import say
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: SLUG)
    r = releasedoor.refusal_for_command("fieldkit ship gh-release v0.1.190 --hotfix fix the page", ".")
    assert "gh-release v0.1.190 --page FILE --why" in r["then"]
    assert "--page FILE --why" in say.line(r, "fieldkit ship gh-release v0.1.190 --hotfix fix the page")
    assert releasedoor.refusal_for_command("fieldkit ship gh-release v0.1.190 --page p.md --why w", ".") is None


def test_the_door_judges_the_folder_the_command_goes_to(monkeypatch):
    """OpenCode 0.1.189 (2026-12-21): a release typed after a cd to its project was judged in the session's folder."""
    seen = []
    monkeypatch.setattr(releasedoor, "door", lambda repo, *a, **k: seen.append(repo))
    releasedoor.refusal_for_command("cd /x/Gorilla.Opencode && fieldkit ship gh-release v0.1.189", "/s")
    releasedoor.refusal_for_command('cd "/x/a b" ; cd y && fieldkit ship release v1.2.3', "/s")
    releasedoor.refusal_for_command("fieldkit ship release v1.2.3 --repo /r/other", "/s")
    releasedoor.refusal_for_command("fieldkit ship release v1.2.3", "/s")
    assert [p.replace("\\", "/") for p in seen] == ["/x/Gorilla.Opencode", "/x/a b/y", "/r/other", "/s"]


def test_the_tool_router_itself_turns_it_back(journal, monkeypatch):
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: SLUG)
    r = toolrouter.route("fieldkit ship gh-release v0.1.185 -- --candidate c.yaml", ".")
    assert r and r["route"] == "release-outside-the-procedure"


def test_the_door_and_cheap_checks_come_before_queueing_and_network():
    """Order inside the code, so a stopped release stops in seconds."""
    src = inspect.getsource(shiprelease.release)
    assert src.index("releasedoor.door") < src.index('"fetch"') < src.index("check-runs") < src.index("releasegate")
    gsrc = inspect.getsource(ship.gh_release)
    assert gsrc.index("releasedoor.door") < gsrc.index("not found") < gsrc.index("releasecandidate.publish(")


def _at_draft():
    _, proc = releasedoor.project_of(SLUG)
    for s in proc["steps"]:
        if releasedoor.DRAFT.search(s["run"]):
            return s
        steps._write("gorilla-opencode", "release", {"event": "done", "step": s["id"]})


def test_the_draft_step_opens_the_draft_and_never_publishing(journal):
    assert releasedoor.door(".", "v0.1.185", draft=True, slug=SLUG)["state"] == "use-the-procedure"
    assert _at_draft()
    assert releasedoor.door(".", "v0.1.185", draft=True, slug=SLUG) is None
    assert releasedoor.door(".", "v0.1.185", publish=True, slug=SLUG)


def test_the_publish_step_does_not_open_the_draft(journal):
    _at_publish()
    assert releasedoor.door(".", "v0.1.185", draft=True, slug=SLUG)


def test_the_opencode_release_needs_no_mac():
    _, proc = releasedoor.project_of(SLUG)
    for s in proc["steps"]:
        assert "ssh" not in s["run"] + s["check"] and "offline" not in s, s["id"]


class DraftGH:
    slug = SLUG

    def __init__(self, row=None):
        self.row, self.calls = row, []

    def pause(self, _):
        pass

    def release(self, tag):
        return self.row

    def api(self, path, *args):
        self.calls.append(("api", path, *args))
        if "PATCH" in args:
            body = next(a for a in args if a.startswith("body=@"))[6:]
            self.row["body"] = Path(body).read_text(encoding="utf-8")
        return self.row

    def gh(self, *args):
        self.calls.append(args)
        if args[1] == "create":
            assert "--draft" in args and "--verify-tag" in args
            page = Path(args[args.index("--notes-file") + 1]).read_text(encoding="utf-8")
            self.row = {"id": 1, "draft": True, "tag_name": "v0.1.185", "name": args[args.index("--title") + 1], "body": page, "assets": [],
                        "html_url": "u"}
        else:
            f = Path(args[3])
            self.row["assets"] = [a for a in self.row["assets"] if a["name"] != f.name] + [
                {"name": f.name, "state": "uploaded", "digest": "sha256:" + releasedraft.file_digest(f)}]


@pytest.fixture
def files(tmp_path):
    a, page, sums = tmp_path / "a.deb", tmp_path / "page.md", tmp_path / releasedraft.LOCAL_SUMS
    a.write_bytes(b"one")
    page.write_bytes(b"# Page\r\n")
    sums.write_text(f"{releasedraft.file_digest(a)}  a.deb\n", encoding="utf-8")
    return a, page, sums


def _fill(gh, page, *fs):
    return releasedraft.fill(gh, "v0.1.185", "T", page, fs, lambda: None)


def test_a_draft_is_made_filled_and_kept_on_a_second_run(files):
    a, page, sums = files
    gh = DraftGH()
    assert _fill(gh, page, a, sums) == "u" and len(gh.row["assets"]) == 2
    gh.calls.clear()
    _fill(gh, page, a, sums)
    assert not [c for c in gh.calls if c[0] == "release"]
    page.write_text("# New page", encoding="utf-8")
    _fill(gh, page)                                          # the page alone, later
    assert gh.row["body"] == "# New page" and len(gh.row["assets"]) == 2
    assert not any("draft=false" in str(c) for c in gh.calls)


def test_a_published_release_is_never_written_to(files):
    a, page, sums = files
    gh = DraftGH({"id": 1, "draft": False, "name": "T", "body": "", "assets": [], "html_url": "u"})
    with pytest.raises(releasedraft.Refused, match="already published"):
        _fill(gh, page, a, sums)
    assert gh.calls == []


def test_sums_that_do_not_match_the_files_are_refused(files):
    a, page, sums = files
    a.write_bytes(b"changed")
    with pytest.raises(releasedraft.Refused, match="does not list exactly"):
        _fill(DraftGH(), page, a, sums)
    with pytest.raises(releasedraft.Refused, match="must be among"):
        _fill(DraftGH(), page, a)


def test_no_mandate_means_no_github_call(files, monkeypatch):
    a, page, sums = files
    monkeypatch.setattr("fieldkit.core.sync._slug", lambda repo: SLUG)
    gh = DraftGH()
    r = releasedraft.run(".", "v0.1.185", ["--title", "T", "--notes-file", str(page), str(a), str(sums)],
                         lambda *a, **k: ("ask", "not in the mandate", None), None, github=lambda slug: gh)
    assert r["state"] == "draft-refused" and gh.calls == [] and gh.row is None


def test_a_closed_release_window_means_no_draft(files, monkeypatch):
    a, page, sums = files
    monkeypatch.setattr("fieldkit.core.sync._slug", lambda repo: SLUG)
    gh, args = DraftGH(), ["--title", "T", "--notes-file", str(page), str(a), str(sums)]
    allow = lambda *a, **k: ("allow", "fits", None)  # noqa: E731
    r = releasedraft.run(".", "v0.1.185", args, allow, lambda *a, **k: None, github=lambda slug: gh,
                         gate=lambda *a, **k: {"ok": False, "state": "batch-window"})
    assert r["state"] == "batch-window" and gh.calls == []
    r = releasedraft.run(".", "v0.1.185", args, allow, lambda *a, **k: None, github=lambda slug: gh,
                         gate=lambda *a, **k: {"ok": True})
    assert r["state"] == "draft-ready" and gh.row["draft"]



def _clone(tmp_path, version):
    import subprocess

    def g(cwd, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)

    src = tmp_path / "src"
    src.mkdir()
    g(src, "init", "-q", "-b", "main")
    (src / "pyproject.toml").write_text(f'[project]\nname = "demo"\nversion = "{version}"\n', encoding="utf-8")
    g(src, "add", "-A")
    g(src, "commit", "-q", "-m", "x")
    g(tmp_path, "clone", "-q", str(src), "repo")
    return tmp_path / "repo"


def test_a_wrong_version_stops_before_ci_or_the_gate(tmp_path):
    """G17.11 fail fast: the version, notes and tag checks cost nothing, so they run before CI is waited for."""
    repo = _clone(tmp_path, "1.0.0")
    called = []
    out = shiprelease.release("v1.2.3", str(repo), wait=0, gh=lambda *a, **k: called.append(a) or ("", ""),
                              gate=lambda *a: called.append(a) or {"ok": True, "state": "open"})
    assert not out["ok"] and not called, out
    assert out["rows"][-1]["check"] == "version"


def test_precheck_names_missing_notes_before_any_wait(tmp_path):
    repo = _clone(tmp_path, "1.2.3")
    rows = shiprelease.precheck("v1.2.3", str(repo))
    assert [r["check"] for r in rows] == ["checkout", "version", "notes"]
    assert rows[-1]["check"] == "notes" and rows[-1]["state"] == "STOP"
    assert shiprelease.precheck("1.2", str(repo))[0]["check"] == "tag"


def test_a_named_folder_that_is_another_repository_than_the_session_is_refused(monkeypatch, tmp_path):
    """G17.18: --repo names one project, the session sits in another: stop, name both."""
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: "o/named" if repo == str(tmp_path) else "o/here")
    r = releasedoor.folder_clash(str(tmp_path), "v1")
    assert r and r["state"] == "folder-mismatch" and "o/named" in r["error"] and "o/here" in r["error"]
    assert releasedoor.folder_clash(".", "v1") is None
    monkeypatch.setattr(releasedoor, "_slug", lambda repo: "o/same")
    assert releasedoor.folder_clash(str(tmp_path), "v1") is None
    gsrc = inspect.getsource(ship.gh_release)
    assert gsrc.index("folder_clash") < gsrc.index("releasedoor.door")


def test_quick_fetches_so_a_stale_origin_does_not_read_as_equal(tmp_path):
    import subprocess

    def g(cwd, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                       capture_output=True, text=True)
    g(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    g(tmp_path, "clone", "-q", "origin.git", "one")
    (tmp_path / "one" / "a.txt").write_text("1", encoding="utf-8")
    g(tmp_path / "one", "add", "a.txt")
    g(tmp_path / "one", "commit", "-qm", "first")
    g(tmp_path / "one", "branch", "-M", "main")
    g(tmp_path / "one", "push", "-q", "origin", "main")
    g(tmp_path, "clone", "-q", "origin.git", "two")
    (tmp_path / "two" / "b.txt").write_text("2", encoding="utf-8")
    g(tmp_path / "two", "add", "b.txt")
    g(tmp_path / "two", "commit", "-qm", "second")
    g(tmp_path / "two", "push", "-q", "origin", "main")
    bad = releasedoor.quick(tmp_path / "one", "v1.2.3")
    assert any(c == "checkout" for c, _ in bad)


def test_a_draft_that_lost_its_tag_is_refused_and_never_called_ready(files):
    _a, page, _sums = files
    gh = DraftGH({"id": 1, "draft": True, "tag_name": "untagged-9f", "name": "T", "body": "", "assets": [], "html_url": "u"})
    with pytest.raises(releasedraft.Refused, match="tag reads back"):     # GitHub keeps the lost tag whatever is asked
        _fill(gh, page)
