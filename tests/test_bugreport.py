"""fk bug.report (G15.36): the steps done by hand on 2026-12-15 (create, pictures, add, fold, verify), against a fake gh.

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


def test_pictures_are_matched_by_size_not_by_the_order_they_were_pasted(env):
    gh, folder = env
    core.file_issue(folder)
    gh.comment(f'![x]({URL2})\n<img width="1213" height="1079" alt="a" src="{URL1}" />')      # pasted in the other order
    r = core.pictures(folder, readback=True)
    assert r["mapped"] == {"menu.png": URL1, "side.png": URL2}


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
    assert cli.main(["check", str(folder)]) == 0 and "NEXT: fk bug.report file" in capsys.readouterr().out
    assert cli.main(["status", str(folder / "nowhere")]) == 2
    assert cli.main(["new", "nope", "t", "--folder", str(folder.parent / "z")]) == 2


# ---- G15.36b: the name, the guided walk with no model, the offline outbox, NO_COLOR ----------------------------

def _answers(monkeypatch, lines):
    it = iter(lines)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it))


def test_alias_is_bug_dot_report_and_tab_offers_it():
    from fieldkit import aliases, completion
    al = aliases.load_all()[0]
    assert "bug.report" in al and "bug" not in al and al["bug.report"]["run"] == "bugreport"
    assert "bug.report" in completion.candidates(["fk", "bu"], tree={"v": {}}, aliases=al)


def test_guided_walk_with_piped_answers_writes_the_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "shot.png").write_bytes(png(10, 10))
    names = core.profiles()
    _answers(monkeypatch, [str(names.index("github-generic") + 1), "acme/widget", "Sidebar lost copy menu",
                           "The copy entry is gone.", "Right-click a file.", "A copy entry.", "shot.png"])
    assert cli.main([]) == 0
    out = capsys.readouterr().out
    folder = tmp_path / "bug-sidebar-lost-copy-menu"
    body = (folder / "body.md").read_text(encoding="utf-8")
    assert "NEXT: fk bug.report dupes" in out and "TODO" not in body
    assert "![shot](shot.png)" in body and (folder / "shot.png").is_file()
    assert core.load_state(folder)["repo"] == "acme/widget"
    assert core.check(folder) == []


class Flaky:
    """A gh that has no network for the first `down` calls, then behaves as FakeGh."""
    def __init__(self, inner, down):
        self.inner, self.down, self.calls = inner, down, 0

    def __call__(self, args, text=None):
        self.calls += 1
        if self.calls <= self.down:
            raise core.Offline("no network")
        return self.inner(args, text)


def test_offline_outbox_saves_then_send_replays_in_order(env, monkeypatch, capsys):
    gh, folder = env
    flaky = Flaky(gh, down=10 ** 6)
    monkeypatch.setattr(core, "run_gh", flaky)
    assert cli.main(["file", str(folder)]) == 0
    out = capsys.readouterr().out
    assert "SAVED" in out and "NEXT: fk bug.report send" in out
    assert [i["op"] for i in core.outbox(folder)] == ["file"] and core.outbox(folder)[0]["dupes_skipped"] is True
    assert not core.load_state(folder).get("number")
    extra = folder / "more.md"
    extra.write_text("More words.\n", encoding="utf-8")
    assert cli.main(["add", str(folder), str(extra)]) == 0
    assert [i["op"] for i in core.outbox(folder)] == ["file", "add"]
    assert cli.main(["status", str(folder)]) == 0
    assert "WAITING" in capsys.readouterr().out
    flaky.down = 0                                       # the network is back
    monkeypatch.chdir(folder.parent)
    assert cli.main(["status"]) == 0 and "WAITING: draft" in capsys.readouterr().out
    assert cli.main(["send"]) == 0
    out = capsys.readouterr().out
    assert "Duplicate search was skipped offline" in out and "SENT" in out
    assert core.outbox(folder) == [] and not (folder / "outbox.json").exists()
    assert core.load_state(folder)["number"] == 117370
    kinds = [c[:2] for c in gh.calls]
    assert kinds.index(["issue", "list"]) < kinds.index(["issue", "create"]) < kinds.index(["issue", "edit"])
    assert "More words." in gh.body


def test_send_stops_while_still_offline_and_keeps_the_outbox(env, monkeypatch, capsys):
    gh, folder = env
    monkeypatch.setattr(core, "run_gh", Flaky(gh, down=10 ** 6))
    core.queue(folder, "file")
    assert cli.main(["send", str(folder)]) == 3
    assert "OFFLINE" in capsys.readouterr().out and len(core.outbox(folder)) == 1


def test_real_gh_network_failure_is_offline(monkeypatch):
    class P:
        returncode, stderr, stdout = 1, "error connecting to api.github.com", ""
    monkeypatch.setattr(core.fkproc, "run", lambda *a, **k: P)
    with pytest.raises(core.Offline):
        core.run_gh(["issue", "list"])


def test_a_github_that_never_answers_is_offline_and_the_step_is_saved(monkeypatch):
    import subprocess

    def silent(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    monkeypatch.setattr(core.fkproc, "run", silent)
    with pytest.raises(core.Offline):
        core.run_gh(["issue", "list"])


def test_no_color_gives_no_escape_codes(monkeypatch):
    import io
    import sys

    class Tty(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.setattr(sys, "stdout", Tty())
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    assert "\033[" in cli._c("x", 1)
    monkeypatch.setenv("NO_COLOR", "1")
    assert cli._c("x", 1) == "x"
