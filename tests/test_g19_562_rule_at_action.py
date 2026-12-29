"""G19.562: a refusal names the don't rule that fits the file or command at hand (id and its do line)."""
from fieldkit.method import mistakes, shippreflight

RULES = [
    {"id": "loop.a-lock-names-its-process", "dont": "x", "do": "write the PID in the lock", "cost": "c", "proof": "p"},
    {"id": "ci.a-push-names-the-next-command", "dont": "refuse a push with no next step", "do": "say the exact next command",
     "cost": "c", "proof": "p"},
]


def test_a_file_and_a_command_each_get_their_rule():
    assert mistakes.rule_at("changed fieldkit/lifecycle/a-lock-names-its-process.py", RULES) == \
        "RULE loop.a-lock-names-its-process: write the PID in the lock"
    assert mistakes.rule_at("fieldkit ship push --auto", RULES) == ""      # no rule names `ship push` here
    rules = RULES + [{"id": "ci.ship-push-says-next", "dont": "d", "do": "print NEXT after ship push", "cost": "c", "proof": "p"}]
    assert mistakes.rule_at("fieldkit ship push --auto", rules) == "RULE ci.ship-push-says-next: print NEXT after ship push"
    assert mistakes.rule_at("nothing to see", rules) == ""


def test_the_push_refusal_carries_the_rule(monkeypatch):
    monkeypatch.setattr(mistakes, "dont_load", lambda path=None: RULES)
    rep = {"failed": [{"id": "g1", "what": "w", "said": "bad: fieldkit/x/a-lock-names-its-process.py", "fix": "do it"}]}
    msg = shippreflight.refusal(rep)
    assert "RULE loop.a-lock-names-its-process: write the PID in the lock" in msg and "FIX: do it" in msg


def test_the_tool_router_refusal_carries_the_rule(monkeypatch):
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(mistakes, "dont_load", lambda path=None: RULES)
    call = {"tool_name": "Edit", "tool_input": {"file_path": "fieldkit/x/a-lock-names-its-process.py"}}
    assert toolrouter._rule_line(call) == "\nRULE loop.a-lock-names-its-process: write the PID in the lock"


def test_with_rule_appends_the_rule_to_the_reason(monkeypatch):
    from fieldkit.autopilot import toolrouter
    monkeypatch.setattr(mistakes, "dont_load", lambda path=None: RULES)
    call = {"tool_name": "Edit", "tool_input": {"file_path": "fieldkit/x/a-lock-names-its-process.py"}}
    assert toolrouter._with_rule("REFUSED", call).startswith("REFUSED\nRULE loop.a-lock")
