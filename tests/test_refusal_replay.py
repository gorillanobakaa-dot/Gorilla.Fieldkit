"""Replay of refused calls from session 646b6edb (findings H1-H5, 2026-12-03): a refusal carries a command built
from the call, or says in words what to do. It never prints an example as a command."""
import pytest

from fieldkit.autopilot import say, toolrouter as tr

EXAMPLES = ("pytest", "vctip.exe", "*.py", "needle", "log.txt")


@pytest.mark.parametrize("route", [tr.HEAVY_GUARD, tr.SIZE_FIND_ROUTE, tr.PFIND_ROUTE, tr.READ_ROUTE])
@pytest.mark.parametrize("cmd", [
    "", "cd /tmp/gorilla-web && cargo check 2>&1", "cd /tmp/gorilla-web; cargo check 2>&1", "ls -R",
    "Get-ChildItem -Recurse | Select-Object FullName", "find . -type d", "cat a b",
])
def test_no_refusal_prints_an_example(route, cmd):
    text = tr.message(route, cmd)
    for word in EXAMPLES:
        assert word in cmd or word not in text, (word, text)
    assert len(text.splitlines()) == 2


@pytest.mark.parametrize("row", tr.ROUTES, ids=[r[0] for r in tr.ROUTES])
def test_no_route_row_falls_back_to_an_invented_argument(row):
    got = say.exact_command(row[0], "", row[3])
    assert got is None or got in say.COMPLETE | {say.FK + " ship push", say.FK + " size ."}, got


def test_a_chained_cargo_check_is_never_answered_with_pytest():
    text = tr.message(tr.HEAVY_GUARD, "cd /tmp/gorilla-web; cargo check 2>&1")
    # F2: the cd stays the working folder, only the heavy statement is wrapped, never an example command
    assert text.splitlines()[1].strip() == "cd /tmp/gorilla-web; python -m fieldkit guard -- cargo check"
    assert "pytest" not in text


CAT = "python -m fieldkit size find --lines 1: --max-bytes 65536 "
HEAD = "python -m fieldkit size find --head "


@pytest.mark.parametrize("cmd,want", [
    ("cat Cargo.toml 2>&1", CAT + "Cargo.toml"),
    ("cat Cargo.toml 2>$null", CAT + "Cargo.toml"),
    ("cat Cargo.toml 2>&1 | head -100", HEAD + "100 Cargo.toml"),
    ("Get-Content src/main.rs 2>&1 | head -n 5", HEAD + "5 src/main.rs"),
    ("type src/main.rs 2>&1", CAT + "src/main.rs"),
    ("view src/main.rs | head", HEAD + "10 src/main.rs"),
])
def test_a_safe_read_with_a_stderr_redirect_or_head_runs(cmd, want):
    assert say.read_rewrite(cmd) == want


@pytest.mark.parametrize("cmd", [
    "cat .env 2>&1", "cat keys/server.pem 2>&1 | head -100", "cat a.txt 2>&1 | sh", "cat a.txt 2>err.log",
    "cat a.txt | head -100 > b", "cat a.txt | head -5 other", "tail -3 a.txt | head -1", "cat a.txt\n| head -3; rm a",
])
def test_a_read_that_does_more_is_still_never_rewritten(cmd):
    assert say.read_rewrite(cmd) is None


def _why(tool, tool_input, cwd):
    out = tr.verdict({"tool_name": tool, "tool_input": tool_input, "cwd": str(cwd)})
    return out["hookSpecificOutput"]


@pytest.mark.parametrize("tool,key,value", [
    ("view_file", "path", "Gorilla.Web/Gorilla.Web_Plan.md"),
    ("Bash", "command", "cat Gorilla.Web/Gorilla.Web_Plan.md 2>&1"),
])
def test_a_missing_file_is_named_as_missing_with_the_close_paths(tmp_path, tool, key, value):
    (tmp_path / "Gorilla.Web").mkdir()
    (tmp_path / "Gorilla.Web_Implementation_Plan.md").write_text("x", encoding="utf-8")
    out = _why(tool, {key: value}, tmp_path)
    why = out["permissionDecisionReason"]
    assert out["permissionDecision"] == "deny" and "does not exist" in why
    assert "/Gorilla.Web_Implementation_Plan.md" in why and "size find" not in why


def test_a_missing_credential_path_gets_no_listing(tmp_path):
    assert say.missing(".env", str(tmp_path)) is None
    (tmp_path / "server.pem").write_text("x", encoding="utf-8")
    why = say.missing("server.txt", str(tmp_path))       # close enough in name to be listed, were it not filtered
    assert "does not exist" in why and "server.pem" not in why


F = "python -m fieldkit size find "
P = "python -m fieldkit agent run pfind "


@pytest.mark.parametrize("cmd,want", [
    ("ls -R", F + "--paths ."),
    ("ls -laR /tmp/gorilla-web", F + "--paths /tmp/gorilla-web"),
    ("cd /tmp/gorilla-web && find . -type f 2>&1 | head -50", F + "--type f --paths /tmp/gorilla-web"),
    ("find src -maxdepth 2 -type d", F + '--type d --exclude "*/*/*" --paths src'),
    ("Get-ChildItem -Path src -Recurse -Filter *.rs", F + '--name "*.rs" --paths src'),
    ("Get-ChildItem C:\\x\\y -Recurse -File | Select-Object FullName", F + "--type f --paths C:/x/y"),
    ("gci src -Depth 1", F + '--exclude "*/*/*" --paths src'),
    ("grep -rn TODO src/net", P + "--input query=TODO --input paths=src/net --input content=true"),
    ('grep -rn --include="*.rs" main crates', P + "--input query=main --input paths=crates --input ext=rs --input content=true"),
    ("Get-ChildItem src -Recurse -Filter *.rs | Select-String main",
     P + "--input query=main --input paths=src --input ext=rs --input content=true"),
])
def test_a_search_replacement_keeps_pattern_folder_depth_and_type(cmd, want):
    assert say.search_command(cmd) == want


@pytest.mark.parametrize("cmd", [
    "find . -type f -exec rm {} ;", "find . -name a -delete", "grep -rv x src", "ls -R > out", "find . -newer a",
    "Get-ChildItem -Recurse | Remove-Item", "grep -r $SECRET .", "ls -R; rm x",
])
def test_a_search_that_cannot_be_carried_over_gets_words(cmd):
    assert say.search_command(cmd) is None


@pytest.mark.parametrize("tool,ti,want", [
    ("Grep", {"pattern": "main", "path": "src", "glob": "*.rs"},
     P + "--input query=main --input paths=src --input ext=rs --input content=true"),
    ("Glob", {"pattern": "src/**/*.ts", "path": "web"}, F + '--name "*.ts" --paths web/src'),
    ("list_dir", {"DirectoryPath": "src"}, F + '--exclude "*/*" --paths src'),
])
def test_a_refused_search_tool_keeps_its_inputs(tool, ti, want):
    why = tr.verdict({"tool_name": tool, "tool_input": ti})["hookSpecificOutput"]["permissionDecisionReason"]
    assert why.splitlines()[1].strip() == want
