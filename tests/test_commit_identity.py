"""R9: a commit whose author or committer email is not on the allow list is refused (it would be credited to a stranger)."""
import subprocess
import sys
from pathlib import Path

from fieldkit.method import identity

OWNER = "279212134+gorillanobakaa-dot@users.noreply.github.com"


def _repo(tmp_path, email):
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=x", "-c", f"user.email={email}",
                    "commit", "--allow-empty", "-q", "-m", "a"], check=True, capture_output=True)
    return tmp_path


def test_a_placeholder_email_is_refused(tmp_path):
    found = identity.check_range(_repo(tmp_path, "your-email@example.com"), "HEAD")
    assert found and "your-email@example.com" in found[0]
    assert "FIX" in identity.message(found)


def test_the_made_up_noreply_and_claude_are_refused():
    for bad in ("noreply@users.noreply.github.com", "noreply@anthropic.com", "renoschubert@example.com", ""):  # privacy-scan: allow
        assert not identity.is_allowed(bad), bad


def test_the_owner_noreply_and_named_bots_pass(tmp_path):
    assert identity.check_range(_repo(tmp_path, OWNER), "HEAD") == []
    for ok in (OWNER, "noreply@github.com", "build-harness@localhost", "fieldkit@localhost"):  # privacy-scan: allow
        assert identity.is_allowed(ok), ok


def test_config_check_follows_the_email_a_commit_would_carry(tmp_path, monkeypatch):
    monkeypatch.delenv("GIT_AUTHOR_EMAIL", raising=False)
    monkeypatch.delenv("GIT_COMMITTER_EMAIL", raising=False)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")        # a GitHub clone, without touching any remote
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "remote.origin.url")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "https://github.com/x/y.git")
    r = _repo(tmp_path, OWNER)
    subprocess.run(["git", "-C", str(r), "config", "user.email", "your-email@example.com"], check=True)
    assert "your-email@example.com" in identity.check_config(r)
    subprocess.run(["git", "-C", str(r), "config", "user.email", OWNER], check=True)
    assert identity.check_config(r) == ""


def test_the_gate_refuses_a_branch_with_a_stranger_commit(tmp_path):
    r = _repo(tmp_path, "your-email@example.com")
    subprocess.run(["git", "-C", str(r), "update-ref", "refs/remotes/origin/main", "HEAD"], check=True)
    subprocess.run(["git", "-C", str(r), "-c", "user.name=x", "-c", "user.email=your-email@example.com",
                    "commit", "--allow-empty", "-q", "-m", "b"], check=True, capture_output=True)
    assert "REFUSED" in (identity.gate(r) or "")


def test_push_check_reports_a_stranger_commit(tmp_path):
    r = _repo(tmp_path, "your-email@example.com")
    subprocess.run(["git", "-C", str(r), "-c", "user.name=x", "-c", "user.email=your-email@example.com",
                    "commit", "--allow-empty", "-q", "-m", "b"], check=True, capture_output=True)
    p = subprocess.run([sys.executable, "-m", "fieldkit", "privacy", "push-check", str(r), "--range", "HEAD~1..HEAD"],
                       capture_output=True, text=True, cwd=str(Path(__file__).resolve().parents[1]))
    assert p.returncode == 3 and "(commit identity)" in p.stdout, p.stdout + p.stderr
