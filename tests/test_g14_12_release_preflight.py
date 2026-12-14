"""G14.12: the CRLF check is a preflight stage (before vet and test); a release tag is cloned by default."""
import subprocess
from pathlib import Path

from fieldkit.build import goapp
from fieldkit.core.pipeline import Context, Pipeline

PIPES = Path(goapp.__file__).resolve().parent / "pipelines"
PIPE = PIPES / "gorilla-opencode.yaml"


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _crlf_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / ".gitattributes").write_bytes(b"*.md text eol=lf\n")
    (repo / "go.mod").write_bytes(b"module example.com/hello\n\ngo 1.21\n")
    (repo / "prompt.md").write_bytes(b"one\ntwo\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    (repo / "prompt.md").write_bytes(b"one\r\ntwo\r\n")
    _git(repo, "add", "-u")
    return repo


def test_the_crlf_check_is_a_preflight_stage_that_runs_before_vet_and_test(tmp_path):
    ids = [s["id"] for s in Pipeline.load(PIPE, state_dir=tmp_path / "x", strict=False).stages]
    assert ids.index("preflight") < ids.index("vet") < ids.index("test")
    repo = _crlf_repo(tmp_path)
    ctx = Context(Pipeline.load(PIPE, state_dir=tmp_path / "state", overrides={"src": str(repo), "embed_dirs": ""}, strict=False))
    r = goapp.stage_preflight(ctx)
    assert not r["ok"] and "prompt.md" in r["detail"] and not goapp.verify_preflight(ctx)["ok"]
    ctx.vars["git_ref"] = "HEAD"                                      # the clean clone has LF
    assert goapp.stage_preflight(ctx)["ok"] and goapp.verify_preflight(ctx)["ok"]


def test_a_release_tag_is_cloned_by_default_not_head(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "go.mod").write_bytes(b"module example.com/hello\n\ngo 1.21\n")
    (repo / "main.go").write_bytes(b"package main\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "one")
    tagged = _git(repo, "rev-parse", "HEAD")
    _git(repo, "tag", "v1.0.0")
    (repo / "main.go").write_bytes(b"package main\n// later\n")
    _git(repo, "commit", "-qam", "two")
    head = _git(repo, "rev-parse", "HEAD")
    v = {"version": "v1.0.0", "git_ref_default": "HEAD"}
    assert goapp.release_ref(v, repo) == tagged
    assert goapp.release_ref({"version": "v9.9.9", "git_ref_default": "HEAD"}, repo) == "HEAD"
    assert goapp.release_ref({"git_ref_default": "HEAD"}, repo) == "HEAD"
    assert goapp.release_ref({"version": "v1.0.0"}, repo) == tagged and goapp.release_ref({}, repo) == ""
    assert goapp.release_ref({**v, "git_ref": head}, repo) == head
    ctx = Context(Pipeline.load(PIPE, state_dir=tmp_path / "state",
                                overrides={"src": str(repo), "version": "v1.0.0", "embed_dirs": ""}, strict=False))
    src = goapp._src(ctx)
    assert _git(src, "rev-parse", "HEAD") == tagged and "// later" not in (src / "main.go").read_text()
    assert ctx.vars["git_ref"] == tagged
