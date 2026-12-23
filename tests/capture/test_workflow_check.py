"""G14.15: an offered workflow recipe hands a weak model only safe, typeable steps."""
import yaml

from fieldkit.capture import workflows as WF


def _recipe(cmd, **step):
    s = {"id": "s", "sentence": "Do the thing.", "check": "It is done.", "command": cmd}
    s.update(step)
    return {"id": "recipe-x", "intent": "test", "title": "T", "goal": "G", "accepted": True, "steps": [s]}


def test_shipped_recipes_pass_the_check():
    assert WF.check_all() == []


def test_each_rule_fires_on_its_command():
    for cmd, rule in [("python -m pytest -q", "tests-run-locally"), ("cargo test --release", "heavy-outside-the-guard"),
                      ("git " + "push origin main", "raw-push"), ("gh pr merge 5", "raw-merge-or-release"),
                      ("git tag -f v1", "tag-move"), ("rm -rf build", "permanent-delete"),
                      ("git add -a", "bad-git-flag"), ("go build ./... <N>>&<N>", "garbled-placeholder")]:
        assert rule in {f["rule"] for f in WF.check(_recipe(cmd))}, cmd


def test_raw_push_is_caught_after_a_git_option_too():
    for opt in ("-C /some/dir", "--no-pager", "-c a.b=c", "--git-dir=x"):
        assert "raw-push" in {f["rule"] for f in WF.check(_recipe(f"git {opt} " + "push origin main"))}, opt
    assert "raw-push" not in {f["rule"] for f in WF.check(_recipe("git -C /some/dir status"))}


def test_safe_commands_and_missing_parts():
    for cmd in ("fieldkit guard -- cargo test --release", "fieldkit testcost staged", "git add -A", ""):
        assert WF.check(_recipe(cmd)) == [], cmd
    assert {f["rule"] for f in WF.check(_recipe("ls", check=""))} == {"no-check"}
    assert WF.check(dict(_recipe("rm x"), superseded_by="skills/x")) == []        # historical, never offered


def test_offer_skips_a_recipe_with_an_unsafe_step(tmp_path):
    (tmp_path / "t.yaml").write_text(yaml.safe_dump(_recipe("python -m pytest -q")))
    assert WF.offer_line("run the tests", tmp_path) == ""
    (tmp_path / "t.yaml").write_text(yaml.safe_dump(_recipe("fieldkit testcost staged")))
    assert "recipe-x" in WF.offer_line("run the tests", tmp_path)
