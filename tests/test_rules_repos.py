"""fieldkit rules sync --repos: the shared files reach every other Gorilla checkout, never overwriting (G11.45)."""
from fieldkit import rules_repos as rr


def _setup(tmp_path):
    (tmp_path / "repos.txt").write_text("Gorilla.Fieldkit\nA\nB\nC\n", encoding="utf-8")
    (tmp_path / "A").mkdir()
    b = tmp_path / "B"
    (b / ".github" / "workflows").mkdir(parents=True)
    (b / ".github" / "workflows" / "ci.yml").write_text("x", encoding="utf-8")
    (b / "PHILOSOPHY.md").write_text("mine", encoding="utf-8")
    return tmp_path


def test_plan_lists_only_what_is_missing_and_skips_fieldkit(tmp_path):
    d = _setup(tmp_path)
    rows = {r["repo"]: r for r in rr.plan(d, d / "repos.txt")}
    assert set(rows) == {"A", "B", "C"}
    assert rows["A"]["add"] == ["PHILOSOPHY.md", "AGENTS.md", ".github/workflows/checks.yml"]
    assert rows["B"]["add"] == ["AGENTS.md"]
    assert rows["C"]["state"] == "no-checkout"


def test_apply_writes_and_never_overwrites(tmp_path):
    d = _setup(tmp_path)
    rr.apply(d, rr.plan(d, d / "repos.txt"))
    assert "shared core: begin" in (d / "A" / "PHILOSOPHY.md").read_text(encoding="utf-8")
    assert "fieldkit-core-rules" in (d / "A" / "AGENTS.md").read_text(encoding="utf-8")
    assert "name: checks" in (d / "A" / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    assert (d / "B" / "PHILOSOPHY.md").read_text(encoding="utf-8") == "mine"
    assert not (d / "B" / ".github" / "workflows" / "checks.yml").exists()
    assert all(r["state"] != "gap" for r in rr.plan(d, d / "repos.txt"))


def test_main_exit_code_is_3_on_a_gap_then_0(tmp_path):
    d = _setup(tmp_path)
    assert rr.main(["sync", "--repos", str(d)]) == 3
    rr.main(["sync", "--repos", str(d), "--apply"])
    assert rr.main(["sync", "--repos", str(d)]) == 0


def test_checks_template_runs_on_both_systems_with_the_system_in_the_job_name():
    import yaml
    job = yaml.safe_load(rr.CHECKS_YML)["jobs"]["checks"]
    assert job["name"] == "checks (${{ matrix.os }})"
    assert job["strategy"]["matrix"]["os"] == ["ubuntu-latest", "windows-latest"]
    assert job["runs-on"] == "${{ matrix.os }}"
