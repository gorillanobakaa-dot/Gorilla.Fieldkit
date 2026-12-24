# Version: 1.0.0 · updated 26-10-18-19-10
"""Owner commands are checked before the owner sees them (owner, 2026-10-18: "you were always supposed to give me
the whole path ... a deterministic rule/check")."""
import io
import json

from fieldkit.autopilot import ownercmd


def block(cmd):
    return "Run this:\n\n```powershell\n" + cmd + "\n```\n"


def test_the_command_that_failed_the_owner_is_refused_and_its_fix_passes():
    bad = block(r'& "$env:APPDATA\Claude\claude-code\2.1.299\f0584be0fbaf\claude.exe"')
    good = block(r'cd $HOME; & "$env:APPDATA\Claude\claude-code\2.1.299\f0584be0fbaf\claude.exe"')
    assert any("cd" in p for _, p in ownercmd.check(bad))
    assert ownercmd.check(good) == []


def test_programs_need_full_paths_except_the_path_commands():
    assert ownercmd.check(block(r"cd $HOME\Documents\Gorilla.firefox; python harness\record_decisions.py --write")) == []
    assert ownercmd.check(block(r"cd C:\Tools; claude --version"))           # not on PATH: full path needed
    assert ownercmd.check(block(r"cd $HOME; Get-ChildItem $env:TEMP | Select-Object -First 3")) == []


def test_bash_syntax_is_refused():
    probs = [p for _, p in ownercmd.check(block("cd $HOME; export X=1 && git status"))]
    assert any("&&" in p for p in probs) and any("bash syntax" in p for p in probs)
    assert ownercmd.check(block("cd $HOME; git log $BRANCH"))                 # bash variable
    assert ownercmd.check(block("cd $HOME; $env:BRANCH = 'x'; git log $env:BRANCH")) == []


def test_non_powershell_blocks_are_not_judged():
    assert ownercmd.check("```bash\nls -la && make\n```") == []


def test_the_stop_hook_sends_a_bad_answer_back_once(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "text", "text": block(r'& "$env:APPDATA\Claude\claude.exe"')}]}}) + "\n", encoding="utf-8")
    out = io.StringIO()
    ownercmd.stop_hook(io.StringIO(json.dumps({"transcript_path": str(t), "stop_hook_active": False})), out)
    assert json.loads(out.getvalue())["decision"] == "block"
    again = io.StringIO()
    ownercmd.stop_hook(io.StringIO(json.dumps({"transcript_path": str(t), "stop_hook_active": True})), again)
    assert again.getvalue() == ""                                            # never a loop


def test_fieldkit_commands_are_parsed_against_the_command_tree_before_the_owner_sees_them():
    """G10.5 (owner, 2026-12-10): the owner was handed `fieldkit models allow` with no arguments (usage only)."""
    def probs(cmd):
        return [p for _, p in ownercmd.check(block("cd $HOME; " + cmd))]
    assert any("needs 1 argument" in p for p in probs("python -m fieldkit models allow"))
    assert any("--why" in p for p in probs("python -m fieldkit models allow opus-5-5"))
    assert any("not a known model" in p for p in probs('python -m fieldkit models allow opux --why "x"'))
    assert any("placeholder" in p for p in probs("fieldkit route choose --session-agent claude --session-model MODEL"))
    assert any("unknown verb" in p for p in probs("fieldkit nosuchverb x"))
    assert any("did you mean" in p for p in probs("fieldkit task strat B.md"))
    for good in ('python -m fieldkit models allow opus --why "G9 workers" --hours 24',
                 'fieldkit models allow claude-opus-5-5 --why "G9"',
                 "fieldkit route choose --session-agent claude --session-model opus-5-5 --session-thinking high",
                 'fieldkit inbox add "T" "W"', "fieldkit models allowed"):
        assert probs(good) == [], good


def test_every_cmdargs_entry_names_a_real_command():
    from fieldkit.core import cmdtree
    t = cmdtree.tree()
    for key in cmdtree.args_spec():
        words = key.split()
        assert words[0] in t["v"], key
        node = t["v"][words[0]]
        assert node.get("open") or words[1] in node["v"] or words[1] in node.get("c", []), key


GOOD = r"cd C:\kit; python -m fieldkit models policy sign --days 180"


def _turn(tmp_path, user, answer):
    """A transcript: the user message that started the turn, then the answer."""
    t = tmp_path / "t.jsonl"
    rows = [{"type": "user", "message": {"role": "user", "content": user}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "x"}]}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": answer}]}}]
    t.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return t


def _hook(t, session="worker-1"):
    out = io.StringIO()
    ownercmd.stop_hook(io.StringIO(json.dumps({"transcript_path": str(t), "stop_hook_active": False,
                                               "session_id": session})), out)
    return json.loads(out.getvalue()) if out.getvalue() else None


def test_a_worker_answer_never_leaves_an_owner_step_in_chat_without_an_inbox_item(tmp_path, monkeypatch):
    """G11.33a (owner, 2026-12-10): a command block for the owner in a worker's answer needs an open owner item cited
    as inbox [N]; an automated turn (system blocks only) is not the owner asking."""
    monkeypatch.setattr(ownercmd, "_is_zero", lambda sid: False)
    monkeypatch.setattr("fieldkit.sitrep.owner_items", lambda: {419: {"kind": "hardline"}})
    out = _hook(_turn(tmp_path, "<system-reminder>background task done</system-reminder>", block(GOOD)))
    assert out and out["decision"] == "block" and "inbox" in out["reason"] and "hardline" in out["reason"]
    assert _hook(_turn(tmp_path, "<system-reminder>x</system-reminder>", block(GOOD) + "\nInbox [419].")) is None
    out = _hook(_turn(tmp_path, "finish the job", block(GOOD) + "\nInbox [418]."))
    assert out and "inbox" in out["reason"]                       # 418 is not an open owner item
    assert _hook(_turn(tmp_path, "finish the job", "Done; nothing waits on you.")) is None


def test_the_zero_seat_and_an_owner_who_asked_for_a_command_are_exempt(tmp_path, monkeypatch):
    monkeypatch.setattr("fieldkit.sitrep.owner_items", lambda: {})
    monkeypatch.setattr(ownercmd, "_is_zero", lambda sid: sid == "zero-seat")
    assert _hook(_turn(tmp_path, "status", block(GOOD)), session="zero-seat") is None
    assert _hook(_turn(tmp_path, "status", block(GOOD)), session="worker-1")["decision"] == "block"
    for asked in ("give me the command to sign the policy", "dă-mi comanda pentru semnare", "how do I run the sync?"):
        assert _hook(_turn(tmp_path, asked, block(GOOD))) is None, asked
    assert ownercmd._last_user_text(_turn(tmp_path, "<system-reminder>a</system-reminder> hi", "x")) == "hi"


def test_bare_fieldkit_and_fk_need_no_cd_g14_72():
    """G14.72: fieldkit works from any folder, so a block of only fieldkit/fk commands needs no cd."""
    assert ownercmd.check_block("fieldkit models allowed") == []
    assert ownercmd.check_block("fk what review") == []
    assert any("cd" in p for p in ownercmd.check_block("python x.py"))


def test_transcript_readers_start_at_the_end(tmp_path):
    import json
    from fieldkit.autopilot import ownercmd as oc
    rows = [{"type": "user", "message": {"role": "user", "content": "first"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "a1"}]}},
            {"type": "user", "message": {"role": "user", "content": "second"}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use"}]}},
            {"type": "assistant", "message": {"role": "assistant", "content": "a2 " + "x" * 200000}}]
    f = tmp_path / "t.jsonl"
    f.write_bytes(("\r\n".join(json.dumps(r) for r in rows) + "\r\n").encode())     # a Windows program ends lines with CR LF
    assert oc._last_user_text(str(f)) == "second"
    assert oc._last_assistant_text(str(f)).startswith("a2 ")
    assert [l for l in oc._lines_from_end(str(f)) if l][0] == json.dumps(rows[-1])
