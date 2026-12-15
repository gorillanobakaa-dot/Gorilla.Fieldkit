"""fk bug (G15.36): the steps done by hand on 2026-12-15 (create, pictures, add, fold, verify), against a fake gh.

Mutations: fieldkit mutate --plan tests/bugreport_mutations.yaml -- python -m pytest -q -x -p no:cacheprovider tests/test_bugreport.py"""
import json
import struct
import zlib

import pytest

from fieldkit.bugreport import cli, core

UUID1 = "1b433598-0196-4ae8-927b-8668723712a0"
UUID2 = "5c418fda-d839-4552-993f-f138333e4323"
URL1 = f"https://github.com/user-attachments/assets/{UUID1}"
URL2 = f"https://github.com/user-attachments/assets/{UUID2}"


def png(w, h):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IEND", b"")


class FakeGh:
    """Records every call; keeps one issue, its comments and the user, like the real run of 2026-12-15."""
    def __init__(self):
        self.calls, self.body, self.comments, self.next_id = [], "", [], 900

    def __call__(self, args, text=None):
        self.calls.append(list(args))
        if args[:2] == ["issue", "create"]:
            self.body = open(args[args.index("--body-file") + 1], encoding="utf-8").read()
            return "https://github.com/acme/widget/issues/117370\n"
        if args[:2] == ["issue", "list"]:
            return json.dumps([{"number": 101545, "title": "sidebar lost Copy", "url": "u", "state": "OPEN"}])
        if args[:2] == ["issue", "edit"]:
            self.body = open(args[args.index("--body-file") + 1], encoding="utf-8").read()
            return ""
        if args[:2] == ["issue", "view"]:
            if "--jq" in args:
                return self.body
            return json.dumps({"body": self.body, "comments": self.comments, "state": "OPEN", "labels": [{"name": "enhancement"}],
                               "url": "https://github.com/acme/widget/issues/117370", "title": "t"})
        if args[:2] == ["api", "user"]:
            return "me\n"
        if args[0] == "api" and args[1] == "-X":
            cid = int(args[3].rsplit("/", 1)[1])
            self.comments = [c for c in self.comments if c["id"] != cid]
            return ""
        if args[0] == "api" and args[1].endswith("/comments"):
            return json.dumps(self.comments)
        raise AssertionError(args)

    def comment(self, body, login="me"):
        self.next_id += 1
        self.comments.append({"id": self.next_id, "body": body, "user": {"login": login}})


@pytest.fixture
def env(tmp_path, monkeypatch):
    gh = FakeGh()
    monkeypatch.setattr(core, "run_gh", gh)
    monkeypatch.setattr(core, "ask_yes", lambda q: True)
    monkeypatch.setattr(core, "http_status", lambda u: 200)
    monkeypatch.setattr(core, "open_url", lambda u: None)
    monkeypatch.setattr(core, "head_bytes", lambda u: png(788, 735) if u == URL2 else png(1213, 1079))
    folder = tmp_path / "draft"
    core.new("github-generic", "Sidebar lost the copy menu", folder, "acme/widget")
    (folder / "body.md").write_text(
        "> **In one line:** add Copy to the sidebar menu.\n\n## 1. Problem\nNo copy.\n\n## 2. Steps to reproduce\n1. Right-click.\n\n"
        "## 3. Expected\nA copy entry.\n\n## 4. Actual\nNone.\n\n![menu](menu.png)\n\n---\nthanks for reading\n", encoding="utf-8")
    (folder / "menu.png").write_bytes(png(1213, 1079))
    (folder / "side.png").write_bytes(png(788, 735))
    return gh, folder


def test_new_makes_files_and_opens_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "run_gh", lambda *a, **k: pytest.fail("new must not call gh"))
    f = core.new("anthropic", "A title", tmp_path / "d")
    assert (f / "title.txt").read_text().strip() == "A title" and "TODO" in (f / "body.md").read_text()
    assert core.check(f)  # the TODO template does not pass


def test_every_profile_loads_and_has_a_template():
    for name in core.profiles():
        p = core.load_profile(name)
        assert p["template"] and p["sections"] and "images" in p
    assert {"anthropic", "github-generic", "firefox", "kernel"} <= set(core.profiles())


def test_dupes_searches_title_words(env):
    gh, folder = env
    d = core.dupes(folder)
    assert d["found"][0]["number"] == 101545
    call = next(c for c in gh.calls if c[:2] == ["issue", "list"])
    assert "sidebar" in call[call.index("--search") + 1]


def test_check_passes_and_refuses_secret(env):
    gh, folder = env
    assert core.check(folder) == []
    (folder / "body.md").write_text((folder / "body.md").read_text() + "\ntoken ghp_" + "a" * 36 + "\n")
    assert any("private or secret" in b for b in core.check(folder))
    with pytest.raises(core.Refused):
        core.file_issue(folder)
    assert not any(c[:2] == ["issue", "create"] for c in gh.calls)


def test_check_summary_first_and_missing_picture(env):
    gh, folder = env
    body = (folder / "body.md").read_text()
    (folder / "body.md").write_text("# Heading first\n" + body)
    assert any("one-line summary" in b for b in core.check(folder))
    (folder / "body.md").write_text(body)
    (folder / "menu.png").unlink()
    assert any("picture file missing" in b for b in core.check(folder))


def test_file_needs_the_users_yes(env, monkeypatch):
    gh, folder = env
    monkeypatch.setattr(core, "ask_yes", lambda q: False)
    with pytest.raises(core.Refused):
        core.file_issue(folder)
    assert not any(c[:2] == ["issue", "create"] for c in gh.calls)


def test_ask_yes_refuses_without_a_terminal(monkeypatch):
    class NoTty:
        def isatty(self):
            return False
    monkeypatch.setattr("sys.stdin", NoTty())
    with pytest.raises(core.Refused):
        core.ask_yes("post?")


def test_file_creates_and_saves_the_number(env):
    gh, folder = env
    r = core.file_issue(folder)
    assert r["number"] == 117370 and core.load_state(folder)["number"] == 117370
    create = next(c for c in gh.calls if c[:2] == ["issue", "create"])
    assert create[create.index("--repo") + 1] == "acme/widget" and "--body-file" in create
    assert "menu.png" not in gh.body  # a local picture path never goes public
    with pytest.raises(core.Refused):
        core.file_issue(folder)


def test_pictures_maps_assets_by_pixel_size(env):
    gh, folder = env
    core.file_issue(folder)
    assert sorted(core.pictures(folder)["files"]) == ["menu.png", "side.png"]
    gh.comment(f'<img width="1213" height="1079" alt="a" src="{URL1}" />\n![x]({URL2})')
    r = core.pictures(folder, readback=True)
    assert r["mapped"] == {"menu.png": URL1, "side.png": URL2} and r["missing"] == []
    assert core.load_state(folder)["picture_method"] == "browser"


def test_add_merges_into_the_body_before_the_closing_words_with_backup(env):
    gh, folder = env
    core.file_issue(folder)
    extra = folder / "extra.md"
    extra.write_text("## 5. Rationale\nIt helps.\n")
    r = core.add(folder, extra)
    assert r["ok"] and r["comments"] == 0
    assert gh.body.index("## 5. Rationale") < gh.body.index("thanks for reading")
    assert (folder / "backup-body-01.md").exists()
    assert not any(c[:2] == ["issue", "comment"] for c in gh.calls)


def test_fold_unifies_deletes_only_own_comments_and_backs_up(env):
    gh, folder = env
    core.file_issue(folder)
    gh.comment("## Why\nBecause.", "me")
    gh.comment("someone else's remark", "other")
    st = core.load_state(folder)
    st["assets"] = {"menu.png": URL1}
    core.save_state(folder, st)
    gh.comment("see ![menu](menu.png)", "me")
    r = core.fold(folder)
    assert [c["user"]["login"] for c in gh.comments] == ["other"] and r["comments"] == 1
    assert "## Why" in gh.body and URL1 in gh.body
    deletes = [c for c in gh.calls if c[:2] == ["api", "-X"]]
    assert len(deletes) == 2 and all("901" in d[3] or "903" in d[3] for d in deletes)
    assert (folder / "backup-comment-901.md").read_text().startswith("## Why") and (folder / "backup-body-01.md").exists()
    assert r["summary_first"]


def test_fold_without_yes_changes_nothing(env, monkeypatch):
    gh, folder = env
    core.file_issue(folder)
    gh.comment("keep me", "me")
    monkeypatch.setattr(core, "ask_yes", lambda q: False)
    with pytest.raises(core.Refused):
        core.fold(folder)
    assert len(gh.comments) == 1 and not any(c[:2] == ["issue", "edit"] for c in gh.calls)


def test_add_refuses_private_text_and_changes_nothing(env):
    gh, folder = env
    core.file_issue(folder)
    before = gh.body
    bad = folder / "bad.md"
    bad.write_text("my key ghp_" + "b" * 36 + "\n")
    with pytest.raises(core.Refused):
        core.add(folder, bad)
    assert gh.body == before


def test_verify_fails_on_a_dead_picture_or_heading_first(env, monkeypatch):
    gh, folder = env
    core.file_issue(folder)
    gh.body = f"> summary\n\n<img src=\"{URL1}\" />\n"
    monkeypatch.setattr(core, "http_status", lambda u: 404)
    r = core.status(folder)["remote"]
    assert not r["ok"] and not r["images_ok"]
    monkeypatch.setattr(core, "http_status", lambda u: 200)
    gh.body = "# Title first\n"
    assert not core.verify(folder)["summary_first"]


def test_kernel_profile_is_plain_text_and_non_github_prints_steps(tmp_path):
    f = core.new("kernel", "Oops in foo", tmp_path / "k")
    (f / "body.md").write_text("Oops <b>bold</b> ![x](a.png)\n" + "x" * 80 + "\n")
    probs = " ".join(core.check(f))
    assert "plain text" in probs and "no pictures" in probs and "longer than 72" in probs
    r = core.file_issue(f)
    assert r["web"] and "plain" in r["steps"].lower()
    ff = core.new("firefox", "Tab bug", tmp_path / "ff")
    assert core.file_issue(ff)["web"] and core.dupes(ff)["url"].startswith("https://bugzilla")


def test_cli_prints_next_and_refusals(env, capsys):
    gh, folder = env
    assert cli.main(["check", str(folder)]) == 0 and "NEXT: fk bug file" in capsys.readouterr().out
    assert cli.main(["status", str(folder / "nowhere")]) == 2
    assert cli.main(["new", "nope", "t", "--folder", str(folder.parent / "z")]) == 2
