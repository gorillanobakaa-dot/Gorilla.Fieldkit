"""A wait runs in the Fieldkit tree that follows every merge, never in an older folder (2026-12-22: waits typed in work
folders ran code from 15:03 all day and started duplicate reviewer and repair sessions)."""
import pytest

from fieldkit.autopilot import toolrouter as tr

WAIT = "python -m fieldkit ship ci-wait 12 --merge"


@pytest.fixture
def trees(tmp_path):
    """An older work folder, the tree that follows every merge, and a folder that holds no Fieldkit code."""
    for name in ("old", "tree"):
        (tmp_path / name / "fieldkit").mkdir(parents=True)
        (tmp_path / name / "fieldkit" / "__main__.py").write_text("", encoding="utf-8")
    (tmp_path / "plain").mkdir()
    return str(tmp_path / "old"), str(tmp_path / "tree").replace("\\", "/"), str(tmp_path / "plain")


def test_a_wait_typed_in_an_older_folder_is_sent_to_the_updated_tree(trees):
    old, tree, plain = trees
    r = tr.wait_refusal(WAIT, old, tree)
    assert r["route"] == "wait-in-an-older-folder" and f'(cd "{tree}" && python -m fieldkit ship ci-wait' in r["example"]
    assert tr.wait_refusal("python -m fieldkit task watch T-1", old, tree)["route"] == "wait-in-an-older-folder"
    assert tr.wait_refusal(f'cd "{old}" && {WAIT}', plain, tree)             # the folder the line moves to counts
    assert tr.wait_refusal(f'"C:/py/python.exe" -P -m fieldkit ship ci-wait 12', old, tree)   # -P is no answer


@pytest.mark.parametrize("line, folder", [
    (WAIT, "tree"),                                      # already there
    (WAIT, "plain"),                                     # no Fieldkit code in this folder: -m takes the installed copy
    ('cd "{tree}" && ' + WAIT, "old"),                   # the line moves there itself
    ("fieldkit ship ci-wait 12 --merge", "old"),         # the program, not `python -m`: it is not this folder's code
    ("python -m fieldkit ship push --auto", "old"),      # not a wait: a push is this folder's own work
    ("echo python -m fieldkit ship ci-wait 12", "old"),  # only named
])
def test_every_other_line_is_left_alone(trees, line, folder):
    old, tree, plain = trees
    where = {"old": old, "tree": tree, "plain": plain}[folder]
    assert tr.wait_refusal(line.replace("{tree}", tree), where, tree) is None


def test_with_no_updated_tree_there_is_nothing_to_say(trees):
    old, _tree, _plain = trees
    assert tr.wait_refusal(WAIT, old, "") is None and tr.wait_rewrite(WAIT, old, "") is None


def test_the_line_is_corrected_and_the_rest_of_it_keeps_its_folder(trees):
    old, tree, plain = trees
    line = f'cd "{old}" && git status ; {WAIT} 2>&1 | tail -8 ; git log -1'
    new = tr.wait_rewrite(line, plain, tree)
    assert new == f'cd "{old}" && git status ; (cd "{tree}" && {WAIT} 2>&1) | tail -8 ; git log -1'
    assert tr.wait_refusal(new, plain, tree) is None                         # the corrected line passes
    assert tr.wait_rewrite(new, plain, tree) is None                         # and is not corrected twice


@pytest.mark.parametrize("line", [
    "echo 12 | " + WAIT,                                 # after a pipe it is not a statement of its own
    WAIT + " &",                                         # in the background
    "FIELDKIT_BUDGET=off " + WAIT,                       # a VAR=value prefix
    "if true; then " + WAIT + "; fi",                    # inside a compound command
    WAIT + " <<EOF\nx\nEOF",                             # a heredoc
    WAIT + "  # toolrouter-ok: testing this folder's own wait",
])
def test_a_line_that_cannot_be_corrected_safely_is_not_touched(trees, line):
    old, tree, _plain = trees
    assert tr.wait_rewrite(line, old, tree) is None


def test_the_router_refuses_and_corrects_through_its_one_door(trees, monkeypatch):
    old, tree, _plain = trees
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: tree)
    assert tr.route(WAIT, old)["route"] == "wait-in-an-older-folder"
    assert tr.rewrite(WAIT, old) == (f'(cd "{tree}" && {WAIT})', "wait-in-an-older-folder")
    assert tr.route(WAIT + "  # toolrouter-ok: this folder's own wait is under test", old) is None
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: None)       # one plain copy
    assert tr.route(WAIT, old) is None


def test_the_updated_tree_is_a_folder_that_exists(tmp_path):
    home = tmp_path / "home"
    inst = home / "Documents" / "Scripts" / "Fieldkit-installed"
    (inst / "fieldkit").mkdir(parents=True)
    (inst / ".git").write_text("gitdir: x", encoding="utf-8")
    env = {"HOME": str(home), "USERPROFILE": str(home)}
    assert tr.updated_tree(env) == str(inst).replace("\\", "/")
    named = tmp_path / "named"
    named.mkdir()
    assert tr.updated_tree(dict(env, FIELDKIT_INSTALLED_DIR=str(named))) == str(named).replace("\\", "/")
    assert tr.updated_tree(dict(env, FIELDKIT_INSTALLED_DIR=str(tmp_path / "gone"))) == str(inst).replace("\\", "/")
