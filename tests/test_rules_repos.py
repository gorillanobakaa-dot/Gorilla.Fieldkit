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
    gate = ["tools/one_list_check.py", ".github/workflows/one-list.yml",
            "tools/philosophy_check.py", ".github/workflows/philosophy.yml"]      # P77, G11.38: the gates every project gets
    assert rows["A"]["add"] == ["PHILOSOPHY.md", "AGENTS.md", *gate, ".github/workflows/checks.yml"]
    assert rows["B"]["add"] == ["AGENTS.md", *gate]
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


def test_every_project_gets_a_gate_that_is_red_on_a_second_list_and_green_after_the_merge(tmp_path):
    """P77: the stdlib gate a project without Fieldkit runs agrees with `fieldkit plan master check`."""
    import subprocess
    import sys
    d = _setup(tmp_path)
    rr.apply(d, rr.plan(d, d / "repos.txt"))
    a = d / "A"
    subprocess.run(["git", "-C", str(a), "init", "-q"], check=True)
    script = a / "tools" / "one_list_check.py"
    run = lambda: subprocess.run([sys.executable, str(script), str(a)], capture_output=True, text=True).returncode  # noqa: E731
    assert run() == 0
    (a / "TODO.md").write_text("- [ ] one\n", encoding="utf-8")
    assert run() == 3
    (a / "TODO.md").write_text("- [ ] one\n<!-- master-plan: merged -->\n", encoding="utf-8")
    assert run() == 0
    assert "python tools/one_list_check.py" in (a / ".github" / "workflows" / "one-list.yml").read_text(encoding="utf-8")


def test_a_new_project_starts_with_the_gate(tmp_path):
    from fieldkit.project import starter
    r = starter.new("demo", tmp_path, public=True, goal="Sort photos by date")
    assert r["one_list"] == ["tools/one_list_check.py", ".github/workflows/one-list.yml"]
    assert (tmp_path / "demo" / "tools" / "one_list_check.py").is_file()


def test_philosophy_gate_is_red_on_a_foreign_product_or_a_missing_core_and_green_otherwise(tmp_path):
    """G11.38: PHILOSOPHY.md must carry the shared core and name only its own project's product."""
    from fieldkit import philosophy_check as pc
    core = rr.shared_core()
    ok = tmp_path / "Gorilla.Web"
    ok.mkdir()
    (ok / "PHILOSOPHY.md").write_text(core + "\n\n## Gorilla.Web section\n\nA small web reader.\n", encoding="utf-8")
    assert pc.check(ok, "Gorilla.Web") == []
    (ok / "PHILOSOPHY.md").write_text(core + "\n\nBuilt on the Firefox engine.\n", encoding="utf-8")
    assert any("firefox" in f for f in pc.check(ok, "Gorilla.Web"))
    assert pc.check(ok, "gorilla-firefox") == []
    (ok / "PHILOSOPHY.md").write_text("# Philosophy\n\nBe nice.\n", encoding="utf-8")
    assert any("shared core" in f for f in pc.check(ok, "Gorilla.Web"))
    assert pc.main([str(ok), "--name", "Gorilla.Web"]) == 3
    assert pc.check(tmp_path / "none", "x") == ["PHILOSOPHY.md is missing"]
