"""fieldkit ship gh-release vX --page FILE --why WORDS: the one route to correct the page of a published release
(2026-12-20: Fieldkit's tagline opened the Gorilla OpenCode v0.1.190 page and no command could fix it)."""
import json
import subprocess

import pytest

from fieldkit.gdocs import releasepage as RP
from fieldkit.method import releasedoor, ship

ALLOW = lambda a, **k: ("allow", "ok", "m.yaml")      # noqa: E731


def _page():
    return RP.compose("## What it is\n\nA tool.\n\n## Should you download it?\n\nYes.\n\n## Why it matters\n\nIt helps.",
                      "# Plain\n\nPlain words.\n", "# Dev\n\nDeveloper words.\n", who="")


class Gh:
    def __init__(self, draft=False, echo=True):
        self.body, self.draft, self.echo, self.edits = "old page", draft, echo, 0

    def __call__(self, cmd, **kw):
        out = ""
        if cmd[1:3] == ["release", "view"]:
            out = json.dumps({"body": self.body, "isDraft": self.draft, "url": "https://x/v1"})
        elif cmd[1:3] == ["release", "edit"]:
            self.edits += 1
            if self.echo:
                self.body = open(cmd[cmd.index("--notes-file") + 1], encoding="utf-8").read()
        return subprocess.CompletedProcess(cmd, 0, out, "")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    from fieldkit.core import sync
    monkeypatch.setattr(sync, "_slug", lambda r: "o/r")
    monkeypatch.setattr(ship, "_mandate_log", lambda *a, **k: None)
    monkeypatch.setattr(RP, "check_dual_track", lambda **k: [])   # the two tracks' rendering: tests/test_releasepage.py
    (tmp_path / "page.md").write_text(_page(), encoding="utf-8")
    return tmp_path


def test_the_page_is_replaced_the_old_one_kept_and_read_back(repo):
    gh = Gh()
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "wrong headline", mandate=ALLOW, run=gh,
                             keep_dir=repo / "keep")
    assert r["ok"] and r["state"] == "page-replaced" and gh.edits == 1
    assert (repo / "keep").glob("o-r-v1-*.md") and next((repo / "keep").glob("*.md")).read_text() == "old page"


def test_fieldkits_headline_on_another_projects_page_is_refused_before_github(repo):
    (repo / "page.md").write_text(f"# {RP.HEADLINE}\n\n" + _page(), encoding="utf-8")
    gh = Gh()
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "x", mandate=ALLOW, run=gh)
    assert not r["ok"] and r["state"] == "page-refused" and gh.edits == 0


def test_no_why_no_change(repo):
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "  ", mandate=ALLOW, run=Gh())
    assert not r["ok"] and r["state"] == "bad-input"


def test_without_the_mandate_nothing_is_changed(repo):
    gh = Gh()
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "x", mandate=lambda a, **k: ("ask", "no", None), run=gh)
    assert not r["ok"] and r["state"] == "not-mandated" and gh.edits == 0


def test_a_draft_goes_through_its_procedure(repo):
    gh = Gh(draft=True)
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "x", mandate=ALLOW, run=gh, keep_dir=repo / "keep")
    assert not r["ok"] and r["state"] == "draft" and gh.edits == 0


def test_a_page_github_did_not_take_is_not_reported_as_changed(repo):
    r = ship.gh_release_page(repo, "v1", repo / "page.md", "x", mandate=ALLOW, run=Gh(echo=False),
                             keep_dir=repo / "keep")
    assert not r["ok"] and r["state"] == "not-changed"


def test_the_router_lets_a_page_fix_through_but_not_a_release():
    assert releasedoor.refusal_for_command("fieldkit ship gh-release v1.2.3 --page p.md --why w") is None
