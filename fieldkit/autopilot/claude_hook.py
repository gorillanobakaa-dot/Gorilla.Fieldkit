# Version: 1.2.0 · updated 26-10-23-18-02
"""Claude Code hook for autopilot runs: the hard lines (hardlines.py) as a deny, and inside a job its budget.

PreToolUse (no argument): Claude Code runs it before every tool call, in every permission mode including
bypassPermissions (https://code.claude.com/docs/en/hooks.md). It reads the call on stdin and, for a hard line,
prints {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
"permissionDecisionReason": ...}}. Inside a job (FIELDKIT_JOB_DIR set by job.py) it also counts the call against the
job's budget and, past 80 % with no fresh HANDOFF.md, or past 100 % of the wall or dollar budget, denies everything
but writing the checkpoint (budget.hook_pre). Everything else gets no output, so the run's own mode decides.
A crash denies (fail closed): the settings file also sets "onFailure": "block" for a timeout.

PostToolUse (--post): inside a job, a one-time message as the job crosses 50 / 80 / 95 % of a budget
(hookSpecificOutput.additionalContext); never denies.
Every decision is appended to <autopilot state>/hook.log.
"""
import json
import os
import sys
import time

# G19.334 (audit W210, owner yes inbox 710): a broken hook still denies, and says what to do about it
ERROR_FIX = ("FIX: the safety check itself broke, not your call. Run `python -m fieldkit.autopilot.claude_hook` by hand "
             "with `{}` on its input to see the error, repair that, then try the call again.")

if not __package__:                                    # started by its path (run.hook_command): this copy's code first,
    sys.path[0] = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # never the work folder's


def _log(hardlines, payload, decision, why):
    try:
        hardlines.STATE.mkdir(parents=True, exist_ok=True)
        with open(hardlines.STATE / "hook.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  claude  {decision.upper():5}  "
                    f"{payload.get('tool_name')}  {why}  {json.dumps(payload.get('tool_input'), ensure_ascii=False)[:300]}\n")
    except OSError:
        pass


def post(stdin=sys.stdin, stdout=sys.stdout):
    from fieldkit.autopilot import budget
    job = os.environ.get("FIELDKIT_JOB_DIR")
    if not job:
        return 0
    try:
        json.load(stdin)
        msg = budget.hook_post(job)
    except Exception as e:  # noqa: BLE001 - a message is a courtesy; never break the run over it
        from fieldkit.autopilot import room
        room.note_failure("budget warning (claude_hook.post)", e)      # G19.333 W209: quiet no more, still fail-open
        return 0
    if msg:
        stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))
    return 0


def main(stdin=sys.stdin, stdout=sys.stdout):
    from fieldkit.autopilot import hardlines, toolrouter
    routed = None
    try:
        payload = json.load(stdin)
        tool, args = payload.get("tool_name"), payload.get("tool_input") or {}
        decision, why = hardlines.decide(tool, args, cwd=payload.get("cwd"),
                                         transcript=payload.get("transcript_path"))   # a mandated push is checked where it runs
        job = os.environ.get("FIELDKIT_JOB_DIR")
        if decision == "allow" and job:
            from fieldkit.autopilot import budget
            stop = budget.hook_pre(job, tool, args, transcript=payload.get("transcript_path"),
                                   read_tool=(tool or "").lower() in hardlines.READ_TOOLS)
            if stop:
                decision, why = "deny", stop
        if decision == "allow":
            routed = toolrouter.verdict(payload)
    except Exception as e:  # noqa: BLE001 - a broken hook must not open the door
        payload, decision, why = {}, "deny", f"autopilot hook error ({e}); denied to be safe. {ERROR_FIX}"
    _log(hardlines, payload, decision, why)
    if decision == "deny":
        # 2026-11-09: the guard's own refusals never reached the refusals ledger, so the v0.9.0 release-ready block
        # (a false positive, hit twice) opened no defect row; the same reason twice now opens one
        from fieldkit import refusals
        ti = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
        refusals.record("guard", why, session=payload.get("session_id"), command=ti.get("command"),
                        readonly=True if (payload.get("tool_name") or "").lower() in hardlines.READ_TOOLS else None)
        stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                        "permissionDecisionReason": why}}))
    elif routed:
        stdout.write(json.dumps(routed))
    return 0


if __name__ == "__main__":
    sys.exit(post() if "--post" in sys.argv[1:] else main())
