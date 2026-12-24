"""The tool router (2026-10-18): hand-rolled scans are refused with the harness tool's command; ordinary commands
and the tools themselves pass; an override must say why."""
import io
import json

import pytest

from fieldkit.autopilot import toolrouter as tr


@pytest.mark.parametrize("cmd,route", [
    ('Get-ChildItem -Path "C:\\Program Files" -Recurse -Filter vctip.exe', "recursive-file-search"),
    ("gci C:\\ -r -fi *.log", "recursive-file-search"),
    ("dir C:\\Users /s /b vctip.exe", "recursive-file-search"),
    ("find / -name vctip.exe 2>/dev/null", "recursive-file-search"),
    ("where /r C:\\ vctip.exe", "recursive-file-search"),
    ("du -sh ~", "folder-size"),
    ("robocopy C:\\ D:\\b /L /E /BYTES", "folder-size"),
    ("(Get-ChildItem x -File | Measure-Object -Property Length -Sum).Sum", "folder-size"),
    ("findstr /s /i telemetry *.py", "text-search-in-tree"),
])
def test_hand_rolled_scans_are_routed_to_the_tool(cmd, route):
    r = tr.route(cmd)
    assert r and r["route"] == route and ("fieldkit" in r["example"] or "pfind" in r["example"])


@pytest.mark.parametrize("cmd", [
    "git status --short",
    "ls -la /c/Users",
    "python -m fieldkit size find --name vctip.exe --type f C:/",
    "Get-ChildItem -Recurse x  # toolrouter-ok: a 3-file fixture folder in a test",
])
def test_ordinary_commands_and_the_tools_pass(cmd):
    assert tr.route(cmd) is None


def test_a_heredoc_body_is_data_but_the_command_around_it_is_judged():
    doc = "cat >> GEMINI.md <<'EOF'\nNever run Get-ChildItem -Recurse or du -sh by hand.\nEOF\necho done"
    assert tr.route(doc) is None
    assert tr.route(doc + "\nGet-ChildItem C:\\ -Recurse -Filter x") is not None


def test_python_with_backslashes_in_a_heredoc_goes_to_the_write_tool():
    # R5 (2026-10-28): only an unquoted delimiter with a backslash the shell rewrites; <<'EOF' is passed byte for byte
    bad = 'python - <<EOF\nprint("a\\\\b")\nEOF'
    assert tr.route(bad)["route"] == "code-with-backslashes-in-a-heredoc"
    assert tr.route("python3 - <<EOF\nx = \"\\$HOME\"\nEOF")["route"] == "code-with-backslashes-in-a-heredoc"
    assert tr.route("python - <<'EOF'\nimport re; re.compile(r'\\s+')\nEOF") is None
    assert tr.route("python - <<\"EOF\"\nprint('a\\\\b')\nEOF") is None
    assert tr.route("python - <<EOF\nimport re; re.compile(r'\\s+\\d')\nEOF") is None   # \s, \d: kept as typed
    assert tr.route("python - <<'EOF'\nprint(1 + 1)\nEOF") is None          # no backslash: nothing to mangle
    assert tr.route("cat >> notes.md <<'EOF'\npath C:\\x\\y\nEOF") is None   # text, not code


# -- 2026-10-19: the hand-rolled habits each Fieldkit tool replaces. Every row: commands it must refuse, and the
#    look-alikes it must let through (a router that refuses ordinary work is switched off, then it teaches nothing).
HABITS = {
    "release-sums-by-hand": (
        ["sha256sum *.deb *.exe > SHA256SUMS-v0.1.152.txt",
         "python -m fieldkit size hash a b | python -c \"...\" > SHA256SUMS-v0.1.152.txt",
         "Get-FileHash x.exe >> 'SHA256SUMS.txt'"],
        ["sha256sum -c SHA256SUMS-v0.1.152.txt --ignore-missing", "cat SHA256SUMS-v0.1.152.txt",
         "python -m fieldkit release table SHA256SUMS-v0.1.152.txt"]),
    "packages-by-hand": (
        ["nfpm package -f nfpm.yaml -p deb -t out.deb", "dpkg-deb --build pkg out.deb", "dpkg-deb -b pkg",
         "rpmbuild -bb gorilla.spec"],
        ["nfpm --version", "dpkg-deb -c x.deb", "dpkg-deb --info x.deb", "rpm -qlp x.rpm",
         "python -m fieldkit pipeline run gorilla-opencode"]),
    "release-check-by-hand": (
        ["gh release download v0.1.152 -R o/r -D dl", "gh workflow run linux-install.yml -R o/r -f tag=v1"],
        ["gh release view v0.1.152 -R o/r", "gh workflow run arch-package.yml -f tag=v1",
         "python -m fieldkit release verify v0.1.152 --repo o/r"]),
    "permanent-delete": (
        ["Remove-Item C:\\Build.Work\\157.0-clean -Recurse -Force",
         "rm -rf ~/Documents/Gorilla.firefox/old",
         "rmdir /s /q D:\\Backups\\old",
         "del /s /q C:\\gfobj\\*.obj"],
        ["Remove-Item $env:TEMP\\fk-test -Recurse -Force",
         "rm -rf /tmp/fk-build",
         "Remove-Item D:\\profile\\AppData\\Local\\Temp\\claude\\scratchpad\\a -Recurse",
         "git rm -r --cached state/",
         "Remove-Item notes.txt",
         "python -m fieldkit size recycle D:\\old --json"]),
    "tree-copy-by-hand": (
        ["robocopy C:\\src D:\\dst /E /COPYALL", "xcopy C:\\src D:\\dst /s /e /h"],
        ["robocopy C:\\a C:\\b /L /E /BYTES", "Copy-Item notes.txt D:\\backup\\", "xcopy a.txt b.txt"]),
    "icon-cache-by-hand": (
        ["ie4uinit.exe -show", "Remove-Item $HOME\\AppData\\Local\\IconCache.db -Force",
         "del %LOCALAPPDATA%\\Microsoft\\Windows\\Explorer\\iconcache_32.db"],
        ["python -m fieldkit icons cache", "Get-ChildItem *.ico"]),
    "kill-by-name": (
        ["taskkill /F /IM firefox.exe", "Stop-Process -Name WhatsApp -Force", "pkill -f gorilla", "killall firefox"],
        ["Stop-Process -Id 12345", "taskkill /PID 12345 /T", "Get-Process -Name firefox"]),
    "download-by-hand": (
        ["Invoke-WebRequest https://example.org/x.zip -OutFile x.zip", "iwr https://example.org/a -OutFile a",
         "curl -L -o x.tar.gz https://example.org/x.tar.gz", "curl.exe --output a.bin https://example.org/a.bin",
         "wget https://example.org/x.iso", "bitsadmin /transfer j https://example.org/a C:\\a"],
        ["curl -s http://127.0.0.1:1234/v1/models", "git fetch origin", "gh release view v1 -R o/r",
         "iwr https://example.org/a", "curl -s -o /dev/null -w '%{http_code}' https://example.org"]),
    "registry-edit-by-hand": (
        ["reg add HKLM\\SOFTWARE\\Policies\\X /v Y /t REG_DWORD /d 0 /f",
         "Set-ItemProperty -Path HKCU:\\Software\\X -Name Y -Value 0",
         "reg delete HKCU\\Software\\X /f"],
        ["reg query HKLM\\SOFTWARE\\X", "Get-ItemProperty HKCU:\\Software\\X", "python -m fieldkit win11 run copilot preview"]),
    "ci-wait-by-hand": (
        ["gh pr checks 166 --watch --interval 60", "gh run watch 123456 --exit-status",
         "until ! gh pr checks 92 2>/dev/null | grep -q pending; do sleep 30; done; gh pr checks 92",
         "while gh run list --branch feat/x --json status | grep -q in_progress; do sleep 20; done"],
        ["gh pr checks 166", "gh run view 123456 --log-failed", "gh pr view 166 --json state",
         "python -m fieldkit ship ci-wait 166 --merge"]),
    "sleep-to-wait": (
        ["Start-Sleep -Seconds 60", "Start-Sleep 30", "while true; do ls; sleep 30; done"],
        ["Start-Sleep -Milliseconds 300", "Start-Sleep -Seconds 2", "sleep 1",
         'python -m fieldkit wait --until "git log -1" --matches abc --timeout 600']),
}


@pytest.mark.parametrize("route,cmd", [(r, c) for r, (hits, _) in HABITS.items() for c in hits])
def test_each_habit_is_routed_to_its_tool(route, cmd):
    r = tr.route(cmd)
    assert r and r["route"] == route, (cmd, r)
    assert r["use"] and r["example"]


@pytest.mark.parametrize("route,cmd", [(r, c) for r, (_, ok) in HABITS.items() for c in ok])
def test_each_habit_lets_its_look_alike_through(route, cmd):
    r = tr.route(cmd)
    assert r is None or r["route"] != route, (cmd, r)


def test_the_delete_exemption_holds_for_each_scratch_place_on_its_own():
    # each marker alone (2026-10-19: a test whose path held two markers let a broken exemption through, mutate showed)
    for cmd in ["rm -rf /c/Users/x/.claude/scratchpad/build", "Remove-Item $env:TEMP\\a -Recurse",
                "rm -rf /tmp/a", "Remove-Item C:\\x\\pytest-tmp\\a -Recurse"]:
        r = tr.route(cmd)
        assert r is None or r["route"] != "permanent-delete", cmd


def test_tree_copy_row_alone_lets_a_robocopy_listing_through():
    # robocopy /L is a size listing (the folder-size row answers it first); the tree-copy row must not claim it either,
    # so the answer does not depend on the order of the rows
    pat = {name: p for name, p, _, _ in tr.ROUTES}["tree-copy-by-hand"]
    assert not pat.search("robocopy C:\\a C:\\b /L /E /BYTES")
    assert pat.search("robocopy C:\\a C:\\b /E")


def test_a_page_that_tells_a_user_to_run_a_habit_is_data_not_a_command():
    # the orchestrator's release pages tell USERS to check a download with Get-FileHash (2026-10-19)
    page = ("cat >> RELEASE-BODY.md <<'EOF'\nCheck your download: Get-FileHash .\\firefox-158.0.en-US.win64.installer.exe\n"
            "or certutil -hashfile setup.exe SHA256; then Remove-Item D:\\old -Recurse\nEOF")
    assert tr.route(page) is None


def test_a_script_run_with_file_is_not_judged_only_its_command_line():
    # the gate launcher and generated .ps1 files: their contents are reviewed where they are written, not here
    for cmd in [r"powershell -NoProfile -ExecutionPolicy Bypass -File D:\gate\leakgate-run.ps1",
                r'Start-Process powershell -ArgumentList "-NoProfile","-File","D:\x\fix-telemetry.ps1" -Verb RunAs']:
        assert tr.route(cmd) is None, cmd


def test_every_route_has_its_habit_tests():
    names = {r[0] for r in tr.ROUTES}
    assert names - {"recursive-file-search", "folder-size", "text-search-in-tree"} == set(HABITS), \
        "a ROUTES row without hit and look-alike tests (add it to HABITS)"


def test_the_claude_hook_denies_with_the_tool_command(capsys):
    call = {"tool_name": "PowerShell", "tool_input": {"command": "Get-ChildItem C:\\ -Recurse -Filter a.exe"}}
    tr.hook(io.StringIO(json.dumps(call)))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "size find" in out["permissionDecisionReason"]
    tr.hook(io.StringIO(json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x"}})))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "static-file-read" in out["permissionDecisionReason"]


# -- C6 (2026-10-28): one Python start per tool call. The room's part (room line, net lease, hog registry, rotation
# line) runs in the router's PreToolUse process, after every guard, and only for a call that is let through.
def _guards(tmp_path, monkeypatch):
    """-> {guard: a call it refuses}; each guard is the one that refuses it."""
    from fieldkit.autopilot import breaker
    from fieldkit.zero import claims
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    monkeypatch.delenv("FIELDKIT_JOB_DIR", raising=False)
    monkeypatch.delenv("FIELDKIT_ROTATE", raising=False)
    monkeypatch.delenv("FIELDKIT_BREAKER", raising=False)
    said = tmp_path / "rot" / "said"
    said.mkdir(parents=True)
    (said / "rot.json").write_text(json.dumps({"level": "ROTATE"}), encoding="utf-8")
    deny = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": "GROUND CLAIM test"}}
    monkeypatch.setattr(claims, "pretool", lambda c: deny if "claimed" in json.dumps(c) else None)
    loop = {"transcript_path": str(tmp_path / "loop.jsonl"), "tool_name": "Bash",
            "tool_input": {"command": "git commit -m same"}}
    for _ in range(breaker.LIMIT - 1):
        breaker.repeat_refusal(loop)
    return {"route": ({"tool_name": "Bash", "tool_input": {"command": "du -sh ~ # git commit"}}, "TOOL ROUTER"),
            "claims": ({"tool_name": "Edit", "tool_input": {"file_path": "C:/claimed/Documents/Scripts/Fieldkit/a"}},
                       "GROUND CLAIM"),
            "rotate": ({"tool_name": "Bash", "transcript_path": str(tmp_path / "rot.jsonl"),
                        "tool_input": {"command": "pip install six"}}, "ROTATION STOP"),
            "breaker": (loop, "CIRCUIT BREAKER")}


@pytest.mark.parametrize("guard", ["route", "claims", "rotate", "breaker"])
def test_every_guard_still_refuses_in_the_one_hook_and_a_refused_call_is_not_in_the_room(guard, tmp_path,
                                                                                           monkeypatch, capsys):
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    c, word = _guards(tmp_path, monkeypatch)[guard]
    tr.hook(io.StringIO(json.dumps(dict(c, session_id="s1", cwd="C:/x/Documents/Scripts/Fieldkit"))))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and word in out["permissionDecisionReason"]
    assert room.tail() == []                                        # the call does not run: no room line


def test_an_allowed_call_gets_the_room_in_the_same_process(tmp_path, monkeypatch, capsys):
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))
    room.unseen("s2")
    (tmp_path / "rot" / "said").mkdir(parents=True)                # marks for both sessions (a missing mark now blocks)
    for sid in ("s1", "s2"):
        (tmp_path / "rot" / "said" / f"{sid}.json").write_text(json.dumps({"level": "OK", "t": 0}), encoding="utf-8")
    commit = {"session_id": "s1", "cwd": "C:/x/Fieldkit", "tool_name": "Bash", "transcript_path": "C:/t/s1.jsonl",
              "tool_input": {"command": "git commit -m a"}, "hook_event_name": "PreToolUse"}
    tr.hook(io.StringIO(json.dumps(commit)))
    assert "permissionDecision" not in capsys.readouterr().out
    assert room.tail()[-1].split("\t")[3] == "commit"              # written by the router's process
    tr.hook(io.StringIO(json.dumps(dict(commit, session_id="s2", transcript_path="C:/t/s2.jsonl",
                                        tool_name="NotebookRead", tool_input={"file_path": "x"}))))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and "permissionDecision" not in out
    assert "commit" in out["additionalContext"]                     # the other session is shown it


# -- R5 (2026-10-28): no false refusals. Each fix: what must now pass, and what must still be refused.
def test_ls_recurses_only_with_capital_r_in_bash_and_with_r_in_powershell():
    for cmd in ["ls -r x", "ls -s", "ls -lrt logs", "git ls-files -s", "git ls-remote origin"]:
        assert tr.route(cmd) is None, cmd
    for cmd in ["ls -R /", "ls -laR x", "ls --recursive x", "ls -Recurse C:\\"]:
        assert tr.route(cmd)["route"] == "recursive-file-search", cmd
    assert tr.route("ls -r C:\\", shell="PowerShell")["route"] == "recursive-file-search"   # Get-ChildItem -Recurse
    assert tr.route("dir C:\\ -r")["route"] == "recursive-file-search"
    assert tr.route("ls -laR x", "C:\\work\\proj") is None              # item 2: inside a project folder
    assert tr.route("git ls-files -s", shell="powershell") is None
    assert tr.route("git ls-files --recursive x") is None              # a git subcommand is never ls, whatever its flags


def test_a_sleep_between_two_measurements_is_a_sampling_interval():
    assert tr.route("cat /proc/loadavg; sleep 60; cat /proc/loadavg") is None
    assert tr.route("Get-Counter x; Start-Sleep -Seconds 30; Get-Counter x") is None
    for cmd in ["sleep 300 && gh run view 123", "gh run view 1; sleep 30",
                "until grep -q done log; do sleep 30; done", "while true; do ls; sleep 30; done",
                "cat a; sleep 60; sleep 60"]:
        assert tr.route(cmd)["route"] == "sleep-to-wait", cmd


def test_a_habit_named_inside_quotes_or_a_search_is_data():
    for cmd in ['gh pr create --title "tree copy: robocopy is routed"', 'echo "wget https://example.org/x"']:
        assert tr.route(cmd) is None, cmd
    for cmd in ["grep -n Get-FileHash docs/x.md", "rg -n 'taskkill /IM' fieldkit", 'grep -c "robocopy" f']:
        assert tr.route(cmd, "C:\\work\\proj") is None, cmd             # item 2: a targeted search runs
    for cmd, name in [("robocopy C:\\src D:\\dst /E", "tree-copy-by-hand"),
                      ('bash -c "robocopy a b /E"', "tree-copy-by-hand"),
                      ("grep -n x f; robocopy a b /E", "tree-copy-by-hand"),
                      ('echo hi && wget https://example.org/x', "download-by-hand"),
                      ("findstr /s /i telemetry *.py", "text-search-in-tree"),
                      ('rm -rf "/srv/x/old"', "permanent-delete")]:
        assert tr.route(cmd)["route"] == name, cmd
    # on purpose (R5): the delete row reads the raw line, so a search naming `rm -rf` is still refused
    assert tr.route('grep -rn "rm -rf ~/x" docs')["route"] == "permanent-delete"
    assert tr.route('python3.12 -c "import docx"') is None             # item 2: an import reads, it runs
    assert tr.route('cmd /c "robocopy a b /E"')["route"] == "tree-copy-by-hand"


# -- P18 stage 3b (2026-11-03): the quoted delimiter is applied by the hook instead of a refusal
BS = chr(92)


def test_heredoc_rewrite_quotes_the_delimiter():
    cmd = "python - <<EOF\nimport re; re.compile(r'" + BS * 2 + "s')\nEOF"
    got = tr.rewrite(cmd)
    assert got == (cmd.replace("<<EOF", "<<'EOF'"), "code-with-backslashes-in-a-heredoc")
    assert tr.route(got[0]) is None


def test_heredoc_rewrite_fixes_every_heredoc_in_the_command():
    one = "python - <<EOF\nprint('" + BS * 2 + "n')\nEOF\n"
    got = tr.heredoc_rewrite(one + one.replace("EOF", "END"))
    assert got.count("<<'EOF'") == 1 and got.count("<<'END'") == 1


@pytest.mark.parametrize("cmd", [
    "python - <<EOF\nprint('$HOME', '" + BS * 2 + "n')\nEOF",         # a shell expansion too: intent unknown
    "python - <<EOF\nprint(`date`, '" + BS * 2 + "n')\nEOF",
    "python - <<EOF\nprint('no backslash')\nEOF",
    "python - <<'EOF'\nprint('" + BS * 2 + "n')\nEOF",
])
def test_heredoc_rewrite_leaves_the_rest(cmd):
    assert tr.heredoc_rewrite(cmd) is None


def test_the_hook_allows_with_the_quoted_heredoc(capsys):
    cmd = "python - <<EOF\nprint('" + BS * 2 + "n')\nEOF"
    tr.hook(io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}})))
    out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert out["permissionDecision"] == "allow" and out["updatedInput"]["command"].startswith("python - <<'EOF'")


@pytest.mark.parametrize("cmd", [
    "git push origin main", "Remove-Item -Recurse -Force C:/x/y", "sleep 300", "fieldkit publish x",
])
def test_hard_lines_and_the_rest_are_never_rewritten(cmd):
    assert tr.rewrite(cmd) is None


def test_a_fix_is_not_applied_while_another_rule_still_refuses():
    cmd = "python - <<EOF\nprint('" + BS * 2 + "n')\nEOF\nrm -rf C:/x/y"
    assert tr.heredoc_rewrite(cmd) is not None and tr.rewrite(cmd) is None


def test_a_refusal_carries_the_measured_correction_from_the_table(tmp_path):
    from fieldkit.autopilot import toolrouter as tr
    t = tmp_path / "t.yaml"
    t.write_text("rules:\n- rule: router:x\n  count: 10\n  correction: a\n  corrections:\n  - command: (no success within the next 5 steps)\n"
                 "    count: 6\n  - command: the family fieldkit foo\n    count: 3\n- rule: router:y\n  count: 5\n  corrections:\n"
                 "  - command: the family bar\n    count: 4\n", encoding="utf-8")
    assert "fieldkit foo (3 of 10 times)" in tr.measured_correction("x", t)    # skips the 'no success' row, own rule only
    assert tr.measured_correction("nope", t) == "" and tr.measured_correction("x", tmp_path / "missing") == ""
    r = tr.route("sleep 60")
    assert r and len(tr.message(r).splitlines()) == 2 and r["route"] in tr.message(r)   # I-41: one line, one command


def test_an_own_initiative_session_card_is_refused_with_the_visible_route():
    call = {"tool_name": "mcp__ccd_session__start_session", "tool_input": {"initiation": "own_initiative",
                                                                             "title": "x", "prompt": "y"}}
    deny = tr.verdict(call)
    assert deny["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "user_asked" in deny["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("initiation", ["user_asked", "offer", None])
def test_a_started_session_or_a_proposal_id_start_is_not_a_card(initiation):
    ti = {"title": "x", "prompt": "y"} if initiation else {"proposal_id": "task_1"}
    if initiation:
        ti["initiation"] = initiation
    assert tr._no_card({"tool_name": "mcp__ccd_session__start_session", "tool_input": ti}) is None


def test_audit_only_blocks_shell_python_and_native_search(monkeypatch):
    monkeypatch.setenv("FIELDKIT_AUDIT_ONLY", "1")
    for tool, command in [("Bash", "python -c pass"), ("PowerShell", "rg x ."), ("Grep", "")]:
        out = tr.verdict({"tool_name": tool, "tool_input": {"command": command}})["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny"
    assert tr.verdict({"tool_name": "mcp__fieldkit__clean_slate_audit"}) is None


@pytest.mark.parametrize(("cmd", "route"), [
    ("rg needle .", "text-search-in-tree"),
    ("rg --files .", "recursive-file-search"),
    ("find . -maxdepth 1", "recursive-file-search"),
    ("Get-ChildItem -Recurse", "recursive-file-search"),
    ('bash -c "rg needle ."', "text-search-in-tree"),
    ("du .", "folder-size"),
])
def test_raw_searches_go_to_fieldkit(cmd, route):
    assert tr.route(cmd)["route"] == route


def test_follow_is_live_and_simple_rg_rewrites_in_place():
    assert tr.route("tail -f app.log") is None
    assert tr.route("Get-Content app.log -Tail 20 -Wait", shell="PowerShell") is None
    call = {"tool_name": "PowerShell", "tool_input": {"command": "rg needle ."}, "cwd": "C:\\"}
    decision = tr.verdict(call)["hookSpecificOutput"]
    assert decision["updatedInput"]["command"] == "python -B -m fieldkit.desk.pfind --content --regex -- needle ."


# --- F3.3 (owner 2026-11-22): clean read-only find/cat/sed -n/wc in a git checkout; model guard on worker starts ---

@pytest.fixture
def gitdir(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "sub").mkdir()
    return str(tmp_path / "sub")


@pytest.mark.parametrize("cmd", [
    "find . -name '*.py'",
    "find fieldkit -name '*.py' -type f | wc -l",
    "find . -name x 2>/dev/null",
    "cat README.md",
    "cat -n a.py b.py",
    "sed -n '1,20p' a.py",
    "sed -n 5p a.py",
    "wc -l a.py",
])
def test_clean_read_only_commands_pass_in_a_git_checkout(cmd, gitdir):
    assert tr.readonly_clean(cmd, gitdir)
    assert tr.route(cmd, gitdir) is None


@pytest.mark.parametrize("cmd", [
    "find . -delete",
    "find . -name x -exec rm {} ;",
    "find . -fprint o.txt",
    "find / -name x",
    "find .. -name x",
    "cat x > y",
    "cat x | grep y",
    "cat a; rm b",
    "find . -name x | xargs rm",
    "sed -i s/a/b/ f",
    "sed -n '1,2p' f > g",
])
def test_dangerous_forms_are_not_clean_read_only(cmd, gitdir):
    assert not tr.readonly_clean(cmd, gitdir)


def test_a_find_from_the_root_is_still_routed_to_the_tool(gitdir):
    assert tr.route("find / -name x", gitdir)["route"] == "recursive-file-search"


def test_the_read_only_door_needs_a_git_checkout(tmp_path):
    assert not tr.readonly_clean("find . -name x", str(tmp_path))
    assert not tr.readonly_clean("find . -name x", "")
    assert tr.route("find / -name vctip.exe 2>/dev/null")["route"] == "recursive-file-search"


def test_a_note_opens_the_runner_refusal_only_when_no_runner_runs():
    assert tr.local_tests_refusal("echo x  # toolrouter-ok: no runner here") is None
    assert tr.local_tests_refusal("pytest tests  # toolrouter-ok: really") is not None
    assert tr.local_tests_refusal("pytest tests") is not None


@pytest.fixture(autouse=True)
def _standing_is_sonnet(monkeypatch, tmp_path):
    """The owner's live exception / profile on this machine must not change what these tests expect (G14.77)."""
    from fieldkit.lifecycle import modelpolicy
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "none.json"))
    monkeypatch.setattr(modelpolicy, "worker_choice", lambda now=None: {"model": "claude-sonnet-5-5", "helper": "claude-haiku-5-5", "source": "t"})


def _start(**ti):
    return {"tool_name": "mcp__ccd_session__start_session", "tool_input": dict({"initiation": "user_asked"}, **ti)}


@pytest.mark.parametrize("ti", [{}, {"model": ""}, {"model": "claude-opus-5-5"}, {"model": "fable"}])
def test_a_worker_start_without_sonnet_or_haiku_is_refused(ti):
    assert tr._model_guard(_start(title="x", prompt="y", **ti)) == tr.MODEL_WHY
    out = tr.verdict(_start(title="x", prompt="y", **ti))
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "claude-sonnet-5-5" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "sonnet", "claude-haiku-5-5", "haiku"])
def test_sonnet_and_haiku_pass(model):
    assert tr._model_guard(_start(title="x", prompt="y", model=model, effort="low")) is None


@pytest.mark.parametrize("effort", [None, "", "high", "xhigh", "max"])
def test_a_coder_session_without_low_or_medium_effort_is_refused(effort):
    ti = {"title": "x", "prompt": "y", "model": "sonnet"}
    if effort is not None:
        ti["effort"] = effort
    assert tr._model_guard(_start(**ti)) == tr.EFFORT_WHY


def test_medium_effort_passes():
    assert tr._model_guard(_start(title="x", prompt="y", model="sonnet", effort="medium")) is None


@pytest.mark.parametrize("ti", [
    {"title": "parked repair of the router", "prompt": "fix"},
    {"title": "review PR 12", "prompt": "look"},
    {"title": "x", "prompt": "Parked repair: CI red twice"},
    {"proposal_id": "task_1"},
])
def test_parked_repairs_reviews_and_stored_proposals_may_run_stronger(ti):
    assert tr._model_guard(_start(model="claude-opus-5-5", **ti)) is None


def test_a_repair_that_is_not_parked_is_not_exempt():
    assert tr._model_guard(_start(model="opus", title="repair x", prompt="y")) == tr.MODEL_WHY


@pytest.mark.parametrize("tool", ["Agent", "Task"])
def test_agent_and_task_need_a_model_too(tool):
    call = {"tool_name": tool, "tool_input": {"prompt": "x"}}
    assert tr._model_guard(call) == tr.MODEL_WHY
    call["tool_input"]["model"] = "sonnet"
    assert tr._model_guard(call) is None


def test_other_tools_are_not_subject_to_the_model_guard():
    assert tr._model_guard({"tool_name": "Bash", "tool_input": {"command": "ls"}}) is None


# -- unhobbling item 2 (owner approved 2026-12-11): the router refuses only what crosses a boundary ----------------------
@pytest.mark.parametrize("cmd", [
    "grep -n foo fieldkit/front.py", "cat README.md", "head -50 build.log", "tail -n 20 app.log", "rg needle .",
    "rg --files .", "find . -name '*.py'", "Get-ChildItem -Recurse", "du -sh .", "findstr /s /i telemetry *.py",
    "curl -s https://rdap.org/domain/example.dev", "iwr https://example.org/api", "git worktree list", "git cherry -v",
    "Get-FileHash a.exe", "certutil -hashfile setup.exe SHA256", "ipconfig /all", "tracert 8.8.8.8",
    'python -c "import docx"', "grep -n eval ~/.cache/lm-studio/server-logs/a.log",
])
def test_a_targeted_read_in_a_project_folder_runs(cmd):
    """Each was refused before: a read crosses no boundary (lmstudio-log, hash, office, network and tidy-audit rows
    removed; searches are a boundary only over a whole disk, a home folder, AppData or a system folder)."""
    assert tr.route(cmd, "C:\\Users\\me\\Documents\\proj") is None


@pytest.mark.parametrize("cmd,cwd,route", [
    ("rg needle ~", "C:\\work\\proj", "text-search-in-tree"),
    ("grep -rn foo /", "/srv/proj", "text-search-in-tree"),
    ("find / -name x 2>/dev/null", "/srv/proj", "recursive-file-search"),
    ("Get-ChildItem -Recurse", "C:\\Users\\me", "recursive-file-search"),
    ("Get-ChildItem -Recurse", "C:\\Users\\me\\AppData\\Local", "recursive-file-search"),
    ("rg needle .", "C:\\", "text-search-in-tree"),
    ("du -sh C:/", "C:\\work\\proj", "folder-size"),
    ("curl -o f.zip https://example.org/f.zip", "C:\\work\\proj", "download-by-hand"),
    ("rm -rf build", "C:\\work\\proj", "permanent-delete"),
])
def test_a_sweep_a_download_a_delete_and_a_push_stay_refused(cmd, cwd, route):
    assert (tr.route(cmd, cwd) or {}).get("route") == route, cmd
    assert tr.push_repo("git push origin x", "C:\\work\\proj")       # a hand push is still caught by its own guard


@pytest.mark.parametrize("path,want", [
    ("C:/", True), ("C:\\Users\\me", True), ("/home", True), ("~", True), ("/", True), ("..", True),
    ("C:/Users/me/AppData/Local", True), ("/usr", True), ("C:\\Program Files", True),
    ("C:/Users/me/Documents/proj", False), ("fieldkit", False), ("/srv/proj", False), ("", False),
])
def test_broad_is_a_disk_a_home_or_a_system_folder(path, want):
    assert tr.broad(path) is want


@pytest.mark.parametrize("name,refused", [
    ("fieldkit/tokens/trim.py", False),            # program text in a folder called tokens: it was refused, with 61 more
    ("fieldkit/kits/prompt_tokens.py", False),
    ("src/oauth_client.rs", False),
    ("x/secret_scan.ts", False),
    ("fieldkit/tokens/surfaces.yaml", False),      # a tracked data table under a folder called tokens
    ("fieldkit/tokens/prices.json", False),
    ("x/secrets/prod.yaml", True),                 # data under a folder called secrets, credentials, oauth: closed
    ("x/credentials/list.txt", True),
    ("x/oauth/app.json", True),
    ("x/tokens/secrets.yaml", True),
    ("x/token.json", True),                        # the stores themselves stay closed
    ("x/tokens.txt", True),
    ("x/secrets.yaml", True),
    ("x/my-oauth-notes.md", True),
    ("x/.env", True),
    ("x/.env.py", True),
    ("x/id_rsa", True),
    ("home/.claude/settings.json", True),
    ("home/.ssh/known_hosts.py", True),
    ("x/server.key", True),
    ("fieldkit/bugreport/profiles/firefox.yaml", False),   # a tracked table in a folder called profiles: it was refused
    ("docs/dual-track/core/STATE.json", False),            # a tracked state.json of the project's own documents
    ("x/config.json", False),
    ("x/auth.json", True),                                 # a sign-in store by name: closed even when tracked
    ("x/profiles/token.json", True),                       # the store's own name stays closed, tracked or not
    ("x/profiles/secrets.yaml", True),
    ("x/User Data/Default/Login Data", True),              # a browser's own files: no program text, no data table
    ("x/User Data/Default/Preferences", True),
    ("x/Profiles/abc.default/key4.db", True),
    ("home/.claude/projects/x/state.json", True),          # an agent's own folder stays closed whatever git says
])
def test_program_text_is_not_a_credential_file_because_of_a_word_in_its_path(name, refused, monkeypatch):
    from fieldkit.autopilot import say

    monkeypatch.setattr(say, "_tracked", lambda path: True)
    assert say._secret(name) is refused, name
    assert say._secret(name.replace("/", "\\")) is refused, name
    monkeypatch.setattr(say, "_tracked", lambda path: False)     # the same name git does not know: closed, as before
    assert say._secret(name) is True, name


def test_the_read_tool_opens_tracked_source_code_in_a_folder_called_tokens(tmp_path):
    import subprocess

    (tmp_path / "tokens").mkdir()
    code = tmp_path / "tokens" / "trim.py"
    code.write_text("x = 1\n", encoding="utf-8")
    private = tmp_path / "tokens" / "get_token.py"               # program text git does not know: may hold a real key
    private.write_text("KEY = 'x'\n", encoding="utf-8")
    store = tmp_path / "tokens" / "token.json"
    store.write_text("{}", encoding="utf-8")
    table = tmp_path / "tokens" / "surfaces.yaml"                # a data table: the word is only in the folder name
    table.write_text("a: 1\n", encoding="utf-8")
    named = tmp_path / "tokens" / "secrets.yaml"                 # the word is in the file's own name: a store
    named.write_text("a: 1\n", encoding="utf-8")
    loose = tmp_path / "tokens" / "notes.yaml"                   # a data file git does not know
    loose.write_text("a: 1\n", encoding="utf-8")
    proj = str(tmp_path)

    def read(path):
        return tr.verdict({"tool_name": "Read", "tool_input": {"file_path": str(path)}, "cwd": proj})

    assert read(code)["hookSpecificOutput"]["permissionDecision"] == "deny"      # no repository yet: nothing is tracked
    subprocess.run(["git", "init", "-q", proj], check=True, capture_output=True)
    assert read(table)["hookSpecificOutput"]["permissionDecision"] == "deny"
    subprocess.run(["git", "-C", proj, "add", "tokens/trim.py", "tokens/token.json", "tokens/surfaces.yaml",
                    "tokens/secrets.yaml"], check=True, capture_output=True)
    assert read(code) is None
    assert read(table) is None                                   # fieldkit/tokens/surfaces.yaml was refused on 2026-12-22
    assert read(named)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert read(loose)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert read(private)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert read(store)["hookSpecificOutput"]["permissionDecision"] == "deny"     # a tracked store is still a store


def test_the_grep_glob_and_read_tools_run_in_a_project_and_refuse_a_sweep_or_a_secret(tmp_path):
    ok = tmp_path / "a.txt"
    ok.write_text("x" * 300000, encoding="utf-8")          # a big file: the Read tool pages it itself
    (tmp_path / ".env").write_text("x", encoding="utf-8")
    proj = str(tmp_path)
    assert tr.verdict({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "a.txt"}, "cwd": proj}) is None
    assert tr.verdict({"tool_name": "Glob", "tool_input": {"pattern": "**/*.py"}, "cwd": proj}) is None
    assert tr.verdict({"tool_name": "Read", "tool_input": {"file_path": str(ok)}, "cwd": proj}) is None
    for call in ({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "C:/"}, "cwd": proj},
                 {"tool_name": "Glob", "tool_input": {"pattern": "**/*.exe"}, "cwd": "/"},
                 {"tool_name": "Read", "tool_input": {"file_path": str(tmp_path / ".env")}, "cwd": proj}):
        assert tr.verdict(call)["hookSpecificOutput"]["permissionDecision"] == "deny", call


def test_gh_state_hint_names_fk_gh_for_hand_made_reads_and_never_denies():
    from fieldkit.autopilot import toolrouter as tr
    def call(cmd):
        return {"tool_name": "Bash", "tool_input": {"command": cmd}}
    for cmd in ("gh api repos/acme/App/actions/runs?status=queued", "R=$(gh run list --branch main --limit 3)",
                "gh pr view 12 --json statusCheckRollup", "cd x && gh pr checks 12"):
        assert "fk gh" in tr.gh_state_hint(call(cmd)), cmd
    for cmd in ("gh pr create --fill", "gh api -X POST repos/acme/App/issues", "python -m fieldkit gh pr 12",
                "echo high api", "ghost api"):
        assert tr.gh_state_hint(call(cmd)) == "", cmd
    assert tr.gh_state_hint({"tool_name": "Edit", "tool_input": {"command": "gh api user"}}) == ""


def test_eol_and_keyboard_hints_teach_and_never_deny():
    """G11.45 memories windows-file-writes-keep-line-endings and announce-before-keyboard-driving-tests."""
    def sh(cmd):
        return {"tool_name": "Bash", "tool_input": {"command": cmd}}
    assert "LF to CRLF" in tr.eol_hint(sh("python -c \"open('a').write_text('x')\" && Path('a').write_text('y')"))
    assert "LF to CRLF" in tr.eol_hint({"tool_name": "PowerShell", "tool_input": {"command": "Set-Content a.py x"}})
    assert tr.eol_hint(sh("git status")) == "" and tr.eol_hint({"tool_name": "Edit", "tool_input": {"command": "x.write_text("}}) == ""
    assert "countdown" in tr.keyboard_hint(sh("python verify_address_bar.py"))
    assert "countdown" in tr.keyboard_hint({"tool_name": "PowerShell", "tool_input": {"command": "$w.SendKeys('a')"}})
    assert tr.keyboard_hint(sh("ls")) == ""


def test_hint_once_shows_a_session_its_hint_once_then_again_after_the_window(tmp_path):
    """G18.92: one line repeated 456 times in a day's record; now once per session, again after 6 h."""
    c = {"session_id": "s1"}
    kw = {"seen_dir": tmp_path}
    assert tr.hint_once(c, "gh", "H", now=lambda: 100, **kw) == "H"
    assert tr.hint_once(c, "gh", "H", now=lambda: 200, **kw) == ""
    assert tr.hint_once(c, "eol", "E", now=lambda: 200, **kw) == "E"
    assert tr.hint_once({"session_id": "s2"}, "gh", "H", now=lambda: 200, **kw) == "H"
    assert tr.hint_once(c, "gh", "H", now=lambda: 100 + 6 * 3600 + 1, **kw) == "H"
    assert tr.hint_once({}, "gh", "H", **kw) == "H" and tr.hint_once({}, "gh", "H", **kw) == "H"


def test_guard_accepts_the_model_its_degrade_line_names(monkeypatch, tmp_path):
    """G14.77: the standing worker choice is never refused while the DEGRADE line names it."""
    from fieldkit.lifecycle import modelpolicy
    monkeypatch.setenv("FIELDKIT_MODEL_EXCEPTIONS", str(tmp_path / "none.json"))
    monkeypatch.setattr(modelpolicy, "decide", lambda ti: {"grant": False})
    monkeypatch.setattr(modelpolicy, "worker_choice", lambda now=None: {"model": "claude-opus-5-5", "helper": "claude-haiku-5-5", "source": "t"})
    assert tr._model_guard(_start(title="x", prompt="y", model="claude-opus-5-5", effort="low")) is None
    assert tr._model_guard(_start(title="x", prompt="y", model="fable", effort="low")) == tr.MODEL_WHY


def test_g1546_push_behind_a_wrapper_is_found(tmp_path):
    """G15.46 (554/560): a raw push behind nohup/env/xargs/a shell string/a script file is still a hand-typed push."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    for cmd in (f"nohup git {w} origin x &", f"env A=1 git {w}", f"echo x | xargs git {w}", f"timeout 60 git {w}",
                f'bash -c "git {w} origin x"', f'cmd /c "git {w}"', f'"git" {w}'):
        assert tr.push_repo(cmd, str(tmp_path)) is not None, cmd
    (tmp_path / "go.sh").write_text(f"#!/bin/sh\ngit {w} origin x\n")
    assert tr.push_repo("nohup sh go.sh &", str(tmp_path)) is not None


def test_reading_a_script_is_not_running_it_and_every_way_of_running_it_stays_refused(tmp_path):
    """2026-12-22: `sed -n 1,130p`, `cat`, `grep` and `git add` on a file whose TEXT holds a push were refused as a
    hand-typed push (seven refusals of plain reads in one day). Only a program that cannot run what it reads skips
    the scan; every way of starting the file stays refused, also the ways nobody listed."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    for name in ("x.sh", "x.bat", "x.ps1"):
        (tmp_path / name).write_text(f"git {w} origin x\n")
    (tmp_path / "t.py").write_text(f'import subprocess\nsubprocess.run(["git", "{w}", "origin", "x"])\n')
    for cmd in ("cat x.sh", "sed -n 1,130p t.py", "sed -n '5p' x.sh", "head -5 x.sh | wc -l", 'grep -n "a;b" x.sh',
                "git add t.py", "git diff -- t.py x.sh", "git -C . log --oneline -- x.sh", "echo t.py",
                "cd . && git add x.sh t.py && git status", "wc -l x.sh 2>/dev/null", "cat x.sh 2>&1 | head -3",
                "Get-Content x.ps1 | Select-String git", "ls -la x.sh; stat x.bat",
                "grep -n \"a(\\|b(\" -B6 t.py x.sh | grep -n \"b(\" | cut -c1-200 | head -40", "cat x.sh | tr -d a | nl",
                "grep -h git x.sh t.py | sort -u | uniq -c | sort -rn -k 1,1", "tail -3 t.py || echo none"):
        assert tr.push_repo(cmd, str(tmp_path)) is None, cmd
    for cmd in ("sh x.sh", ". x.sh", "bash < x.sh", 'bash -c "$(cat x.sh)"', 'eval "$(cat x.sh)"', "cat x.sh | bash",
                "cat x.sh | xargs -I{} sh -c {}", "cmd /c x.bat", "x.bat", "& x.ps1", "find . -name x.sh -exec sh {} \\;",
                "timeout 5 ./x.sh", "sed -n 1,5p x.sh > y.sh && sh y.sh", "cat x.sh; sh x.sh", "python t.py",
                "git add x.sh && sh x.sh", "sed -n '1e sh x.sh' t.py", "sed -i s/a/b/ x.sh", "git diff --output=y.sh x.sh",
                "git -c core.pager=sh log x.sh", "X=1 cat x.sh", "(cat x.sh) | sh", "cat x.sh |& sh", "cat x.sh |sh",
                "Get-Content x.ps1 | iex", "cat 'x.sh", "cat x.sh | tee y.sh", "cat x.sh `true`", "awk 1 x.sh",
                "cat x.sh | head -1 | python", "grep --pre sh x x.sh", "sort -o y.sh x.sh", "sort --compress-program=./x.sh t.py",
                "sort -uo y.sh x.sh", "uniq x.sh y.sh", "cut -c1-9 x.sh | sh", "cat <<EOF | sh\nx.sh\nEOF"):
        assert tr.push_repo(cmd, str(tmp_path)) is not None, cmd
    assert tr.read_only_spans("cat a.sh && sh b.sh") == [(0, 9)]


def test_a_read_beside_a_here_document_is_still_a_read(tmp_path):
    """G17.23, 2026-12-24: of 63 calls refused as a "hand-typed push" in two days, 42 were still refused by the code of
    that day, and 12 of those were a `git grep` or a plain read of a test beside a here-document. What starts the file stays refused, in every shape."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    (tmp_path / "x.sh").write_text(f"git {w} origin x\n")
    (tmp_path / "t.py").write_text(f'import subprocess\nsubprocess.run(["git", "{w}", "origin", "x"])\n')
    for cmd in ("git grep -n x -- t.py | head -3", "python - <<'E'\nprint(1)\nE\ntail -5 t.py; grep -n a x.sh",
                "python - <<'E'\np = 't.py'\ns = open(p).read()\nE\ngit diff --stat", "cat t.py\ncat <<'E'\nhello\nE",
                "python - <<'E' 2>&1 | head -3\nprint(open('t.py').read())\nE"):
        assert tr.push_repo(cmd, str(tmp_path)) is None, cmd
    for cmd in ("git grep -Osh x -- x.sh", "git grep --open-files-in-pager=sh x x.sh", "sh <<'E'\nsh x.sh\nE",
                "python - <<'E'\nprint(1)\nE\nsh x.sh", "python - <<'E'\nimport os\nos.system('sh x.sh')\nE",
                "python - <<'E'\nimport runpy as r\nr.run_path('t.py')\nE", "cat <<'E' | sh\nx.sh\nE",
                "python - <<'E'\nexec(open('t.py').read())\nE", "python - <<E\nprint('t.py')\nE",
                "cat x.sh # <<'E'\necho '\nE\ncat ' ; sh x.sh ; cat '", "echo \"<<'E'\na\" '\nE\n' ; sh x.sh; echo \"\"",
                "sh - <<'E'\n. t.py\nE", "python - x.sh <<'E'\nprint(1)\nE"):
        assert tr.push_repo(cmd, str(tmp_path)) is not None, cmd


def test_g1546_quoted_text_and_ordinary_commands_are_not_pushes(tmp_path):
    """G15.46: a note that merely names a push, and the ordinary commands, are not hand-typed pushes."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    (tmp_path / "ok.sh").write_text("echo hello\n")
    for cmd in (f'git commit -m "never git {w} by hand"', f"fieldkit inbox add T \"bash -c 'git {w}'\"",
                f'echo "nohup git {w}"', "fieldkit guard -- git commit -m 'x'", f"fieldkit ship {w} --auto",
                "fieldkit many LIST", "sh ok.sh", "git status"):
        assert tr.push_repo(cmd, str(tmp_path)) is None, cmd
    assert tr.route(f"cat > b.md <<'EOF'\ngit {w} origin x\nEOF", str(tmp_path)) is None


def test_a_python_file_is_read_as_python_not_as_shell_lines(tmp_path):
    """G18.14 (finding L59): `python t.py` was refused as a hand-typed shipment because the file's docstring or a comment
    held a line that starts like one. Only code counts; a real one in code, a file that does not parse, or a file that
    may run its own text stays refused."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    (tmp_path / "doc.py").write_text(f'"""Notes.\ngit {w} origin x\n"""\n# git {w} origin y\nx = 1  # ; git {w} z\nprint(x)\n')
    (tmp_path / "run.py").write_text(f'import subprocess\nsubprocess.run(["git", "{w}", "origin", "x"])\n')
    (tmp_path / "sh.py").write_text(f'import os\nos.system("cd d && git {w} origin x")\n')
    (tmp_path / "bad.py").write_text(f'def (:\ngit {w} origin x\n')
    (tmp_path / "self.py").write_text(f'"""\ngit {w} origin x\n"""\nimport os\nos.system(__doc__)\n')
    assert tr.push_repo("python doc.py", str(tmp_path)) is None
    for name in ("run.py", "sh.py", "bad.py", "self.py"):
        assert tr.push_repo(f"python {name}", str(tmp_path)) is not None, name


def test_the_python_reader_removes_nothing_it_did_not_see_whole(tmp_path):
    """G18.49: code on the same line as a docstring was removed with it, and a file that reads its own docstring another
    way than __doc__ was judged without it. Either way the whole text decides. The text of a permission rule is no
    shipment: `push:` is not the verb."""
    from fieldkit.autopilot import toolrouter as tr
    w = "pu" + "sh"
    (tmp_path / "one.py").write_text(f'"""x"""; import os; os.system("git {w} origin x")\n')
    (tmp_path / "fn.py").write_text(f'def f():\n    """x"""; import os; os.system("git {w} origin x")\nf()\n')
    (tmp_path / "head.py").write_text(f'import os\ndef f(a=os.system("git {w} origin x")): """x"""\n')
    (tmp_path / "getdoc.py").write_text(f'"""\ngit {w} origin x\n"""\nimport inspect, os, sys\n'
                                        f'os.system(inspect.getdoc(sys.modules[__name__]))\n')
    (tmp_path / "self.py").write_text(f'# git {w} origin x\nimport os, sys\n'
                                      f'os.system(open(sys.argv[0]).readline()[2:])\n')
    for name in ("one.py", "fn.py", "head.py", "getdoc.py"):
        assert tr.push_repo(f"python {name}", str(tmp_path)) is not None, name
    assert tr.python_code_text((tmp_path / "self.py").read_text()).startswith("# git"), "a self-reading file is kept whole"
    (tmp_path / "note.py").write_text(f'"""Notes."""  # why\nx = 1\n# git {w} origin y\n')
    (tmp_path / "rules.py").write_text(f'DENY = ["Bash(git {w}:*)", "PowerShell(git {w}:*)"]\nprint(DENY)\n')
    for name in ("note.py", "rules.py"):
        assert tr.push_repo(f"python {name}", str(tmp_path)) is None, name
    assert tr.push_repo(f"(git {w} origin x)", str(tmp_path)) is not None
    assert tr.push_repo(f"(git {w} :old-branch)", str(tmp_path)) is not None
    assert tr.push_repo(f"echo Bash(git {w}:*)", str(tmp_path)) is None


def test_what_a_row_judges_in_a_search_a_script_and_an_escape():
    import re
    copy = re.compile("robocopy")
    assert not tr._hit("a-row", copy, "grep -rn robocopy docs") and tr._hit("a-row", copy, "robocopy a b")
    assert tr._hit("text-search-in-tree", re.compile(r"grep\s+-r"), "grep -r word .")      # its habit is the search
    assert tr._hit("a-row", re.compile("pytest"), 'python -c "import pytest; pytest.main([])"')
    assert not tr._hit("a-row", copy, 'python -c "print(1); robocopy"')                   # Python's words are data
    assert len(tr._split_top(r"find . -name x -exec rm {} \; -print")) == 1
