# Version: 1.2.0 · updated 26-12-01-00-30
"""The hard lines in front of every shell command of Gorilla OpenCode and Kiro (FIX-PLAN F0.4, finding 3.1).

Claude Code has claude_hook.py. The other agents had no door: a Qwen run in Gorilla OpenCode created a release, moved
a tag and forced a push because nothing called `hardlines`. This is the same decision, from the same file, for any
agent that can run a command before a shell tool: it reads the call (Kiro / Claude-style JSON on stdin, or
`--command CMD`), asks hardlines.decide and the tool router's search routes, and exits 2 with the reason on stderr for a deny (the code Kiro's preToolUse
hook and an OpenCode plugin both treat as "block"). Anything else exits 0. A crash denies (fail closed).

  python -m fieldkit.autopilot.shell_hook [--command CMD | --tool NAME]   the hook itself
  python -m fieldkit.autopilot.shell_hook --print kiro|opencode  the config that installs it
"""
import json
import shlex
import sys

#: P44: run_shell_command is Gemini CLI's shell, local_shell Codex's; Codex sends the command as a list of words.
SHELL_TOOLS = {"bash", "execute_bash", "shell", "run_command", "powershell", "execute_powershell", "terminal",
               "run_shell_command", "local_shell"}


#: P44: the tool router's search routes, enforced at this boundary too (its other routes stay Claude Code's teaching),
#: and the loop that starts a program per file (owner, 2026-12-07: standard for all agents)
SEARCH_ROUTES = {"recursive-file-search", "text-search-in-tree", "folder-size", "static-file-read",
                 "process-per-file-loop"}
#: P44: these agents' own search tools, refused with the same route as the raw shell search. Their file reading tools
#: stay open: both agents require a read before an edit.
NATIVE_SEARCH = {"grep": "text", "grep_search": "text", "grepsearch": "text", "search_file_content": "text",
                 "glob": "files", "file_search": "files", "filesearch": "files", "ls": "files", "list": "files",
                 "list_directory": "files"}


def verdict(command, cwd=None, tool="Bash", session=None):
    from fieldkit.autopilot import hardlines, toolrouter
    decision, why = hardlines.decide(tool, {"command": command}, cwd=cwd)
    if decision == "deny":                     # a hard line: never passed by `fieldkit override`
        from fieldkit.autopilot import say
        return decision, say.guard_line(why, {"tool_input": {"command": command}})
    routed = toolrouter.route(command, cwd or "", tool)
    if routed and routed["route"] in SEARCH_ROUTES:
        text = toolrouter.message(routed, command)
        if toolrouter.route_passed(command, text, session):      # workflow gate: `fieldkit override tool-router`
            return "allow", ""
        return "deny", text
    return decision, why


def native_refusal(tool):
    """The router's message for a built-in search tool, or None for any other tool."""
    from fieldkit.autopilot import toolrouter
    kind = NATIVE_SEARCH.get(tool.lower())
    if not kind:
        return None
    return toolrouter.message(toolrouter.PFIND_ROUTE if kind == "text" else toolrouter.SIZE_FIND_ROUTE)


def config(agent, python="python"):
    """The hook configuration for `agent` ('kiro' or 'opencode'), as text to put in its config."""
    from fieldkit.autopilot.run import module_hook_command    # G17.86: this copy's file, not the work folder's code
    cmd = module_hook_command("fieldkit.autopilot.shell_hook", python=python)
    if agent == "kiro":     # .kiro/agents/<name>.json "hooks"
        matchers = ["execute_bash", *sorted(NATIVE_SEARCH)]
        return json.dumps({"hooks": {"preToolUse": [{"matcher": m, "command": cmd} for m in matchers]}}, indent=2)
    if agent == "opencode":  # .opencode/plugin/hardlines.js
        return ("export const Hardlines = async ({ $ }) => ({\n"
                "  'tool.execute.before': async (input, output) => {\n"
                f"    if ({json.dumps(sorted(NATIVE_SEARCH))}.includes(input.tool)) {{\n"
                f"      const n = await $`{cmd} --tool ${{input.tool}}`.nothrow().quiet()\n"
                "      throw new Error(n.stderr.toString().trim() || 'search route')\n"
                "    }\n"
                "    if (input.tool !== 'bash') return\n"
                f"    const r = await $`{cmd} --command ${{output.args.command}}`.nothrow().quiet()\n"
                "    if (r.exitCode !== 0) throw new Error(r.stderr.toString().trim() || 'hard line')\n"
                "  },\n})\n")
    raise ValueError(f"unknown agent {agent!r}")


def main(argv=None, stdin=sys.stdin, stderr=sys.stderr):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--print" in argv:
        sys.stdout.write(config(argv[argv.index("--print") + 1]) + "\n")
        return 0
    try:
        cwd = session = None
        if "--tool" in argv:
            why = native_refusal(argv[argv.index("--tool") + 1])
            if why:
                stderr.write(why + "\n")
                return 2
            return 0
        if "--command" in argv:
            command = " ".join(argv[argv.index("--command") + 1:])
        else:
            payload = json.load(stdin)
            tool = str(payload.get("tool_name") or "bash").lower()
            if tool not in SHELL_TOOLS:
                why = native_refusal(tool)
                if why:
                    stderr.write(why + "\n")
                    return 2
                return 0
            ti = payload.get("tool_input") or {}
            command, cwd = ti.get("command") or ti.get("cmd") or "", payload.get("cwd")
            if isinstance(command, list):        # Codex: ["bash", "-lc", "rg x"] is judged as the line it runs
                words = [str(w) for w in command]
                shells = {"bash", "sh", "zsh", "pwsh", "powershell", "cmd"}
                if len(words) == 3 and words[0].rsplit("/", 1)[-1].lower() in shells \
                        and words[1].lower() in {"-c", "-lc", "-command", "/c"}:
                    command = words[2]          # the script the shell runs is what is judged
                else:
                    command = shlex.join(words)
            session = str(payload.get("session_id") or payload.get("sessionId") or "") or None
        decision, why = verdict(command, cwd, session=session)
    except Exception as e:  # noqa: BLE001 - a broken hook must not open the door
        decision, why = "deny", f"hard-line hook error ({e}); denied to be safe"
    if decision == "deny":
        stderr.write(why + "\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
