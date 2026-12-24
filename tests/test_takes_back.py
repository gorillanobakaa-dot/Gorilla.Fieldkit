"""A branch that writes an old copy of a file over main's newer one is refused before the push (G18.125)."""
import os
import subprocess

import pytest

from fieldkit.method import takesback

OLD = "import os\nimport json\n\ndef save(tmp, path):\n    os.replace(tmp, path)\n    return str(path)\n"
NEW = OLD.replace("    os.replace(tmp, path)", "    heldfile.replace_quiet(tmp, path)")
MINE = "\n\ndef load_once(path):\n    return json.loads(path.read_text())\n"


@pytest.fixture
def repo(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t", GIT_CONFIG_GLOBAL=os.devnull)

    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, env=env)

    def commit(text, message):
        (tmp_path / "a.py").write_text(text, encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-qm", message)

    git("init", "-q", "-b", "main")
    commit(OLD, "first")
    commit(NEW, "fix: quiet swap")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "-qc", "fix/mine")
    return tmp_path, commit


def test_an_old_copy_with_my_edit_is_refused_and_names_the_file(repo):
    root, commit = repo
    commit(OLD + MINE, "feat: load once")
    said = takesback.gate(root)
    assert said and "a.py undoes " in said


def test_the_same_edit_on_the_new_file_passes(repo):
    root, commit = repo
    commit(NEW + MINE, "feat: load once")
    assert takesback.gate(root) is None


def test_a_third_wording_is_an_ordinary_change(repo):
    root, commit = repo
    commit(NEW.replace("replace_quiet(tmp, path)", "replace(tmp, path, reopen=False)"), "fix: louder swap")
    assert takesback.gate(root) is None


def test_a_meant_undo_says_why_and_passes(repo):
    root, commit = repo
    commit(OLD, "fix: back to the plain swap\n\nTakes-back: the quiet swap lost a file on a network drive")
    assert takesback.gate(root) is None
