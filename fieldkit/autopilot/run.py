# Version: 1.2.0 · updated 26-10-23-18-02
"""Autopilot: an unattended agent run with no approval prompts, held by the hard lines and by what it cannot reach.

Owner, 2026-10-18: "we need both Gemini Antigravity and Claude to work automatically and unattended". Two layers:
  1. capability: the run's environment has no GitHub or git credential (GH_CONFIG_DIR is an empty folder, the token
     variables are empty, git's credential helper is off), so publishing fails even if every rule were bypassed;
  2. the hard lines (hardlines.py) through a hook in Claude Code (claude_hook.py) and Antigravity (its guard).
Everything else runs without asking.

    fieldkit autopilot on | off | status       the switch Antigravity's guard reads (on.json)
    fieldkit autopilot stop [why] | resume     the owner's STOP file: only reads until resume
    fieldkit autopilot claude PROMPT [--cwd D] [--max-turns N]   one headless Claude Code run, bypass + hook
        [--job DIR --wall-minutes M --cost-usd X]   (or FIELDKIT_JOB_DIR set): a budgeted job that checkpoints,
                                                    resumes, and exits 75 when paused-resumable (job.py)
"""
import glob
import json
import os
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path

from . import hardlines

ON = hardlines.STATE / "on.json"


def state_dir():
    hardlines.STATE.mkdir(parents=True, exist_ok=True)
    return hardlines.STATE


# A job run (never Zero, which is an interactive session the application compacts) compacts itself at this percent of the
# auto-compact window. Claude Code only lowers its own threshold with it; a value above its default is ignored.
AUTOCOMPACT_PCT = "72"
NO_HELPER = "'credential.helper='"


def isolated_env(base=None):
    """The environment of an autopilot run: no way to authenticate to GitHub or any git remote."""
    env = dict(base if base is not None else os.environ)
    empty = state_dir() / "no-credentials"
    empty.mkdir(exist_ok=True)
    for k in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
        env[k] = ""
    # where gh kept its account before this run hid it: a folder name, not a credential; only fieldkit ship reads it
    # (owner, 2026-10-28, inbox #145: "Yes, ship only")
    env["FIELDKIT_REAL_GH_CONFIG_DIR"] = (base if base is not None else os.environ).get("GH_CONFIG_DIR", "")
    env.update({
        "GH_CONFIG_DIR": str(empty),             # gh finds no hosts.yml, so no account and no keyring lookup
        "GIT_TERMINAL_PROMPT": "0",
        "GCM_INTERACTIVE": "Never",
        "GIT_ASKPASS": "", "SSH_ASKPASS": "",
        # git's credential helpers reset through GIT_CONFIG_PARAMETERS (what `git -c credential.helper=` sets): a
        # NON-empty value. The old GIT_CONFIG_VALUE_0="" vanished on Windows (an empty variable is a deleted one),
        # git then failed on every call ("missing config value GIT_CONFIG_VALUE_0"), the hook's mandate read the
        # repository as "" and refused every `fieldkit ship push` of a headless job (B1, 5 jobs on 2026-10-31)
        "GIT_CONFIG_PARAMETERS": NO_HELPER,
        "FIELDKIT_AUTOPILOT": "1",
    })
    for k in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0"):
        env.pop(k, None)
    return env


def hook_command(name="claude_hook", python=None):
    """The command of a guard hook: the hook FILE of this copy, by its path. `python -m fieldkit.autopilot.NAME` takes
    the code of the folder the session stands in, which for a job is its own work folder. 2026-12-23: a merge left
    conflict marks in one file there, the guard no longer started, and with "block on failure" the job could run
    nothing at all, not even the commands that settle a conflict (4 plan rows lost for the night). A guard is also
    never the code the job is changing."""
    return f'"{python or sys.executable}" "{Path(__file__).resolve().parent / (name + ".py")}"'


def hook_exec(name="claude_hook", python=None, *more):
    """The same guard hook as a program and its argument list (Claude Code's exec form: `command` + `args`). Claude Code
    then starts the program itself; a command STRING is handed to a shell first (Git Bash on Windows, sh elsewhere), one
    more program on every tool call of every worker. 2026-12-30: a worker step started about 12 programs, 4 of them
    shells that only carried a hook command. Proven on this computer with Claude Code 2.1.354 (the hook ran, argv kept)."""
    return {"command": str(python or sys.executable),
            "args": [str(Path(__file__).resolve().parent / (name + ".py")), *more]}


def module_hook_command(module, args="", python=None):
    """The command of a hook MODULE started from this copy by hook_launch.py (G17.86), not by `-m` from the work folder."""
    launch = Path(__file__).resolve().parent / "hook_launch.py"
    return f'"{python or sys.executable}" "{launch}" {module}' + (f" {args}" if args else "")


TIMEOUT_FIX = ("the guard timed out and the call was blocked: retry the call; if it repeats, run the hook command "
               "by hand to see why it is slow")


def settings(path=None):
    """The per-run Claude Code settings: bypass mode, the hard-line hook (blocking on failure), deny rules as a
    second copy of the worst lines. Written fresh each run; ~/.claude/settings.json is not touched."""
    path = Path(path or state_dir() / "claude-autopilot-settings.json")
    data = {
        "permissions": {
            "defaultMode": "bypassPermissions",
            "deny": ["Bash(git push:*)", "Bash(gh release:*)", "Bash(gh pr merge:*)", "Bash(gh repo:*)",
                     "PowerShell(git push:*)", "PowerShell(gh release:*)"],
        },
        "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
            {"type": "command", **hook_exec(), "timeout": 30, "onFailure": "block",
             "statusMessage": "guard check (" + TIMEOUT_FIX + ")"}]}],
                  # the budget messages at 50 / 80 / 95 % (budget.py); silent outside a job (no FIELDKIT_JOB_DIR)
                  "PostToolUse": [{"matcher": "*", "hooks": [
                      {"type": "command", **hook_exec("claude_hook", None, "--post"), "timeout": 30}]}]},
    }
    capture_hooks(data)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def capture_hooks(data):
    """P26: while capture is on, the run's own settings carry the capture hooks too. A worker's hooks must not depend on
    ~/.claude/settings.json being in the state `capture on` left it (a build's `capture off` strips it, a session
    started in that window never had them: 2026-11-10, sessions in the scan's GAP list). Added only when on; a run
    started with capture off has none, and the hook itself records nothing once the switch is off. -> hooks added."""
    try:
        from ..capture import switch
        return switch.add_hooks(data, "claude", sys.executable) if switch.is_on() else 0
    except Exception:  # noqa: BLE001 - capture never stops a job
        return 0


CREDENTIAL_ENV_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_CONFIG_DIR",
                       "GIT_TERMINAL_PROMPT", "GCM_INTERACTIVE", "GIT_ASKPASS", "SSH_ASKPASS", "GIT_CONFIG_COUNT",
                       "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0", "GIT_CONFIG_PARAMETERS", "FIELDKIT_AUTOPILOT")


def workspace(folder=None):
    """A folder to open Claude Code DESKTOP sessions in for unattended work: its .claude/settings.json sets bypass
    mode, the hard-line hook and (through "env") the same credential removal as `claude()`. Sessions opened anywhere
    else are untouched. -> the settings path."""
    folder = Path(folder or Path.home() / "Documents" / "Autopilot")
    (folder / ".claude").mkdir(parents=True, exist_ok=True)
    data = json.loads(settings().read_text(encoding="utf-8"))
    iso = isolated_env({})
    data["env"] = {k: iso[k] for k in CREDENTIAL_ENV_KEYS if k in iso}
    data["env"]["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    p = folder / ".claude" / "settings.json"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    readme = folder / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Autopilot\n\nOpen a Claude Code session in this folder for unattended work (no approval prompts).\n"
            "The hard lines still hold: no push or publish, no deletes outside scratch, no changes to guards, rules,\n"
            "the build harness, leak-gate allowlists or the decision register, no owner approvals, no credential files.\n"
            "GitHub is unreachable from here: publish afterwards with `fieldkit publish`.\n"
            "Stop everything: `fieldkit autopilot stop`.\n", encoding="utf-8")
    return p


def claude_exe():
    """Claude Code: on PATH, else the newest copy the desktop app ships (%APPDATA%\\Claude\\claude-code)."""
    found = shutil.which("claude")
    if found:
        return found
    # 2026-10-28: the VAIO's link listener (started at logon, a short PATH) refused two `task start --on peer` with
    # "claude found: not on PATH" while claude ran there. The installers' own places come next, on every system.
    home = Path.home()
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    for c in (home / ".local" / "bin" / exe, home / ".claude" / "local" / exe, home / ".npm-global" / "bin" / exe,
              Path("/usr/local/bin/claude"), Path("/opt/homebrew/bin/claude"), Path("/usr/bin/claude")):
        if (sys.platform == "win32") == c.name.endswith(".exe") and c.is_file() and os.access(c, os.X_OK):
            return str(c)
    nvm = sorted(glob.glob(str(home / ".nvm" / "versions" / "node" / "*" / "bin" / "claude")))
    if nvm and sys.platform != "win32":
        return nvm[-1]
    # the desktop app is an MSIX package: what it writes to %APPDATA% really lives in its package folder, and only
    # processes inside the package see the redirected path (2026-10-18: the owner's PowerShell could not find the
    # %APPDATA% path this session saw). The package folder is real for everyone, so it comes first.
    cands = glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages", "Claude_*", "LocalCache",
                                   "Roaming", "Claude", "claude-code", "*", "*", "claude.exe"))
    cands = cands or glob.glob(os.path.join(os.environ.get("APPDATA", ""), "Claude", "claude-code", "*", "*", "claude.exe"))
    key = lambda p: [int(x) if x.isdigit() else 0 for x in Path(p).parent.parent.name.split(".")]
    if cands:
        return max(cands, key=key)
    # last: the one finder (peers/agentfind.py): the running process's own file and the other known places, checked
    # with `--version` ("Claude Code"), so a desktop-bundled copy outside PATH is still found (owner, 2026-10-31)
    try:
        from ..peers import agentfind
        return agentfind.find_path("claude")
    except Exception:  # noqa: BLE001 - the finder never breaks a start
        return None


def paste_command(exe=None):
    """The owner-pasteable PowerShell line that starts Claude Code from its real path (ownercmd rules)."""
    exe = exe or claude_exe()
    if not exe:
        return None
    local = os.environ.get("LOCALAPPDATA", "")
    shown = "$env:LOCALAPPDATA" + exe[len(local):] if local and exe.lower().startswith(local.lower()) else exe
    return f'cd $HOME; & "{shown}"'


def logged_in(run=fkproc.run):
    """True / False / None (unknown): one tiny headless call; 'Not logged in' answers at once and costs nothing."""
    exe = claude_exe()
    if not exe:
        return None
    try:
        r = run([exe, "-p", "reply with the word ok", "--max-turns", "1", "--output-format", "json"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (r.stdout or "") + (r.stderr or "")
    if "not logged in" in text.lower() or "/login" in text:
        return False
    return r.returncode == 0


def login(popen=fkproc.Popen):
    """Open Claude Code in its own console window so the owner can type /login there (one time per machine).
    -> {ok, command, say}. The window is the owner's; nothing is typed into it for them."""
    exe = claude_exe()
    if not exe:
        return {"ok": False, "why": "no Claude Code executable found (is the Claude desktop app installed?)"}
    say = ("A window titled Claude Code opens. Inside it, at Claude's own prompt (not PowerShell's), type /login "
           "and press Enter; sign in in the browser; then close the window.")
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10)
        p = popen([exe], cwd=str(Path.home()), creationflags=flags)
    else:
        p = popen(["x-terminal-emulator", "-e", exe], cwd=str(Path.home()))
    return {"ok": True, "pid": p.pid, "exe": exe, "command": paste_command(exe), "say": say}


def claude_cmd():
    """The command that starts Claude Code: FIELDKIT_CLAUDE_EXE (a test's fake claude; a .py runs under this
    Python) or the real executable."""
    fake = os.environ.get("FIELDKIT_CLAUDE_EXE")
    if fake:
        return [sys.executable, fake] if fake.endswith(".py") else [fake]
    exe = claude_exe()
    return [exe] if exe else None


def kill_tree(pid):
    """Stop a process and every process it started, by PID (never by name: the owner runs the same programs).
    It sees LIVE children only: a grandchild whose parent already died is invisible here (FM-1). New code starts
    processes in a container (fieldkit/core/contain.py), which also stops those."""
    import psutil
    procs = fkproc.tree(pid)[::-1]
    for p in procs:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=10)
    return [p.pid for p in procs]


IDLE_MINUTES = 10                     # FM-9: no output and no CPU for this long is SAID once (contain.run, 'left running, slow is not stuck'); nothing is stopped on silence alone, only the wall deadline or a spinning process (proof) ends a run


def parse_result(text):
    """Claude Code's answer: one JSON object (--output-format json) or the "result" event of stream-json."""
    try:
        r = json.loads(text)
        if isinstance(r, dict) and r.get("type") in (None, "result"):
            return r
    except (ValueError, TypeError):
        pass
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("type") == "result":
            return r
    return None


def claude(prompt, cwd=None, max_turns=10000, timeout=None, env_extra=None, resume=None, model=None,
           popen=fkproc.Popen, idle_minutes=None, role="worker", effort=None):
    """One headless Claude Code run in autopilot (bypass mode + the hard-line hook, no credential).
    max_turns 10000 (owner 2026-10-22; 40 ended the first night run's job 2 mid-mutate). timeout = the job's wall
    budget in seconds (None: no limit; the hidden 7200 s is gone): on expiry the whole process tree is killed by
    PID and the result says timed_out. resume = a session id to continue (claude --resume). A long prompt goes on
    stdin (the Windows command line holds 32k characters)."""
    cmd = claude_cmd()
    missing = not cmd
    cmd = cmd or ["claude"]
    fk_root = str(Path(__file__).resolve().parents[2])
    env = isolated_env()
    env["PYTHONPATH"] = fk_root + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE", AUTOCOMPACT_PCT)   # owner 2026-11-16: job sessions compact at ~72%
    env.update(env_extra or {})
    # The prompt always goes on stdin, never argv: a prompt starting with "-" (a link brief opens with its "---" fence)
    # was read by claude as an unknown option and the run died at once (2026-10-22, funny.gorilla); argv also caps it
    # at Windows' 32k command line. (Kept when the long-horizon runner, which sent short prompts in argv, merged in.)
    via_stdin = True
    args = cmd + ["-p"] + ([] if via_stdin else [prompt]) + [
        "--settings", str(settings()), "--permission-mode", "bypassPermissions",
        "--max-turns", str(max_turns), "--output-format", "stream-json", "--verbose"]
    if resume:
        args += ["--resume", resume]
    if not effort and role == "worker":         # docs/MODEL-EFFORT-STRATEGY.md G2: a coder starts at low, never the CLI default
        effort = "low"
    if effort:                                  # fieldkit escalate: low first, high on a fresh retry
        args += ["--effort", str(effort)]
    # Spawn-time guard (lifecycle/models.py): the model flag and ANTHROPIC_MODEL are checked and rewritten; a headless
    # run naming none gets the cheap default; a premium or unknown model is refused (and logged) without a signed allow.
    from ..lifecycle import models
    try:
        args, env = models.guard_launch(args + (["--model", model] if model else []), env, role, "autopilot")
    except models.Refused as e:
        return {"ok": False, "rc": 1, "why": f"model refused: {e}", "refused": True}
    if missing:  # after the guard: a premium model is refused even where no executable exists (CI)
        return {"ok": False, "why": "no Claude Code executable found"}
    # I10 (counsel path 1, lifecycle/counsel.py): the worker gets Claude Code's own advisor, the next usable rung above
    # its model, so a hard decision is asked up the ladder in this session instead of failing the whole job. A launch
    # the CLI refuses because of the advisor is retried once without it (journaled): an advisor never stops a job.
    from ..lifecycle import counsel
    worker = next((args[i + 1] for i, x in enumerate(args[:-1]) if x == "--model"), None)
    args, advisor, adv_why = counsel.launch_args(args, env)
    # In a container (fieldkit/core/contain.py): the timeout stops the WHOLE tree, orphans included, output goes to
    # files (a leftover child can never hold a pipe open), and what the run leaves behind is stopped when it ends.
    # stream-json makes progress visible: no output and no CPU for idle_minutes is a STALL (FM-9, 2026-10-26: a relief
    # run sat 90 min and returned rc 124 with empty output); it is stopped, its tail kept, the ROOM told.
    from ..core import contain, liveness
    idle = float(os.environ.get("FIELDKIT_IDLE_MINUTES") or idle_minutes or IDLE_MINUTES) * 60
    label = f"claude {Path(cwd or os.getcwd()).name}"
    t0 = time.time()
    own = liveness.beacon("autopilot", Path(cwd or os.getcwd()).name, label).start() if liveness.current() is None \
        else None
    try:
        o = contain.run(args, label=label, deadline_s=timeout, cwd=cwd or os.getcwd(), env=env,
                        stdin_text=prompt if via_stdin else None, popen=popen, idle_s=idle)
        if advisor and not o.timed_out and counsel.advisor_rejected(o.rc, o.out, o.err):
            counsel.journal("advise", model=advisor, author=worker, outcome="rejected",
                            why=f"the CLI refused --advisor {advisor}: {((o.err or '') + (o.out or ''))[-160:]}")
            adv_why = f"--advisor {advisor} refused by the CLI; ran without it"
            args, advisor = counsel.drop_advisor(args), None
            o = contain.run(args, label=label, deadline_s=timeout, cwd=cwd or os.getcwd(), env=env,
                            stdin_text=prompt if via_stdin else None, popen=popen, idle_s=idle)
    finally:
        if own:
            own.close()
    calls = counsel.advisor_calls(o.out) if advisor else 0
    counsel.journal("advise", model=advisor or "", author=worker, outcome="on" if advisor else "off", why=adv_why,
                    calls=calls, seconds=round(time.time() - t0))
    so, se, timed_out = o.out, o.err, o.timed_out
    out = {"ok": o.rc == 0 and not timed_out, "rc": 124 if timed_out else o.rc,
           "seconds": round(time.time() - t0), "timed_out": timed_out, "advisor": advisor, "advisor_calls": calls}
    if o.stalled:
        out["stalled"] = True
        out["why"] = o.why
    if o.tail_file:
        out["tail_file"] = o.tail_file
    if o.leftovers:
        out["leftovers_stopped"] = o.leftovers
    r = parse_result(so)
    if r is not None:
        out["result"] = r
    if r is None or not out["ok"]:
        out["stdout"] = (so or "")[-2000:]
    out["stderr"] = (se or "")[-1000:]
    return out


def antigravity_exe():
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "Antigravity.exe"
    if cand.is_file():
        return str(cand)
    w = shutil.which("antigravity")
    if w:
        return w
    from ..peers import agentfind
    return agentfind.find_path("antigravity")


def agent_exe(agent: str) -> str | None:
    if agent == "claude":
        return claude_exe()
    if agent == "antigravity":
        return antigravity_exe()
    w = shutil.which(agent)
    if w:
        return w
    from ..peers import agentfind
    return agentfind.find_path(agent)


def antigravity(popen=fkproc.Popen, psutil=None, model=None, thinking=None, cwd=None):
    """Start Antigravity Desktop IDE for an autopilot run on Windows or Linux: the guard's autopilot mode on, and the
    app started with no GitHub or git credential in its environment (its terminals inherit it)."""
    if psutil is None:
        import psutil
    from ..lifecycle import models
    avail_ok, avail_why = models.agent_availability("antigravity", probe=True)
    if not avail_ok:
        return {"ok": False, "refused": True, "why": avail_why}
    exe = antigravity_exe()
    if not exe:
        return {"ok": False, "why": "Antigravity not found"}
    open_ = [p.pid for p in psutil.process_iter(["name"])
             if (p.info.get("name") or "").lower() in ("antigravity.exe", "antigravity")]
    if open_:
        return {"ok": False, "why": f"Antigravity is open (PID {open_[0]}): close it first, then run this again; "
                                    "an open instance keeps its environment, credential included"}
    switch(True, "antigravity autopilot")
    env = isolated_env()
    if sys.platform.startswith("linux"):
        from ..app import start as app_start
        env.update(app_start.linux_gui_env(env))
    if model:
        env["AGY_MODEL"] = str(model)
    if thinking:
        env["AGY_THINKING_LEVEL"] = str(thinking)
    argv = [exe] + ([str(cwd)] if cwd else [])
    if sys.platform == "win32":
        p = popen(argv, env=env, creationflags=fkproc.BACKGROUND, close_fds=True)
    else:
        p = popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  start_new_session=True)
    return {"ok": True, "pid": p.pid, "autopilot": True, "agent": "antigravity", "model": model, "thinking": thinking,
            "note": "the guard's autopilot mode is on; `fieldkit autopilot off` returns it to normal"}


def agent_run(agent, prompt, cwd=None, timeout=None, env_extra=None, model=None, thinking=None,
              popen=fkproc.Popen, idle_minutes=None, role="worker", require_explicit=True, max_turns=None):
    """Run any supported coding agent (`antigravity`, `agy`, `gemini`, `codex`, `gorilla-opencode`, `claude`) with
    explicit model and thinking level, guarded by the multi-agent quota/block guard and the spend guard."""
    from ..lifecycle import models
    chk = models.validate_agent_choice(agent=agent, model=model, thinking=thinking, require_explicit=require_explicit,
                                       role=role, origin="autopilot")
    if not chk["ok"]:
        return {"ok": False, "rc": 2 if chk.get("needs_choice") else 1, "why": chk["why"], "refused": True,
                "needs_choice": chk.get("needs_choice", False), "prompt": chk.get("prompt", models.CHOICE_PROMPT)}
    ag = chk["agent"]
    chosen_model = chk["model"]
    chosen_thinking = chk["thinking"]
    if ag == "claude":
        return claude(prompt, cwd=cwd, max_turns=max_turns or 10000, timeout=timeout,
                      env_extra={**(env_extra or {}), "CLAUDE_THINKING_LEVEL": chosen_thinking},
                      model=chosen_model, popen=popen, idle_minutes=idle_minutes, role=role)
    # Headless Antigravity runs through the `agy` CLI (`antigravity` itself is the GUI IDE binary).
    exe = (agent_exe("agy") or agent_exe("antigravity")) if ag in ("agy", "antigravity") else agent_exe(ag)
    if not exe:
        return {"ok": False, "rc": 1, "why": f"no {ag} executable found on this machine"}
    fk_root = str(Path(__file__).resolve().parents[2])
    env = isolated_env()
    env["PYTHONPATH"] = fk_root + os.pathsep + env.get("PYTHONPATH", "")
    env["FIELDKIT_AGENT"] = ag
    env["FIELDKIT_MODEL"] = chosen_model
    env["FIELDKIT_THINKING"] = chosen_thinking
    env.update(env_extra or {})
    if ag in ("agy", "antigravity"):
        env["AGY_MODEL"] = chosen_model
        env["AGY_THINKING_LEVEL"] = chosen_thinking
        args = [exe, "--output-format", "stream-json", "--mode", "auto",
                "--dangerously-skip-permissions", "--model", chosen_model, "--effort", chosen_thinking,
                f"--print={prompt}"]
    elif ag == "gemini":
        env["GEMINI_MODEL"] = chosen_model
        args = [exe, "--model", chosen_model, "--approval-mode", "yolo", "--output-format", "stream-json"]
    elif ag == "codex":
        env["OPENAI_MODEL"] = chosen_model
        args = [exe, "exec", "--model", chosen_model, "-c", f'model_reasoning_effort="{chosen_thinking}"', "-"]
    elif ag == "gorilla-opencode":
        env["OPENCODE_MODEL"] = chosen_model
        env["OPENCODE_THINKING"] = chosen_thinking
        try:                                       # G14.24: a local model is loaded with this host's right settings first
            from ..lifecycle import tune
            tune.prepare_for_launch(chosen_model)
        except Exception:
            pass
        args = [exe, "-q", "-f", "json", "-c", str(cwd or os.getcwd()), "-p", prompt]
    else:
        return {"ok": False, "rc": 1, "why": f"unsupported agent {ag!r}"}
    from ..core import contain, liveness
    idle = float(os.environ.get("FIELDKIT_IDLE_MINUTES") or idle_minutes or IDLE_MINUTES) * 60
    label = f"{ag} {Path(cwd or os.getcwd()).name}"
    t0 = time.time()
    own = liveness.beacon("autopilot", Path(cwd or os.getcwd()).name, label).start() if liveness.current() is None else None
    try:
        o = contain.run(args, label=label, deadline_s=timeout, cwd=cwd or os.getcwd(), env=env,
                        stdin_text="" if ag in ("agy", "antigravity", "gorilla-opencode") else prompt, popen=popen, idle_s=idle)
    finally:
        if own:
            own.close()
    return {
        "ok": o.rc == 0 and not o.timed_out,
        "rc": 124 if o.timed_out else o.rc,
        "agent": ag,
        "model": chosen_model,
        "thinking": chosen_thinking,
        "seconds": round(time.time() - t0),
        "timed_out": o.timed_out,
        "stdout": (o.out or "")[-2000:],
        "stderr": (o.err or "")[-1000:],
    }


def switch(on, why=""):
    if on:
        state_dir()
        ON.write_text(json.dumps({"on": True, "since": time.strftime("%Y-%m-%d %H:%M:%S"), "why": why}), encoding="utf-8")
    elif ON.exists():
        ON.unlink()
    return status()


def stop(why="the owner said stop"):
    state_dir()
    hardlines.STOP_FILE.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {why}\n", encoding="utf-8")
    return status()


def resume():
    if hardlines.STOP_FILE.exists():
        hardlines.STOP_FILE.unlink()
    return status()


def status():
    return {"autopilot": ON.exists(), "stopped": hardlines.STOP_FILE.exists(),
            "stop_reason": hardlines.STOP_FILE.read_text(encoding="utf-8").strip() if hardlines.STOP_FILE.exists() else "",
            "state": str(hardlines.STATE), "claude": claude_exe()}
