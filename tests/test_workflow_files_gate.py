"""The gate every repository gets: a script a workflow runs must be in git (three OpenCode releases failed on it)."""
import subprocess

from fieldkit.method import shippreflight as sp


def repo(tmp_path, workflow, ignore="*.sh\n"):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "scripts").mkdir()
    (tmp_path / ".github" / "workflows" / "release.yml").write_text(workflow, encoding="utf-8")
    (tmp_path / ".github" / "scripts" / "check.sh").write_text("exit 0\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text(ignore, encoding="utf-8")
    git("add", "-A")
    return git


def test_an_ignored_script_is_named_with_its_workflow_line(tmp_path):
    git = repo(tmp_path, "jobs:\n  a:\n    run: bash .github/scripts/check.sh x86\n")
    why = sp.workflow_files_gate(tmp_path)
    assert ".github/workflows/release.yml:3 runs .github/scripts/check.sh" in why
    git("add", "-f", ".github/scripts/check.sh")
    assert sp.workflow_files_gate(tmp_path) is None


def test_comments_urls_and_files_made_by_the_workflow_are_not_findings(tmp_path):
    repo(tmp_path, "# bash .github/scripts/old.sh\nrun: curl https://example.com/a/get.sh -o out/get.sh\n")
    assert sp.workflow_files_gate(tmp_path) is None


def test_every_repository_runs_it_even_with_no_list_of_its_own(tmp_path):
    repo(tmp_path, "run: bash .github/scripts/check.sh\n")
    rep = sp.preflight(tmp_path, files=[".gitignore"])
    assert not rep["ok"] and rep["failed"][0]["id"] == "workflow-files" and "git add -f" in sp.refusal(rep)
    assert sp.preflight(tmp_path, files=["README.md"])["ok"]
