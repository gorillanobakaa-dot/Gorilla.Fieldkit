"""G15.26: a brief for a small model is checked, and a refused push says how to write it (Hydrogen Low, 2026-12-16)."""
import pytest

from fieldkit.autopilot import hardlines as hl
from fieldkit.autopilot import say
from fieldkit.lifecycle import pushhint, smallbrief

GOOD = """# Fix the typo in docs/a.md
Plan item: G15.26 (small model briefs)
1. Run `fieldkit task status`
2. Edit C:/work/repo/docs/a.md
3. Run `fieldkit ship push --auto` in the branch of PR 12 (update its branch, never a new branch)
IF REFUSED: copy the refusal text into your report and go to the next step. Never invent another way.
"""
JOINED = "git add -A && git commit -m x && fieldkit ship push --auto"


class ClosedDoor:
    def in_force(self):
        return False

    def decide(self, *a, **kw):
        return "deny", "no mandate (test)", None

    def log(self, *a, **kw):
        pass


def test_a_good_brief_passes():
    assert smallbrief.check(GOOD) == []


@pytest.mark.parametrize("bad, word", [
    (GOOD.replace("2. Edit C:/work/repo/docs/a.md", "2. Run `git add -A && git commit -m x`"), "two commands"),
    (GOOD.replace("2. Edit C:/work/repo/docs/a.md", "2. Run `fieldkit task status` `git status`"), "two commands"),
    (GOOD.replace("Run `fieldkit ship push --auto`", "Push the changes"), "without the exact command"),
    (GOOD.replace(" in the branch of PR 12 (update its branch, never a new branch)", " for PR 12"), "PR without"),
    (GOOD.replace("IF REFUSED:", "Note:"), "IF REFUSED"),
])
def test_a_bad_small_brief_fails(bad, word):
    found = smallbrief.check(bad)
    assert found and any(word in m for _, m in found), found


def test_the_hydrogen_brief_of_2026_12_16_fails():
    brief = f"# Push\n1. Run `{JOINED}`\n2. Then open a new branch for PR 40\n"
    found = " ".join(m for _, m in smallbrief.check(brief))
    assert "two commands" in found and "IF REFUSED" in found and "PR without" in found


def test_small_models_are_marked_and_get_the_rules_block():
    for m in ("claude-haiku-5-5", "gemini-4-hydrogen-low", "Gemini-3.8-Flash", "qwen3-coder", "local"):
        assert smallbrief.is_small(m), m
    for m in ("sonnet", "opus", "gemini-4-carbon", "", None):
        assert not smallbrief.is_small(m), m
    once = smallbrief.with_rules("# x\n")
    assert "IF REFUSED" in once and smallbrief.with_rules(once) == once


def test_the_rules_block_itself_passes_the_check():
    assert smallbrief.check(smallbrief.with_rules("# job\n1. Run `fieldkit task status`\n")) == []


def test_the_hint_for_a_joined_push_says_the_push_is_allowed_and_the_exact_line():
    h = pushhint.hint(JOINED)
    assert "The push itself is allowed" in h and h.endswith("fieldkit ship push --auto")
    assert pushhint.hint("fieldkit ship push --auto") == ""
    assert pushhint.hint("fieldkit ship push --auto 2>&1") == ""
    assert "raw git push" in pushhint.hint("git push origin main")
    assert pushhint.hint("ls -la") == ""
    assert "NEW PR" in pushhint.new_pr_hint("job-x", 40) and "PR 40" in pushhint.new_pr_hint("job-x", 40)


def test_the_guard_still_refuses_a_joined_and_a_raw_push_and_teaches_the_fix():
    for cmd in (JOINED, "git push origin main", "cd /w/repo; fieldkit ship push --auto"):
        v, why = hl.decide("Bash", {"command": cmd}, door=ClosedDoor())
        assert v == "deny", cmd                               # the hard line is intact
        line = say.guard_line(why, {"tool_input": {"command": cmd}})
        assert "fieldkit ship push --auto" in line and "allowed" in line, line
        assert "owner's job" not in line


def test_antigravity_refusal_names_the_fix(monkeypatch, tmp_path):
    from pathlib import Path
    from fieldkit.antigravity import hooks
    scope = {"__name__": "guard_under_test", "__file__": str(tmp_path / "guard.py")}
    exec(compile(hooks.GUARD_TEMPLATE.replace("__CONFIGURED_ROOT__", "None"), "guard.py", "exec"), scope)  # noqa: S102
    scope["FIELDKIT"] = str(Path(pushhint.__file__).resolve().parents[2])
    scope["AUTOPILOT_ON"] = str(tmp_path / "none")
    scope["toolroute"] = lambda payload: None
    v, why = scope["decide"]({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin x"}}},
                             ctx_state_path=str(tmp_path / "c"))
    assert v == "deny" and "fieldkit ship push --auto" in why


def test_the_signatures_know_both_failures():
    import yaml
    from pathlib import Path
    f = Path(pushhint.__file__).parents[1] / "build" / "signatures" / "agent-shell.yaml"
    ids = {s["id"] for s in yaml.safe_load(f.read_text(encoding="utf-8"))["signatures"]}
    assert {"push-joined-refused", "push-new-branch-new-pr"} <= ids
