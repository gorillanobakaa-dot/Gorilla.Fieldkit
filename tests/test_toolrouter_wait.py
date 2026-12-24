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
    job = tr.wait_refusal("if true; then python -m fieldkit task watch T-1 --json; fi | tail -3", old, tree)
    assert job["example"] == f'(cd "{tree}" && python -m fieldkit task watch T-1 --json)'      # its own words, to copy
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


OUT = "D:/temp/claude/ab/5ad64502-da63/tasks/b06xusb21.output"


@pytest.mark.parametrize("pause, look", [
    ("sleep 60;", f' cat "{OUT}" | tail -12 | cut -c1-300'),
    ("sleep 60 &&", f" tail -n +3 {OUT}; git status --short | head"),
    ("Start-Sleep -Seconds 60;", ' cat "' + OUT.replace("/", "\\") + '" | tail -3'),
])
def test_a_pause_before_the_own_output_becomes_a_wait_for_its_end(trees, monkeypatch, pause, look):
    _old, tree, plain = trees
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: tree)
    wait = f'(cd "{tree}" && python -m fieldkit wait --until-file "{OUT}" --matches "^\\[(exited|killed)" --timeout 60);'
    assert tr.rewrite(pause + look, plain) == (wait + look, "sleep-to-wait")


@pytest.mark.parametrize("line", [
    "sleep 300",
    "sleep 60; sleep 60; git log --oneline -1",
    "sleep 60 & git log --oneline -1",
    "sleep 60; git log > x.sh; rm -rf /srv/x",           # what is left is refused too
    f"until bash go.sh {OUT}; do sleep 30; done",        # the loop runs a program, it does not only look
    f"until grep -q $(go) {OUT}; do sleep 30; done",
    f"until [ -s {OUT} ]; do sleep 30; go; done",
    f"until [ -s /srv/x ]; do sleep 30; done; cat {OUT}",   # it looks at another file
    f"sleep 60; sleep 60; cat {OUT}",
    f"sleep 60; for i in 1 2; do cat {OUT}; done",
    f"cat {OUT}; sleep 60",                              # the look came first
])
def test_any_other_line_with_a_pause_stays_refused(trees, monkeypatch, line):
    _old, tree, plain = trees
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: tree)
    assert tr.route(line, plain) and tr.rewrite(line, plain) is None


@pytest.mark.parametrize("line, left", [
    ("sleep 60; git log --oneline -1", "git log --oneline -1"),
    ("sleep 100 && git status -sb | head -2; git log -1", "git status -sb | head -2; git log -1"),
])
def test_a_pause_before_any_other_look_is_left_out(trees, monkeypatch, line, left):
    """2026-12-24: each was refused and typed again without the pause: one lost turn, the same look."""
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: None)
    assert tr.rewrite(line, trees[2]) == (left, "sleep-to-wait")


@pytest.mark.parametrize("before, loop, after", [
    ("", f'until [ -s "{OUT}" ]; do sleep 10; done', f'; tail -15 "{OUT}"'),
    (f'f="{OUT}"; ', 'until grep -q "exited with code" "$f" 2>/dev/null; do sleep 10; done', '; tail -6 "$f"'),
    (f'f="{OUT}"; ', 'while ! grep -q "code\\|pull/" "$f" 2>/dev/null; do sleep 10; done', '; cut -c1-500 "$f" | tail -6'),
    ("", f'for i in $(seq 1 55); do [ -s "{OUT}" ] && break; sleep 10; done', f'; tail -8 "{OUT}"'),
])
def test_a_sleeping_loop_on_the_own_output_becomes_a_wait_for_its_end(trees, monkeypatch, before, loop, after):
    """2026-12-24: 7 of the 14 waits still refused in a day were this loop, each a lost turn."""
    _old, tree, plain = trees
    monkeypatch.setattr(tr, "updated_tree", lambda environ=None: tree)
    wait = f'(cd "{tree}" && python -m fieldkit wait --until-file "{OUT}" --matches "^\\[(exited|killed)" --timeout 540)'
    assert tr.rewrite(before + loop + after, plain) == (before + wait + after, "sleep-to-wait")


def test_a_test_file_with_a_push_in_its_text_is_no_push_a_script_is(tmp_path):
    """2026-12-24: editing tests/test_refusals.py was refused as a push by hand, 19 times in three days."""
    (tmp_path / "tests").mkdir()
    for name in ("tests/test_x.py", "tests/test_x.sh", "go.py"):
        (tmp_path / name).write_text("import os\nos.sys" + 'tem("""\ngit ' + 'push origin x\n""")\n', encoding="utf-8")
    for line in ("sed -i s/a/b/ tests/test_x.py", "python edit.py tests/test_x.py", "cat >> tests/test_x.py <<'E'\nx\nE"):
        assert tr.push_repo(line, str(tmp_path)) is None, line
    for line in ("sh tests/test_x.sh", "python go.py tests/test_x.py"):
        assert tr.push_repo(line, str(tmp_path)) is not None, line


def test_a_bar_inside_quotes_does_not_make_a_search_of_the_whole_disk(tmp_path):
    """2026-12-24: 11 of 11 searches refused in a day were `grep "a\\|b" one-file`."""
    for line in ('grep -n "^def \\|^class " fieldkit/proc.py | head -20', "grep -n 'x\\|y' a.py b.py"):
        assert tr.route(line, str(tmp_path)) is None, line
    for line in ('grep -rn "a\\|b" /', 'grep -rn "a\\|b" ~'):
        assert tr.route(line, str(tmp_path))["route"] == "text-search-in-tree", line


def test_the_wait_ends_with_the_command_not_with_the_file(tmp_path):
    from fieldkit.method import wait
    out = tmp_path / "b1.output"
    out.write_text("half way\n", encoding="utf-8")
    end = "^\\[(exited|killed)"
    assert not wait.file_state(out, end)[0] and wait.file_state(out)[0]
    assert not wait.file_state(tmp_path / "none", end)[0]

    def finish(_s):
        out.write_text("half way\n\n[exited with code 0]\n", encoding="utf-8")
    r = wait.wait(path=out, matches=end, sleep=finish)
    assert r["ok"] and r["tries"] == 2
