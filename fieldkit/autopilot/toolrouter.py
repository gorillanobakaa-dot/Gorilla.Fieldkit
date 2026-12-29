# Version: 1.9.0 · updated 26-11-03-05-30
"""The tool router: a command that does by hand what a harness tool already does is refused, with the tool's own
command in the refusal, before it runs. For every model (Claude Code PreToolUse hook, Antigravity guard.py).

Owner, 2026-10-18 (after a model ran Get-ChildItem -Recurse over AppData for 10 minutes to find vctip.exe): "we have
the pfind and other tools you never bother to use? ... make sure all models are actually aware of these tools and
actually use them". A skill and a memory had said "folder sizes and file searches only via fieldkit size" for a week;
the model typed the hand-rolled scan anyway. An instruction is forgotten; a refusal at the moment of the command is
not. The table is data: one row per tool, each with a test (tests/test_autopilot_toolrouter.py).

    python -m fieldkit.autopilot.toolrouter --hook        (Claude Code PreToolUse: reads the tool call on stdin;
                                                           an allowed call also gets the room's part, room.pretool)
    python -m fieldkit.autopilot.toolrouter "<command>"   (prints the verdict; exit 2 when refused)
"""
import json
import os
import re
import sys
import time
from pathlib import Path

FK = "python -m fieldkit"                       # examples for a model; no personal path is published

#: (name, pattern on the command, the tool to use instead, an example)
ROUTES = [
    ("recursive-file-search",
     # ls: only -R or --recursive recurses (R5, 2026-10-28: `ls -r` sorts in reverse, `ls -s` shows sizes and
     # `git ls-files -s` lists the index; all three were refused). In PowerShell ls is Get-ChildItem: PS_LS below.
     re.compile(r"(Get-ChildItem|\bgci\b|(?<![\w-])dir(?![\w-]))[^|;\n]*\s-(Recurse|r\b|s\b)|"
                r"(?<![\w-])ls(?![\w-])[^|;\n]*\s(-(?-i:[a-zA-Z]*R[a-zA-Z]*)\b|--recursive\b)|\bdir\s+[^|;\n]*/s\b|"
                r"(^|[;&|]\s*)find\s+(/|[A-Za-z]:|~|\$HOME|\.\.?/?\s)[^|;\n]*-(i?name|type|size|mtime)\b|"
                r"\bwhere(\.exe)?\s+/r\b", re.I),
     "fieldkit size find (gorilla-size: every core, read-only, no junction loops)",
     FK + " size find --name vctip.exe --type f --paths C:/"),
    ("folder-size",
     re.compile(r"\bdu\s+-|\bncdu\b|robocopy\s[^|;\n]*/L\b|Measure-Object\s+[^|;\n]*-Property\s+Length|"
                r"\bdir\s+/s\b", re.I),
     "fieldkit size (sizes of folders and drives; --files N for the largest files; --types for bytes by extension)",
     FK + r" size $HOME\Documents -f 20"),
    ("text-search-in-tree",
     re.compile(r"(Get-ChildItem|\bgci\b)[^|\n]*-Recurse[^|\n]*\|\s*(Select-String|sls)\b|"
                r"\bfindstr\s+[^|;\n]*/s\b", re.I),
     "pfind for text and code references",
     "pfind --content -- vctip"),
    # -- 2026-10-19: every hand-rolled habit a Fieldkit tool replaces (worker session, job 2). Each row has a test that
    #    it fires and a test that its look-alike does not (tests/test_autopilot_toolrouter.py).
    # -- 2026-10-25: the hand steps of the Gorilla OpenCode v0.1.152 release from Windows, each now a tool
    ("release-sums-by-hand",
     # before hash-by-hand: `sha256sum ... > SHA256SUMS` is the hand-typed checksum file, not a one-off hash
     re.compile(r">>?\s*['\"]?[^|;\n\s]*SHA256SUMS", re.I),
     "fieldkit pipeline run gorilla-opencode (its checksums stage lists exactly the published files and writes the "
     "page's table, measured); for another folder: fieldkit release table SHA256SUMS --dir DIR",
     FK + " release table SHA256SUMS-v0.1.152.txt --dir dist"),
    ("packages-by-hand",
     re.compile(r"\bnfpm\s+(package|pkg)\b|\bdpkg-deb\s+(-b|--build)\b|\brpmbuild\s+-b[abps]?\b", re.I),
     "fieldkit pipeline run gorilla-opencode (packages stage: the project's scripts on Linux, nfpm on Windows, the "
     ".deb compared with the last release's, the tarball checked by its bytes)",
     FK + " pipeline run gorilla-opencode --var version=v0.1.153"),
    ("release-check-by-hand",
     re.compile(r"\bgh\s+release\s+download\b|\bgh\s+workflow\s+run\s+linux-install\b", re.I),
     "fieldkit release verify TAG --repo OWNER/NAME (into a new empty folder: every asset against SHA256SUMS and "
     "GitHub's digest, the page's table, then linux-install.yml run and its jobs read)",
     FK + " release verify v0.1.152 --repo gorillanobakaa-dot/Gorilla.Opencode"),
    ("permanent-delete",
     # a folder removed for good, outside the session's own scratch or temp folders (2026-10-16: a "recycle" that
     # destroyed 157.0-clean; the owner's rule: never a permanent delete)
     # the exemption looks at the whole line, wherever the path stands relative to the flag
     re.compile(r"^(?![^\n]*(\\Temp\\|/tmp/|\$env:TEMP|\$TEMP\b|scratchpad|AppData\\Local\\Temp|pytest-tmp))"
                r"[^\n]*?(Remove-Item|\bri\b|(?<!git\s)\brm\b|\bdel\b|\brmdir\b|\brd\b)[^|;\n]*(-Recurse\b|\s-rf?\b|\s-fr\b|/s\b)",
                re.I | re.M),
     "fieldkit size recycle (to the Recycle Bin, verified in the bin's records, undo with fieldkit size undo)",
     FK + r" size recycle D:\Build.Work\old-tree --whole-folder --json"),
    ("tree-copy-by-hand",
     re.compile(r"\brobocopy\b(?![^|;\n]*/L\b)|\bxcopy\b[^|;\n]*/[sSeE]\b", re.I),
     "fieldkit size copy / move (every byte compared after, journalled, undo; a plan above 1000 files or 10 GiB)",
     FK + r" size copy C:\src\tree --to D:\backup --json"),
    ("icon-cache-by-hand",
     re.compile(r"\bie4uinit(\.exe)?\s+-(show|ClearIconCache)\b|IconCache\.db|iconcache_\w*\.db", re.I),
     "fieldkit icons cache (rebuilds the icon cache with a backup; the desktop button does the same)",
     FK + " icons cache"),
    ("kill-by-name",
     # stop only the processes you started, by PID (2026-09: a name-based kill closed the owner's own programs)
     re.compile(r"\btaskkill(\.exe)?\b[^|;\n]*/IM\b|\bStop-Process\b[^|;\n]*-Name\b|\b(pkill|killall)\b", re.I),
     "Stop-Process -Id <PID> of a process this session started (find it with Get-CimInstance Win32_Process)",
     "Stop-Process -Id 12345   # the PID your own Start-Process returned"),
    ("download-by-hand",
     # item 2 (2026-12-11): a read is allowed (curl without -o, or -o /dev/null / NUL; Invoke-WebRequest without -OutFile)
     re.compile(r"\b(Start-BitsTransfer|bitsadmin)\b|\b(Invoke-WebRequest|iwr|Invoke-RestMethod|irm)\b[^|;\n]*-OutFile\b|"
                r"\bwget\s+https?://|"
                r"\bcurl(\.exe)?\s+[^|;\n]*(-[a-zA-Z]*[oO]|--output)\b(?!\s+(/dev/null|NUL|\$null)(\s|$))", re.I),
     "a fetcher that names its host and checks the hash: fieldkit evidence fetch (pages), build-harness vault fetch "
     "(sources); every download is a door, say which and why",
     FK + " evidence fetch https://example.org/page"),
    ("registry-edit-by-hand",
     re.compile(r"\breg(\.exe)?\s+(add|delete|import)\b|\b(Set|New|Remove)-ItemProperty\b[^|;\n]*HK(LM|CU)", re.I),
     "a Windows 11 tweaks module (backup, preview, apply, undo): fieldkit win11 run MODULE preview|apply|undo",
     FK + " win11 run copilot preview"),
    # -- 2026-10-28 (O4): before sleep-to-wait, so a CI loop gets the CI tool. 103 hand-written wait loops and 210 gh
    #    status polls in 41 VAIO transcripts in one week; gh's own exit code merged #124 during a re-run
    ("ci-wait-by-hand",
     re.compile(r"\bgh\s+pr\s+checks\b[^|;\n]*--watch\b|\bgh\s+run\s+watch\b|"
                r"\b(until|while)\b[^\n]*\bgh\s+(pr\s+(checks|view)|run\s+(list|view))\b", re.I),
     "fieldkit ship ci-wait PR [--merge] (main: ci-wait --main, or a main run id; `ci-wait PR --merged` wakes at the merge "
     "itself), in the background: one wake when CI ends, the train's verdict (every check and workflow run of the head), the failed log tail on red",
     FK + " ship ci-wait 166 --merge"),
    ("sleep-to-wait",
     re.compile(r"\bStart-Sleep\s+(-s(econds)?\s+)?([1-9]\d|\d{3,})\b|(^|[;&|]\s*|\bdo\s+|\bthen\s+)sleep\s+([1-9]\d|\d{3,})\b", re.I),
     "fieldkit wait --until CMD --matches RE --timeout S (wait on the condition, never on a clock)",
     FK + ' wait --until "git log -1 --format=%h" --matches c75f600 --timeout 600'),
    # -- 2026-12-11 unhobbling item 2 (owner approved in Zero chat): rows removed because each only READ and crossed no
    #    boundary: lmstudio-log-by-hand (reading a log), hash-by-hand (hashing a file), office-by-hand (opening a
    #    document), network-diagnosis-by-hand (ipconfig and friends only show), tidy-audit-by-hand (git worktree list,
    #    git cherry only list). Their tools stay; they are offered, not forced.
]
#: PowerShell: ls is Get-ChildItem, so -r and -s are -Recurse there (the bash row above lets them through)
PS_LS = re.compile(r"(?<![\w-])ls(?![\w-])[^|;\n]*\s-(r|s)\b", re.I)
#: rows whose habit IS a search command: a search statement is judged for them (R5 fix 4 exempts it for the others)
SEARCH_ROWS = {"text-search-in-tree"}
#: rows judged on the raw command line: the delete exemption needs the quoted path
RAW_ROWS = {"permanent-delete"}
#: rows that are a boundary only when the search sweeps a broad folder (item 2, _sweeps)
SWEEP_ROWS = {"recursive-file-search", "folder-size", "text-search-in-tree"}
#: a script handed to a shell or an interpreter (`grep -c "x" f` is a count, not a script)
INNER = re.compile(r"\b(?:(?:ba|z|da)?sh|pwsh|powershell|python[\d.]*|py|cmd)(?:\.exe)?(?![\w.-])[\"']?[^|;&\n]*?"
                   r"\s(?:-c|-Command|/c)\s+"
                   r"([\"'])(.*?)\1", re.S | re.I)
SLEEP = re.compile(r"^\s*(Start-Sleep\s+(-s(econds)?\s+)?|sleep\s+)([1-9]\d|\d{3,})\b", re.I)
#: a refusal can be overridden only by saying why in the command itself, so the reason is on record
OVERRIDE = re.compile(r"#\s*toolrouter-ok:\s*\S", re.I)

# -- 2026-10-26 (owner: "fa permanent"): a session pushes a repository the owner-wide mandate covers ONLY through
#    fieldkit ship push (the gate, the log, fast-forward only), never by a hand-typed git push. The owner's own manual
#    path (GORILLA_OWNER_APPROVED in the owner's PowerShell) never passes through this router and stays the owner's.
#: G15.46 (inbox 554 + 560): a push behind a wrapper word (nohup, timeout, env, xargs, start...), a shell or
#: `cmd /c "..."` string, a brace group, a quoted `"git"` or a script file slipped past the router
_WRAP = (r"(?:(?:nohup|command|sudo|time|exec|setsid|call|builtin|xargs|env|start(?:\s+/\w+)*|nice(?:\s+-n\s*\d+)?|"
         r"timeout\s+\d+\S*|[!{])\s+)*")
GIT_PUSH = re.compile(r"(^|[;&|(]\s*|\bthen\s+|\bdo\s+|\s(?:-c|-Command|/c)\s+[\"']\s*)" + _WRAP +
                      r"(?:[\w]+=\S*\s+)*(?:[\"'][^\"']*[\\/]|[^\s\"';&|]*[\\/])?"
                      r"[\"']?git(\.exe)?[\"']?"
                      r"((?:\s+-C\s+(\"[^\"]+\"|'[^']+'|\S+)|\s+-c\s+\S+|\s+--[\w-]+(=\S+)?)*)\s+push\b(?!:)", re.I | re.M)
#: G18.49: `push:` is not git's push verb (`git push:x` is an unknown command to git); the text of a permission rule,
#: "Bash(git push:*)", in a file a command names was read as a push in a subshell
CD = re.compile(r"(?:^|[;&|]\s*)(?:cd|Set-Location|pushd)\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", re.I | re.M)
SHIP_PUSH = {"route": "git-push-by-hand",
             "use": "fieldkit ship push (under the owner-wide mandate: the pre-push gate, the log, fast-forward only; "
                    "push --tag vX for a new tag, ship gh-release vX for a release). GORILLA_OWNER_APPROVED stays the "
                    "owner's own manual path, typed by the owner, never by a session",
             "example": FK + " ship push --repo <the clone>"}


def _unquote(s):
    s = s[1:-1] if s[:1] in "\"'" and s[-1:] == s[:1] else s
    # Git Bash on Windows: /c/Users/... is C:/Users/... (Python on Windows reads /c/ as a folder named c)
    m = re.match(r"^/([A-Za-z])(/|$)", s)
    import os
    return f"{m.group(1).upper()}:/{s[3:]}" if m and os.name == "nt" else s


def covered_names():
    """The repository names the mandates on this computer cover (the packaged owner-wide.yaml when none is here), or
    None when the list is there and cannot be read: then no repository is known to be free."""
    try:
        from ..mandate import upkeep
    except ImportError:                                   # no mandate code: nothing is known to be covered
        return set()
    try:
        return set(upkeep.covered_repos())
    except Exception:  # noqa: BLE001 - a guard whose list cannot be read refuses; it never passes in silence
        return None


SCRIPT_REF = re.compile(r"(?:^|[\s;&|(\"'])((?:[\w.:~/\\-]*[\\/])?[\w.-]+\.(?:sh|bash|ps1|py|bat|cmd))(?=$|[\s;&|)\"'])", re.I)
PY_PUSH = re.compile(r"[\"']git(?:\.exe)?[\"']\s*,\s*(?:[\"'][^\"']*[\"']\s*,\s*)*[\"']push[\"']")
SCRIPT_MAX = 200_000
#: 2026-12-24 (G17.23): a test file holds pushes as EXAMPLES; naming one was a refused push 19 times in three days
TEST_FILE = re.compile(r"(?:^|[\\/])test_\w+\.py$", re.I)
#: text that is DATA, not a command (G15.46): the quoted note of a commit, an inbox note, echo/printf, a PR/issue body
TEXT_ARG = re.compile(r"(\bgit\b[^\n;&|]*?\bcommit\b[^\n;&|]*?\s(?:-\w*m|--message)[ =]\s*"
                      r"|\b(?:fieldkit|fk)(?:\.exe)?\s+inbox\s+add\b[^\n;&|]*?\s"
                      r"|\b(?:echo|printf|Write-Host|Write-Output)\s+(?:-\w+\s+)*"
                      r"|\s(?:--body|--title|--note|--why|--message)[ =]\s*)"
                      r"(\"[^\"\n]*\"|'[^'\n]*')", re.I)


def _text_out(command):
    """-> the command with the quoted text of a note blanked, so words inside it are never read as a command."""
    return TEXT_ARG.sub(lambda m: m.group(1) + '""', command)


#: READ IS NOT RUN (2026-12-22). `sed -n 1,130p tests/test_x.py`, `cat`, `grep`, `git add` on a file whose TEXT holds a
#: push (a test with push examples) were refused as a hand-typed push: seven refusals of plain reads in one day. Only
#: the programs below, which cannot run what they read, skip the scan; EVERY other way of naming a script is still
#: scanned, also the ways nobody listed (`. x.sh`, `bash < x.sh`, `timeout 5 ./x.sh`, a bare `x.bat`).
READERS = {"cat", "head", "tail", "wc", "ls", "stat", "file", "diff", "cmp", "grep", "egrep", "fgrep", "echo", "cd",
           "pushd", "cut", "tr", "nl", "dir", "type", "findstr", "get-content", "select-string"}
GIT_READS = re.compile(r"git(?:\s+-C\s+\S+)?\s+(?:add|diff|log|show|status|blame|ls-files|grep)(?=\s|$)")
SED_PRINT = re.compile(r"sed\s+-n\s+[\"']?\d+(?:,\d+)?p[\"']?(?:\s+[^\s-]\S*)*")
#: an option that makes a reader write a file or start a program
READER_ACTS = re.compile(r"\s(?:--(?:output|ext-diff|pre|exec|compress-program|open-files-in-pager)\b|-O)")
#: `sort` can write (-o) and `uniq` can (a second file name): only their plain forms read
SORT_READ = re.compile(r"sort(?:\s+-[bdfghinrsuVz]+|\s+-k\s*[\d.,bdfginrV]+|\s+-t\s*(?:\S|'[^']'|\"[^\"]\"))*(?:\s+[^\s-]\S*)*")
UNIQ_READ = re.compile(r"uniq(?:\s+-[cdiuz]+)*")
QUIET = re.compile(r"\d?>\s*(?:&\d|/dev/null|nul)(?![\w./-])", re.I)
UNSAFE_TEXT = re.compile(r"\$\(|`|<\(|<<|\beval\b")


def _reader(stage):
    stage = stage.strip()
    if not stage or READER_ACTS.search(stage):
        return False
    word = stage.split()[0]
    if word == "git":
        return bool(GIT_READS.match(stage))
    if word == "sed":
        return bool(SED_PRINT.fullmatch(stage))
    if word in ("sort", "uniq"):
        return bool((SORT_READ if word == "sort" else UNIQ_READ).fullmatch(stage))
    return word.lower() in READERS


#: a here-document whose word is quoted: the shell hands its lines to the program as they are
QUOTED_DOC = re.compile(r"<<\s*(['\"])(\w+)\1([^\n]*)\n(.*?)^\2$", re.S | re.M)
PY_STDIN = re.compile(r"(?:^|[;&|\n])\s*(?:python3?|py)(?:\.exe)?\s*-?\s*$")
#: every way a Python text could start a file it names; one of these words and its lines are scanned as before
PY_STARTS = re.compile(r"subprocess|popen|\bsystem\b|exec|eval|(?<!\bre\.)compile\(|spawn|fork|runpy|importlib|import_module|"
                       r"__|getattr|vars\(|ctypes|multiprocessing|asyncio|\bpty\b|startfile|\brun|\bproc\b|globals|"
                       r"builtins|\bnt\b|posix", re.I)


def _heredocs_out(command):
    """G17.23: -> (the command with its quoted here-documents blanked, same length; the spans of those that are Python
    text and cannot start a file). Reading a test beside a here-document was refused as a hand-typed push. Any doubt
    about where a here-document begins (an open quote or a # before it) gives the command back as it is."""
    out, spans = command, []
    for m in QUOTED_DOC.finditer(command):
        before = out[:m.start()]
        if "#" in before or before.count("'") % 2 or before.count('"') % 2 or "\\" in before:
            return command, []
        if PY_STDIN.search(before) and not PY_STARTS.search(m.group(4)):
            spans.append((m.start(4), m.end(4)))
        blank = re.sub(r"[^\n]", " ", m.group(4) + m.group(2))
        out = before + " " * (m.start(3) - m.start()) + m.group(3) + "\n" + blank + out[m.end():]
    return out, spans


def read_only_spans(command):
    """-> [(start, end)] of the parts of the command that only READ files: every program of the pipeline is a reader
    and nothing is written. [] when the text cannot be read safely (an open quote, a substitution, a here-document,
    eval): then nothing skips the scan."""
    command, spans = _heredocs_out(command)
    if UNSAFE_TEXT.search(command):
        return []
    text = QUIET.sub(lambda m: " " * len(m.group(0)), command)       # `2>&1`, `2>/dev/null`: same length, same offsets
    start, stages, stage_at, writes, quote, i, n = 0, [], 0, False, "", 0, len(text)

    def close(end):
        nonlocal start, stages, stage_at, writes
        stages.append(text[stage_at:end])
        if not writes and all(_reader(s) for s in stages):
            spans.append((start, end))
        start, stages, stage_at, writes = end + 1, [], end + 1, False

    while i < n:
        c = text[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c == "\\":
            i += 1
        elif c in "<>":
            writes = True
        elif c == "|" and text[i + 1:i + 2] != "|":
            stages.append(text[stage_at:i])
            stage_at = i + 1
        elif c in ";&|\n":
            close(i)
            if text[i + 1:i + 2] == c:
                i += 1
                start = stage_at = i + 1
        i += 1
    if quote:
        return []
    close(n)
    return spans


#: G18.49: the ways a Python file reaches its own docstrings, comments or source; any of them and nothing is removed
SELF_READ = re.compile(r"\b(?:exec|eval|compile)\s*\(|__doc__|__file__|__loader__|__spec__|\blinecache\b|"
                       r"\b(?:getdoc|get_docstring|getcomments|get_source|getsource\w*)\b|\bargv\s*\[\s*0\s*\]")


def python_code_text(text):
    """G18.14: -> the text of a Python file with its comments and docstrings removed, so a prose line that starts with
    the words of a push is not judged as a shell line. A file it cannot parse (or any doubt) gives the whole text back:
    the narrow reading says 'safe' only when it saw everything (DON'T guard.a-narrow-reading-falls-back-when-unsure)."""
    import ast
    import io
    import tokenize
    if SELF_READ.search(text):
        return text   # the file may run its own text: the whole text decides
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return text
    lines = text.split("\n")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str) and first.end_lineno):
                head = lines[first.lineno - 1].encode()[:first.col_offset]
                tail = lines[first.end_lineno - 1].encode()[first.end_col_offset or 0:].strip()
                if head.strip() or (tail and not tail.startswith(b"#")):
                    return text   # G18.49: code shares a line with the docstring: the whole text decides
                for n in range(first.lineno - 1, first.end_lineno):
                    lines[n] = ""
    try:
        for tok in tokenize.generate_tokens(io.StringIO("\n".join(lines)).readline):
            if tok.type == tokenize.COMMENT:
                r, c = tok.start
                lines[r - 1] = lines[r - 1][:c]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return text
    return "\n".join(lines)


def _script_text(path):
    """-> the code of a script file, at most SCRIPT_MAX bytes; "" when it is not there or cannot be read."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(SCRIPT_MAX)
    except OSError:
        return ""
    return python_code_text(text) if path.lower().endswith(".py") else text


def script_push_folder(command, cwd=""):
    """G15.46: -> the folder a script FILE named in the command pushes from (a hand-typed push put in a file, then run
    in the background, is still a hand-typed push), or None. Reads only files that exist, at most SCRIPT_MAX bytes.
    A script named only to a program that reads it (`read_only_spans`) is not run, so its text is not scanned."""
    import os
    where = cwd or os.getcwd()
    reads = read_only_spans(command or "")
    for ref in SCRIPT_REF.finditer(command or ""):
        if TEST_FILE.search(ref.group(1)) or any(a <= ref.start(1) < b for a, b in reads):
            continue
        f = os.path.join(_folder(command, ref.start(), where), os.path.expanduser(_unquote(ref.group(1))))
        text = _script_text(f) if os.path.isfile(f) else ""
        if GIT_PUSH.search(text) or PY_PUSH.search(text):
            return _folder(command, ref.start(), where)
    return None


def push_repo(command, cwd=""):
    """-> the folder a hand-typed `git push` in the command pushes from, or None when there is no git push."""
    import os
    command = _text_out(command or "")
    m = GIT_PUSH.search(command)
    if not m:
        return script_push_folder(command, cwd)
    dash_c = re.findall(r"-C\s+(\"[^\"]+\"|'[^']+'|\S+)", m.group(3) or "")
    cds = [x for x in CD.finditer(command) if x.start() < m.start()]
    where = cwd or os.getcwd()
    if cds:
        where = os.path.join(where, os.path.expanduser(_unquote(cds[-1].group(1))))
    for c in dash_c:
        where = os.path.join(where, os.path.expanduser(_unquote(c)))
    return where


GH_MERGE = re.compile(r"(?:^|[;&|(]\s*|\b(?:then|do)\s+)(?:\w+=\S*\s+)*(?:[\"'][^\"']*[\\/]|[^\s\"';&|]*[\\/])?"
                      r"gh(?:\.exe)?[\"']?\s+pr\s+merge\b(?![^;&|\n]*\s--(?:disable-auto|help)\b)(?P<args>[^;&|\n]*)", re.I | re.M)
SHIP_MERGE = {"route": "gh-pr-merge-by-hand",
              "use": "fieldkit ship push --auto (merge bound to the pushed commit, both OS checks required), "
                     "or fieldkit ship train for declared PRs",
              "example": FK + " ship push --auto"}
WRONG_CHECKOUT = {"route": "ship-push-wrong-checkout",
                  "use": "run fieldkit ship push in this job's own worktree: that --repo / cd is another checkout of "
                         "the same repository, on another branch",
                  "example": FK + " ship push --auto"}


def _folder(command, upto, cwd):
    """Where the command is at offset upto: the call's cwd, moved by the last `cd` before it."""
    import os
    cds = [x for x in CD.finditer(command) if x.start() < upto]
    where = cwd or os.getcwd()
    return os.path.join(where, os.path.expanduser(_unquote(cds[-1].group(1)))) if cds else where


def other_checkout(command, cwd):
    """-> WRONG_CHECKOUT when `ship push` (not --tag) aims at another checkout of the session's repository."""
    m = cwd and re.search(_AT + "(?:fieldkit|" + _PY + r"fieldkit)[\"']?\s+ship\s+push\b(?P<args>[^;&|\n]*)", command, re.I | re.M)
    if not m or "--tag" in m.group("args"):
        return None
    import os
    from ..method.ship import git
    where = _folder(command, m.start(), cwd)
    to = re.search(r"--repo[\s=]+(\"[^\"]+\"|'[^']+'|\S+)", m.group("args"))
    if to:
        where = os.path.join(where, os.path.expanduser(_unquote(to.group(1))))
    try:
        seen = [git(d, "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel",
                    "--abbrev-ref", "HEAD").stdout.split("\n")[:3] for d in (cwd, where)]
    except Exception:  # noqa: BLE001 - not a folder (or no git): nothing to say
        return None
    if any(len(s) < 3 for s in seen):
        return None
    (common, top, mine), (common2, top2, other) = seen
    same_repo = common and common == common2 and top != top2
    if not (same_repo and mine != other and mine not in ("main", "master", "HEAD")):
        return None
    top = seen[0][1]                                  # G19.303: name the job's own folder, the model need not guess it
    return {**WRONG_CHECKOUT, "use": WRONG_CHECKOUT["use"] + f"; this job's own folder is {top} (cd there, run it)"}


def _covered(name, names):
    known = covered_names() if names is None else names
    return known is None or name in known


def push_refusal(command, cwd="", names=None):
    """-> the route when the command hand-types a git push or `gh pr merge` in a clone a mandate covers, or aims
    ship push at another checkout of the session's repository; else None."""
    command = command or ""
    merge = GH_MERGE.search(command)
    where, hit = push_repo(command, cwd), SHIP_PUSH
    slug = merge and re.search(r"(?:\s-R|\s--repo)[\s=]+[\"']?([^\s\"']+)", merge.group("args"))
    if merge:
        where, hit = _folder(command, merge.start(), cwd), SHIP_MERGE
    if where is None:
        return other_checkout(command, cwd)
    try:
        from ..mandate import proofs, upkeep
        if not upkeep.git_here()[0]:                      # never run macOS's /usr/bin/git stub (a dialog)
            return None
        name = slug.group(1).rstrip("/").rsplit("/", 1)[-1] if slug else proofs.where(where)[0]
    except Exception:  # noqa: BLE001 - not a clone (or no git): nothing to say
        return None
    return _with_list_note(hit, names) if name and _covered(name, names) else None


def _with_list_note(hit, names):
    """G19.303: fail closed, but when the covered list could not be read say so (that is why every push reads as mandated)."""
    if names is None and covered_names() is None:
        return {**hit, "use": hit["use"] + "; the covered list could not be read: fieldkit mandate doctor"}
    return hit


# -- 2026-10-27 (CRASH ~04:14: the laptop lost power below Windows while a session ran a full pre-commit suite AND a
#    mutate at once, both outside the guard, on top of goal workers compiling). Owner, verbatim: "guard obligatoriu prin
#    tool router". On Windows a heavy command runs ONLY under `fieldkit guard --` (one machine-wide slot, the preflight,
#    the fan check, the governor that brakes at thermal.build_target), or on the other computer. `fieldkit admit` alone
#    queues but does not brake, so it is not enough. A commit in a Fieldkit checkout runs the full suite in its hook.
_AT = (r"(?:^|[;&|(]\s*|\s--\s+|\b(?:then|do|time|nice|nohup|exec|env)\s+|\btimeout\s+\d+\S*\s+|\s-c\s+[\"']\s*)"
       r"(?:\w+=\S*\s+)*(?:[\"']?[^\s\"';&|]*[\\/])?")
_PY = r"(?:python[\d.]*|py|\"?\$\{?PY\}?\"?)(?:\.exe)?[\"']?(?:\s+-[^m\s]\S*)*\s+-m\s+"
HEAVY = [
    ("mutate", re.compile(_AT + r"(?:fieldkit(?:\.exe)?[\"']?|" + _PY + r"fieldkit)\s+mutate\b", re.I | re.M)),
    ("admit-suite", re.compile(_AT + r"(?:fieldkit(?:\.exe)?[\"']?|" + _PY + r"fieldkit)\s+admit\s+suite\b", re.I | re.M)),
    ("cargo", re.compile(_AT + r"cargo(?:\.exe)?[\"']?(?:\s+\+\S+)?\s+(?:build|test|check|clippy|run|install|bench|doc)\b",
                         re.I | re.M)),
    ("go", re.compile(_AT + r"go(?:\.exe)?[\"']?\s+(?:build|test|install|vet)\b", re.I | re.M)),
    ("js-build", re.compile(_AT + r"(?:(?:npm|pnpm|yarn)(?:\.cmd)?\s+(?:run\s+)?build|(?:npx\s+)?vite\s+build)\b", re.I | re.M)),
    ("native-build", re.compile(_AT + r"(?:make|mingw32-make|nmake|msbuild|ninja)(?:\.exe)?\b|\bcmake\s+--build\b|"
                                      r"\bmach(?:\.py)?\s+build\b", re.I | re.M)),
]
PYTEST = re.compile(_AT + r"(?:pytest(?:\.exe)?[\"']?|" + _PY + r"pytest)([^;&|\n]*)", re.I | re.M)
#: pytest flags that take a value (the value is not a test path)
_PYTEST_VAL = {"-k", "-m", "-p", "-o", "-c", "-W", "--basetemp", "--rootdir", "--deselect", "--ignore", "--tb",
               "--timeout", "--maxfail", "--durations", "-r", "--junitxml", "--confcutdir"}
GUARDED = re.compile(r"(?:\bfieldkit(?:\.exe)?[\"']?|-m\s+fieldkit)\s+guard\b|\bfieldkit\.thermal\.buildguard\b", re.I)
#: the work runs on the other computer (the VAIO: thermald, a desktop-class cooler), not on this laptop
REMOTE = re.compile(r"(?:^|[;&|]\s*)ssh(?:\.exe)?\s|\bfieldkit(?:\.exe)?\s+(?:task\s+start|peers\s+link\s+(?:run|send|ask))\b|"
                    r"\s--on\s+(?!this\b|local\b)\S", re.I | re.M)
GIT_COMMIT = re.compile(r"(^|[;&|(]\s*|\bthen\s+|\bdo\s+)(?:\w+=\S*\s+)*(?:[\"']?[^\s\"';&|]*[\\/])?git(\.exe)?[\"']?"
                        r"((?:\s+-C\s+(\"[^\"]+\"|'[^']+'|\S+)|\s+-c\s+\S+|\s+--[\w-]+(=\S+)?)*)\s+commit\b", re.I | re.M)
SEARCH = re.compile(r"^\s*(?:[^\s\"';&|]*[\\/])?(?:grep|egrep|fgrep|rg|ag|findstr|select-string|git\s+(?:-C\s+\S+\s+)?grep)"
                    r"(?:\.exe)?\b(?![^\n]*(?:\s-c\s|\$\(|`|\s--exec\b|\s-x\b))", re.I)
HEAVY_GUARD = {"route": "heavy-work-outside-the-guard",
               "use": "fieldkit guard -- <the command> (one machine-wide slot, the preflight, the fan check and the "
                      "governor that brakes at thermal.build_target), or run it on the VAIO (fieldkit task start BRIEF "
                      "--on peer). Never two heavy jobs at once on this laptop (crash 2026-10-27 04:14)",
               "example": FK + " guard -- python -m pytest -q tests"}


def _pytest_heavy(args):
    """-> True when a pytest call runs a whole suite or many files (more than 3 test files, a folder, or none)."""
    toks, paths, skip = args.split(), [], False
    for t in toks:
        if skip:
            skip = False
            continue
        if t.startswith("-"):
            if t == "-n" or t.startswith("-n=") or t.startswith("--numprocesses"):
                return True                               # xdist: every core
            skip = t in _PYTEST_VAL
            continue
        if t.startswith((">", "2>", "<")):
            break
        paths.append(t.strip("\"'"))
    if not paths:
        return True
    files = {p.split("::")[0] for p in paths}
    return any(not f.lower().endswith(".py") for f in files) or len(files) > 3


def _is_fieldkit_checkout(where):
    import os
    d = os.path.abspath(where)
    while True:
        if os.path.isfile(os.path.join(d, "hooks", "pre-commit")) and os.path.isdir(os.path.join(d, "fieldkit")):
            return True
        up = os.path.dirname(d)
        if up == d:
            return False
        d = up


#: a statement that only asks for help (`--help`, `-h` as a word of its own) runs no heavy work
HELP = re.compile(r"\s(?:--help|-h)(?=\s|$)")


def _inner_script(m):
    """-> the text of a -c / -Command argument to judge as a command. A shell's script is judged whole. Python's -c
    is Python code: its words are data (relapse audit 2026-12-21: a read-only `python -c` whose regular expression
    held the word pytest was refused as a test run), except a real test run inside it (`pytest.main(`)."""
    prog, code = m.group(1), m.group(3)
    if re.search(r"(?:^|[\\/])(?:python[\d.]*|py)(?:\.exe)?$", prog.strip("\"'"), re.I):
        return "pytest" if re.search(r"\bpytest\.main\s*\(", code) else ""
    return code


#: a statement that is ONLY the text check of the proof plans: `--check-plans` is the first word after `mutate` (the
#: tool then never reaches its test runner) and nothing in the statement starts another program ($( ... ) or backticks)
PLANS_CHECK = re.compile(r"\s*(?:\w+=\S*\s+)*(?:[\"']?[^\s\"';&|]*[\\/])?(?:fieldkit(?:\.exe)?|" + _PY +
                         r"fieldkit)\s+mutate\s+--check-plans\b(?![^\n]*(?:\$\(|`))", re.I)


def heavy_refusal(command, cwd="", platform=None):
    """-> HEAVY_GUARD when, on Windows, the command runs heavy work outside `fieldkit guard` and not on the other
    computer; else None. Heavy: a pytest suite (no path, a folder, more than 3 files, -n), fieldkit mutate, fieldkit
    admit suite, cargo/go builds and tests, npm/vite builds, make/msbuild/ninja/cmake --build/mach build. A git
    commit is NOT heavy: the pre-commit hook runs no pytest locally (tests run in CI), so it is never refused."""
    import os
    platform = sys.platform if platform is None else platform
    if platform != "win32" or not command or GUARDED.search(command) or REMOTE.search(command):
        return None
    # quoted text is data (`grep -n "a\|go test" f` was refused 2026-10-27), except a shell's -c / -Command script,
    # which is judged as a command of its own
    inner = [_inner_script(m) for m in re.finditer(r"(\S*)\s+-(?:c|Command)\s+([\"'])(.*?)\2", command, re.S)]
    raw, command = command, "\n".join([_quoted(command).sub('""', command)] + inner)
    # 2026-10-27 (#108 fix 5): the words of a search are its pattern, not a command (`grep -n -- pytest f`); a
    # search statement is dropped whole, the statements around it are still judged (`grep x f; pytest` is heavy)
    # relapse audit 2026-12-21: asking a heavy tool for its help (`fieldkit mutate --help | grep plan`) runs nothing
    # G17.102 (2026-12-23): `fieldkit mutate --check-plans [BASE]` reads the proof plans as text and runs nothing (about
    # a second); refused as heavy, the check of 266 dead proof rows would have waited for a place behind real test runs
    command = "".join("" if SEARCH.match(p) or HELP.search(p) or PLANS_CHECK.match(p) else p
                      for p in re.split(r"(;|&&|\|\||\||\n)", command))
    if any(p.search(command) for _, p in HEAVY):
        return HEAVY_GUARD
    if any(_pytest_heavy(m.group(1)) for m in PYTEST.finditer(command)):
        return HEAVY_GUARD
    return None


HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.S | re.M)


#: Python or PowerShell code fed through a shell heredoc that contains backslashes: the Bash tool's quoting turns
#: '\\\\' into '\\' and '\\n' into a newline inside the code (2026-10-18: about eight broken edits in one night, NUL
#: bytes, a form feed in a release page, regexes that matched nothing; a memory had warned for a week)
#: R5 (2026-10-28, 247 refusals): with a quoted delimiter (<<'EOF') bash passes the body byte for byte; unquoted, it
#: rewrites only a double backslash, backslash-dollar, backslash-backtick and backslash-newline. Only that is refused.
CODE_HEREDOC = re.compile(r"\b(python[0-9.]*|py)(\.exe)?\s+-\s*<<-?\s*(['\"]?)(\w+)\3[^\n]*\n(.*?)^\s*\4\s*$", re.S | re.M)
SHELL_ESCAPE = re.compile(r"\\[\\$`\n]")


def _statements(cmd):
    """-> [(start, end, text)] of the statements between ; && || | and newlines. A separator inside quotes is text
    (2026-12-24: `grep "a\\|b" f` was cut at the bar, and its last backslash was read as the root of the disk)."""
    out, pos = [], 0
    quotes = [m.span() for m in _quoted(cmd).finditer(cmd)]
    for m in re.finditer(r";|&&|\|\||\||\n", cmd):
        if any(a < m.start() < b for a, b in quotes):
            continue
        out.append((pos, m.start(), cmd[pos:m.start()]))
        pos = m.end()
    return out + [(pos, len(cmd), cmd[pos:])]


def _hit(name, pat, cmd):
    """R5 fix 4 (2026-10-28): a row's match counts only when its first word stands outside a quoted string and outside
    a search statement (`git commit -m "no robocopy"`, `grep -n Get-FileHash f` were refused). A shell's -c / -Command
    script is judged as a command of its own. The delete row reads the raw line (its exemption needs the quoted path)."""
    if name in RAW_ROWS:
        return bool(pat.search(cmd))
    dead = [m.span() for m in _quoted(cmd).finditer(cmd)]
    searches = [(a, b) for a, b, t in _statements(cmd) if SEARCH.match(t)]
    if name not in SEARCH_ROWS:
        dead += searches
    for m in pat.finditer(cmd):
        first = m.start() + len(m.group(0)) - len(m.group(0).lstrip(" \t;&|"))
        if not any(a <= first < b for a, b in dead):
            return True
    for m in INNER.finditer(cmd):
        if _hit(name, pat, m.group(2)):
            return True
    return False


def _sampling(cmd):
    """R5 fix 2: every long sleep has a real statement before AND after it, outside a loop: a sampling interval
    (measure, wait, measure again), not a wait for something to finish."""
    if re.search(r"(^|[;&|\s])(while|until|for|do|foreach)\b", cmd, re.I):
        return False
    parts = [t.strip() for _, _, t in _statements(cmd)]
    for i, t in enumerate(parts):
        if SLEEP.match(t):
            real = [x for x in parts if x and not SLEEP.match(x)]
            if not ([x for x in parts[:i] if x in real] and [x for x in parts[i + 1:] if x in real]):
                return False
    return True


# -- TESTS ONCE (owner, 2026-11-15: "All the tests for all the projects run on GitHub's computers, so we do not overload
#    our computers"). The pre-commit hook stopped running pytest that day, but a model could still type `python -m
#    pytest` in a shell and nothing refused it (Zero ran 36 tests by hand on PR 533 the same evening). Every test runner
#    is refused here, on every system: push, and GitHub CI runs the covering tests (`fieldkit testcost staged` names
#    them). The one way through is the hook's own owner switch, FIELDKIT_LOCAL_TESTS=1, for a debugging session the
#    owner asked for. `# toolrouter-ok:` opens it only when no test runner is actually executed (F3.3, owner
#    2026-11-22): a note that merely names pytest in its own text is data; a real runner stays refused.
LOCAL_TESTS_ENV = "FIELDKIT_LOCAL_TESTS"
GO_TEST = re.compile(_AT + r"go(?:\.exe)?[\"']?\s+test\b", re.I | re.M)
TEST_RUNNERS = [
    re.compile(_AT + r"(?:pytest(?:\.exe)?[\"']?|" + _PY + r"(?:pytest|unittest))(?![\w-])", re.I | re.M),
    GO_TEST,
    re.compile(_AT + r"cargo(?:\.exe)?[\"']?(?:\s+\+\S+)?\s+(?:test|nextest)\b", re.I | re.M),
    re.compile(_AT + r"(?:npm|pnpm|yarn|bun)(?:\.cmd)?\s+(?:run\s+)?test\b|(?:^|[;&|]\s*)(?:npx\s+)?(?:vitest|jest)\b", re.I | re.M),
]
#: a mutation run (rules: "a new check needs a test that proves it can fail") runs its tests by design; on Windows the
#: heavy-work rule still puts it under the guard
MUTATE_RUN = re.compile(r"(?:\bfieldkit(?:\.exe)?[\"']?|-m\s+fieldkit)\s+mutate\b[^;&|\n]*", re.I)
LOCAL_TESTS = {"route": "tests-run-in-github-ci",
               "use": "commit and push (fieldkit ship push --auto): GitHub CI runs the covering tests on Linux and "
                      "Windows; `fieldkit testcost staged` names them. Tests never run on our computers unless the owner "
                      "asked for a local debugging run (then " + LOCAL_TESTS_ENV + "=1 in front of the command)",
               "example": FK + " ship push --auto"}


# -- G3.6 (P53, roadmap 1.3): a raw `go build` / `go install` skips the recipe that stamps the version and checks the
#    binary, so it is refused on every system, under the guard too. rules/CORE.md BUILDS.
GO_BUILD_CMD = re.compile(_AT + r"go(?:\.exe)?[\"']?(?:\s+-C\s+\S+)?\s+(?:build|install)\b", re.I | re.M)
GO_BUILD = {"route": "go-build-by-hand",
            "use": "fieldkit emerge (every build goes through a recipe): fieldkit emerge list, then "
                   "fieldkit emerge run RECIPE",
            "example": FK + " emerge list"}


_QUOTE_LINE = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'")
_QUOTE_ANY = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", re.S)


def _quoted(command):
    """The quoted text of a command, as the shell sees it: a quote may span lines (a commit message on several lines
    whose second line says `cargo test` was refused, relapse audit 2026-12-21). With a heredoc the body is not shell
    quoting, so a stray apostrophe there must not hide the commands after it: quotes then end at the line end."""
    return _QUOTE_LINE if "<<" in command else _QUOTE_ANY


def _as_run(command):
    """The command without its data: quoted text and search statements are dropped, a shell's -c script is kept."""
    inner = [m.group(2) for m in re.finditer(r"\s-(?:c|Command)\s+([\"'])(.*?)\1", command, re.S)]
    cmd = "\n".join([_quoted(command).sub('""', command)] + inner)
    return "".join("" if SEARCH.match(x) else x for x in re.split(r"(;|&&|\|\||\||\n)", cmd))


def local_tests_refusal(command, environ=None):
    """-> LOCAL_TESTS when the command runs a test runner (pytest, python -m unittest, go test, cargo test, npm/yarn/
    pnpm/bun test, vitest, jest) and the owner's switch is not set; else None. Quoted text and search statements are
    data, as in heavy_refusal; a shell's -c script is judged."""
    import os
    env = os.environ if environ is None else environ
    if not command or env.get(LOCAL_TESTS_ENV) == "1" or re.search(r"(?:^|[;&|(\s])" + LOCAL_TESTS_ENV + r"=1\b", command):
        return None
    cmd = MUTATE_RUN.sub("", _as_run(command))   # `fieldkit mutate -- pytest ...`: the rules' own proof a check can fail
    hit = next((p for p in TEST_RUNNERS if p.search(cmd)), None)
    if hit is None:
        return None
    if hit is GO_TEST:
        return dict(LOCAL_TESTS, then="Then wait for CI in the background with fieldkit ship ci-wait and the PR number "
                                      "the push printed.")
    return LOCAL_TESTS


# -- F3.3 (owner 2026-11-22: "A la amandoua este aprobat."): clean read-only find / cat / sed -n / wc inside a git
#    checkout are allowed. Never -exec, -delete, -fprint, a redirect, sed -i, an absolute or parent path, or a
#    substitution; anything else in the line keeps its own rule.
_FIND_BAD = re.compile(r"\s-(?:exec|execdir|ok|okdir|delete|fprint\w*|fls)(?![\w-])", re.I)
_NOISE = re.compile(r"\s*\d?>\s*/dev/null|\s*\d?>&\d")
_RO_PATH = r"""(?!/|~|\$|[A-Za-z]:|-|\.\.)[^\s<>|;&`$"']+"""
_RO_OPT = (r"""(?:-(?:i?name|i?path|type|maxdepth|mindepth|size|mtime|newer|empty|print|prune|o|a|not)|!|\(|\)"""
           r"""|(?!/|\\|\.\.|~|[A-Za-z]:)[\w.*?\[\]/\\+-]+|"[^"\n]*"|'[^'\n]*')""")
_RO_FIND = re.compile(r"find(?:\s+" + _RO_PATH + r")*(?:\s+" + _RO_OPT + r")*")
_RO_CAT = re.compile(r"cat(?:\s+-[nAbEsTv]+)?(?:\s+" + _RO_PATH + r")+")
_RO_SED = re.compile(r"sed\s+-n\s+(['\"]?)[\d,$]+p\1(?:\s+" + _RO_PATH + r")+")
_RO_WC = re.compile(r"wc(?:\s+-[lwcmL]+)*(?:\s+" + _RO_PATH + r")*")


def in_git_checkout(cwd):
    """True when `cwd` is inside a git checkout (a .git folder or file on the way up)."""
    if not cwd:
        return False
    p = os.path.abspath(cwd)
    while True:
        if os.path.exists(os.path.join(p, ".git")):
            return True
        q = os.path.dirname(p)
        if q == p:
            return False
        p = q


def readonly_clean(command, cwd=""):
    """True when every statement of `command` is a clean read-only find, cat, sed -n or wc and `cwd` is a git checkout."""
    if not command or not in_git_checkout(cwd) or re.search(r"[`<]|\$\(", command):
        return False
    for _, _, st in _statements(command):
        st = _NOISE.sub("", st).strip()
        if not st or ">" in st or _FIND_BAD.search(" " + st):
            return False
        if not any(r.fullmatch(st) for r in (_RO_FIND, _RO_CAT, _RO_SED, _RO_WC)):
            return False
    return True



PFIND_ROUTE = {"route": "text-search-in-tree", "use": "pfind for text and code references",
               "example": "pfind --content -- needle"}
SIZE_FIND_ROUTE = {"route": "recursive-file-search", "use": "fieldkit size find for filesystem inventory",
                   "example": FK + " size find --name '*.py' --paths ."}
SIZE_ROUTE = {"route": "folder-size", "use": "fieldkit size for measurements", "example": FK + " size ."}
READ_ROUTE = {"route": "static-file-read", "use": "fieldkit size find for bounded static reads",
              "example": FK + " size find --tail 20 log.txt"}
RAW_SEARCH = (
    (re.compile(_AT + r"(?:rg(?:\.exe)?\s+--files\b|find\s+|Get-ChildItem\b|gci\s+)", re.I | re.M), SIZE_FIND_ROUTE),
    (re.compile(_AT + r"(?:rg|grep|egrep|fgrep|ag|findstr|select-string|sls)(?:\.exe)?(?:[\"']?\s)", re.I | re.M), PFIND_ROUTE),
    (re.compile(_AT + r"(?:du|ncdu)(?:\.exe)?\s", re.I | re.M), SIZE_ROUTE),
    (re.compile(_AT + r"(?:head|tail|cat|Get-Content|tc|gc)(?:\.exe)?(?:[\"']?\s)", re.I | re.M), READ_ROUTE),
)
FOLLOW = re.compile(r"\s(?:--follow(?:=(?:name|descriptor))?|-\w*[fF]\w*|-Wait)(?=\s|$)", re.I)


#: unhobbling item 2 (owner approved 2026-12-11): a search is a boundary only when it sweeps a whole disk, a home folder,
#: AppData or a system folder (2026-10-18: Get-ChildItem -Recurse over AppData ran 10 minutes). Anywhere else it is a
#: targeted read and is allowed: grep / cat / head on a file, rg or find in a project folder.
_BROAD = re.compile(r"""(?:[A-Za-z]:|/[A-Za-z])?[\\/]*"""
                    r"""(?:|~|\$HOME|\$env:USERPROFILE|\$env:LOCALAPPDATA|\$env:APPDATA|\.\.(?:[\\/]+\.\.)*|"""
                    r"""Users(?:[\\/]+[^\\/]+(?:[\\/]+AppData(?:[\\/]+(?:Local|Roaming|LocalLow))?)?)?|"""
                    r"""home(?:[\\/]+[^\\/]+)?|Windows|Program Files(?: \(x86\))?|ProgramData|usr|etc|var|opt|proc|sys|mnt)"""
                    r"""[\\/]*""", re.I)


def broad(path):
    """True when `path` is a whole disk, a home folder, AppData or a system folder (or empty: nothing to judge)."""
    p = (path or "").strip().strip("\"'")
    return bool(p) and bool(_BROAD.fullmatch(p))


_ARG = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|[^\s\"']+")


def _sweeps(statement, cwd=""):
    """True when a search statement names a broad folder, or names none (or `.`) and runs in a broad folder. An unknown
    folder (no cwd) counts as broad: the router fails closed."""
    words = [w.strip("\"'") for w in _ARG.findall(statement)[1:]]
    paths = [w for w in words if not w.startswith("-") and not re.fullmatch(r"/[A-Za-z?]{1,2}", w)    # /s is a switch
             and (re.search(r"[\\/~$:]", w) or w in (".", ".."))]
    here = not cwd or broad(cwd)
    return any(here if p in (".", "./", ".\\") else broad(p) for p in paths) or (not paths and here)


def search_route(command, cwd=""):
    """Find covered searches outside quoted data and inside recognized shell wrappers. Item 2: only a search that
    sweeps a broad folder (_sweeps) is routed; reads of a file (cat, head, tail) are never refused."""
    quoted = [m.span() for m in _quoted(command).finditer(command)]
    for offset, _, statement in _statements(command):
        if not _sweeps(statement, cwd):
            continue
        if re.match(r"^\s*cat\s+(?:[<>]|/proc/|/sys/)", statement):
            continue
        if re.match(r"^\s*(?:tail|Get-Content|gc)(?:\.exe)?\s", statement, re.I) and FOLLOW.search(statement):
            continue
        for pattern, route in RAW_SEARCH:
            if route is READ_ROUTE:
                continue                              # item 2: reading a file is never a boundary
            for match in pattern.finditer(statement):
                start = offset + match.start()
                if not any(left < start < right for left, right in quoted):
                    return route
    for wrapped in INNER.finditer(command):
        if result := search_route(wrapped.group(2), cwd) or _scripted_walk(wrapped.group(2), cwd):
            return result
    return None

#: P44: a scripted wrapper (python -c "os.walk(...)") is the same tree walk as `find`; judged like one
_WALK = re.compile(r"\bos\.walk\s*\(|\.rglob\s*\(|\bglob(?:\.i?glob)?\s*\([^)]*\*\*|\bscandir\s*\(", re.I)

def _scripted_walk(script, cwd=""):
    """SIZE_FIND_ROUTE when interpreter code walks a tree from a broad folder (a literal path, or the cwd), else None."""
    if not _WALK.search(script):
        return None
    paths = [m[1] or m[2] for m in re.finditer(r"\"([^\"\n]*)\"|'([^'\n]*)'", script)]
    paths = [p for p in paths if re.search(r"[\\/~$:]", p) or p in (".", "..")]
    here = not cwd or broad(cwd)
    if any(here if p in (".", "./", ".\\") else broad(p) for p in paths) or (not paths and here):
        return SIZE_FIND_ROUTE
    return None


def search_rewrite(command, result):
    if result == READ_ROUTE:
        from . import say
        return say.read_rewrite(command)
    # Translate only simple commands with an unambiguous single query or path.
    rg = re.fullmatch(r"\s*rg\s+(?:-n\s+)?(-F\s+)?(?:--\s+)?([\w.]+)(\s+[\w./:\\\\-]+)?\s*", command)
    if rg and result == PFIND_ROUTE:
        fixed, query, paths = rg.groups()
        mode = "" if fixed else " --regex"
        return f"python -B -m fieldkit.desk.pfind --content{mode} -- {query}{paths or ''}"
    du = re.fullmatch(r"\s*du\s+-sh\s+([\w./:\\\\-]+)\s*", command)
    if du and result == SIZE_ROUTE:
        return f"{FK} size --depth 0 {du[1]}"
    if result == SIZE_FIND_ROUTE:
        gci = re.match(r"^\s*(?:Get-ChildItem|gci)\b([^|;&\n]*)", command, re.I)
        if gci and not re.search(r"-Recurse\b", gci.group(1), re.I):
            args = gci.group(1).strip()
            path = "."
            m_path = re.search(r"(?:-Path|-LiteralPath)\s+(?:\"([^\"]+)\"|'([^']+)'|(\S+))", args, re.I)
            if m_path:
                path = next(g for g in m_path.groups() if g)
            else:
                for tok in re.findall(r"\"[^\"]+\"|'[^']+'|\S+", args):
                    if not tok.startswith("-"):
                        path = tok.strip("\"'")
                        break
            files_flag = " --files" if re.search(r"-File\b", args, re.I) else ""
            return f"{FK} size find --paths {path} --max-depth 1{files_flag}"
    return None


def route(command, cwd="", shell=""):
    """-> None (allowed) or {"route", "use", "example"} for the first route the command matches. A heredoc's body is
    data written to a file or a program, not a command (2026-10-18: appending the rule that NAMES these commands to
    GEMINI.md was refused), so it is not judged - except Python code the shell would mangle (an unquoted delimiter and
    a backslash the shell rewrites). `cwd`: the folder the command runs in (the hook call's cwd), for the git-push row.
    `shell`: the hook's tool name ("powershell": ls is Get-ChildItem)."""
    m = CODE_HEREDOC.search(command or "")
    if m and not m.group(3) and SHELL_ESCAPE.search(m.group(5)) and not OVERRIDE.search(command or ""):
        return {"route": "code-with-backslashes-in-a-heredoc",
                "use": "a quoted delimiter (<<'EOF': the body reaches Python byte for byte), or the Write tool for "
                       "the script, then run the file",
                "example": "python - <<'EOF'"}
    cmd = HEREDOC.sub("<<heredoc", command or "")
    lt = local_tests_refusal(cmd)                    # before the override: a note opens it only if no runner runs
    if lt:
        return lt
    if OVERRIDE.search(cmd):
        return None
    if GO_BUILD_CMD.search(_as_run(cmd)):             # before the heavy row: guarding a hand build does not make it one
        return GO_BUILD
    if readonly_clean(cmd, cwd):                      # F3.3: nothing else in the line, so no other row applies
        return None
    for name, pat, use, example in ROUTES:
        hit = _hit(name, pat, cmd) or (name == "recursive-file-search" and shell.lower() == "powershell"
                                       and _hit(name, PS_LS, cmd))
        if hit and name in SWEEP_ROWS and not any(_sweeps(st, cwd) for _, _, st in _statements(cmd)):
            continue                                  # item 2: a search inside a project folder is allowed
        if hit and not (name == "sleep-to-wait" and _sampling(cmd)):
            return {"route": name, "use": use, "example": example}
    from ..method import releasedoor
    return (heavy_refusal(cmd, cwd) or wait_refusal(cmd, cwd)
            or push_refusal(cmd, cwd) or search_route(cmd, cwd)
            or releasedoor.refusal_for_command(cmd, cwd)
            or loops_or_model(cmd))


# -- P18 stage 3b (2026-11-03): the two refusals the capture counted most (166 + 130 of 956) have one mechanical,
#    meaning-preserving correction, so the hook applies it (permissionDecision allow + updatedInput.command) and the
#    agent loses no turn. Every other rule keeps refusing with its learned correction. The HARD LINE rules (push,
#    delete, publish) are never rewritten.
GUARD_PREFIX = FK + " guard -- "
#: an expansion the shell would do in an unquoted heredoc body (a bare $name, ${...}, $(...) or a backtick)
_EXPANDS = re.compile(r"(?<!\\)(\$[\w{(]|`)")


#: a statement that opens a compound command: its body is not a statement of its own, so nothing is prefixed
_COMPOUND = re.compile(r"^(?:[({!]|(?:if|then|else|elif|do|while|until|for|case|function|select|time|exec|xargs)\b)")


def _split_top(command):
    """-> [(statement, the separator after it)] split at ; && || | newline and a lone & outside quotes, or None when
    a quote is not closed or a line ends in a backslash (the split would then be a guess). Any other backslash
    outside quotes escapes the one character after it, as the shell does, so a Windows path stays one word."""
    out, cur, q, i, n = [], [], "", 0, len(command)
    while i < n:
        c = command[i]
        if q:
            cur.append(c)
            if c == "\\" and q == '"' and i + 1 < n:
                cur.append(command[i + 1])
                i += 1
            elif c == q:
                q = ""
        elif c in "\"'":
            q = c
            cur.append(c)
        elif c == "\\":
            if command[i + 1:i + 2] in ("", "\n"):
                return None
            cur.append(command[i:i + 2])
            i += 2
            continue
        elif command.startswith(("&&", "||"), i):
            out.append(("".join(cur), command[i:i + 2]))
            cur, i = [], i + 2
            continue
        elif c in ";|\n" or (c == "&" and command[i - 1:i] != ">" and command[i + 1:i + 2] != ">"):
            out.append(("".join(cur), c))
            cur = []
        else:
            cur.append(c)
        i += 1
    if q:
        return None
    out.append(("".join(cur), ""))
    return out


#: the place of a here-document taken out of a line while the line is split
HELD = re.compile("\x00(\\d+)\x00")


def _bodies_out(command):
    """-> (the command with each quoted here-document, from its `<<` to its last line, held out, the held texts)."""
    held = []
    if "\x00" in command:
        return command, held
    return QUOTED_DOC.sub(lambda m: held.append(m.group(0)) or f"\x00{len(held) - 1}\x00", command), held


def _not_plain(body, prev, sep):
    """True for a statement that nothing may be put in front of: after a pipe, in the background, a part of an if/for/
    subshell, or with VAR=value before it."""
    return bool(prev == "|" or sep == "&" or _COMPOUND.match(body) or re.match(r"\S*=", body.split(None, 1)[0]))


def guard_rewrite(command, cwd=""):
    """-> `command` with `fieldkit guard --` in front of each heavy statement, or None when it cannot be done safely.
    Only on Windows heavy work. Each heavy statement must be a plain one: no VAR=value prefix, not inside an if/for/
    subshell, not after a pipe, not in the background, not itself fed by a here-document. The guard runs the statement
    and returns its exit code, so `git add -A && git commit -m x && git log -1` keeps its meaning (relapse audit
    2026-12-21: 25 refusals of chains like that in one week, each a lost turn)."""
    if not command or OVERRIDE.search(command) or heavy_refusal(command, cwd) is not HEAVY_GUARD:
        return None
    command, bodies = _bodies_out(command)
    parts = _split_top(command) if "<<" not in command else None
    if parts is None:
        return None
    out, where, changed, prev = [], cwd or os.getcwd(), False, ""
    for text, sep in parts:
        body = text.strip()
        cd = re.fullmatch(r"(?:cd|pushd)\s+(\"[^\"\n]*\"|'[^'\n]*'|\S+)", body)
        if cd:
            where = os.path.join(where, os.path.expanduser(_unquote(cd.group(1))))
        elif body and heavy_refusal(body, where) is HEAVY_GUARD:
            if _not_plain(body, prev, sep) or HELD.search(body):
                return None
            text = text[:len(text) - len(text.lstrip())] + GUARD_PREFIX + text.lstrip()
            changed = True
        out.append(text + sep)
        prev = sep
    return HELD.sub(lambda m: bodies[int(m.group(1))], "".join(out)) if changed else None


def heredoc_rewrite(command):
    """-> `command` with the delimiter of every python heredoc whose body the shell would mangle quoted (<<'EOF': the
    body then reaches Python byte for byte, what the author typed), or None when nothing needs it or the body also
    uses a shell expansion (then the author's intent is unknown and the refusal stands)."""
    out, pos, changed = command or "", 0, False
    for _ in range(8):
        m = CODE_HEREDOC.search(out, pos)
        if not m:
            break
        pos = m.end()
        if m.group(3) or not SHELL_ESCAPE.search(m.group(5)):
            continue
        if _EXPANDS.search(m.group(5)):
            return None
        head = re.sub(r"(<<-?\s*)(\w+)", r"\1'\2'", out[m.start():m.end()], count=1)
        out, pos, changed = out[:m.start()] + head + out[m.end():], pos + 2, True
    return out if changed and not OVERRIDE.search(out) else None


# -- 2026-12-22: `python -m fieldkit` runs the code of the folder it stands in. Waits typed in a work folder, or in
#    the working folder while it was behind, ran code from 15:03 all day: a repair merged at 17:10 (one check per job)
#    was not in it, and those waits started duplicate reviewer and repair sessions on the costly model. A wait runs in
#    the tree that follows every merge. `python -P` is no answer: it takes the copy in site-packages.
WAIT = re.compile(_AT + _PY + r"fieldkit\s+(?:ship\s+ci-wait|task\s+watch)\b", re.I | re.M)
#: the one statement of a wait as it was typed: the refusal gives it back with its own numbers, not with "PR"
_PY_FK = re.compile(_PY + r"fieldkit\s[^;&|<>()\n]*", re.I)
OLD_FOLDER_WAIT = {"route": "wait-in-an-older-folder",
                   "use": "run the wait in the Fieldkit tree that follows every merge: `python -m fieldkit` takes the "
                          "code of the folder it stands in, and an older folder lacks merged repairs",
                   "example": '(cd "FIELDKIT-INSTALLED" && python -m fieldkit ship ci-wait PR --merge)'}


def updated_tree(environ=None):
    """-> the Fieldkit tree that follows every merge (FIELDKIT_INSTALLED_DIR, else the Fieldkit-installed tree), with
    forward slashes; None when there is none (one plain copy: nothing to say)."""
    env = os.environ if environ is None else environ
    try:
        from ..core import installed
        named = env.get("FIELDKIT_INSTALLED_DIR")
        tree = named if named and os.path.isdir(named) else installed._sibling_installed(env)
    except Exception:  # noqa: BLE001 - no tree to name: nothing to say
        return None
    return str(tree).replace("\\", "/") if tree else None


def _older_folder(where, tree):
    """True when `python -m fieldkit` typed in `where` runs a copy of the code that is not `tree`."""
    try:
        return (bool(tree) and os.path.isfile(os.path.join(where, "fieldkit", "__main__.py"))
                and not os.path.samefile(where, tree))
    except OSError:
        return False


def _sent_there(before, tree):
    """True when the text before a wait ends in `(cd TREE &&`: the corrected form, already in the updated tree."""
    return bool(re.search(r"\(\s*cd\s+[\"']?" + re.escape(tree) + r"[\"']?\s*&{0,2}\s*$", before))


def wait_refusal(command, cwd="", tree=None):
    """-> OLD_FOLDER_WAIT (with the line to copy) when a wait is typed where older code would run it; else None."""
    if not WAIT.search(command or ""):                # every other call: one regex, no import, no file read
        return None
    tree = updated_tree() if tree is None else tree
    if not tree:
        return None
    for m in WAIT.finditer(command):
        if _older_folder(_folder(command, m.start(), cwd), tree) and not _sent_there(command[:m.start()], tree):
            typed = _PY_FK.search(command, m.start())[0].strip()
            return dict(OLD_FOLDER_WAIT, example=f'(cd "{tree}" && {typed})')
    return None


def wait_rewrite(command, cwd="", tree=None):
    """-> `command` with each wait typed in an older folder run inside `(cd TREE && ...)`, so the rest of the line keeps
    its folder; None when it cannot be done safely (the same plain-statement rules as guard_rewrite)."""
    tree = updated_tree() if tree is None else tree
    if not command or not tree or '"' in tree or OVERRIDE.search(command) or "<<" in command:
        return None
    parts = _split_top(command)
    if parts is None:
        return None
    out, where, changed, prev, last = [], cwd or os.getcwd(), False, "", ""
    for text, sep in parts:
        body = text.strip()
        cd = re.fullmatch(r"(?:cd|pushd)\s+(\"[^\"\n]*\"|'[^'\n]*'|\S+)", body)
        if cd:
            where = os.path.join(where, os.path.expanduser(_unquote(cd.group(1))))
        elif body and WAIT.match(body) and _older_folder(where, tree) and not (prev == "&&" and _sent_there(last, tree)):
            if _not_plain(body, prev, sep):
                return None
            lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
            text = f'{lead}(cd "{tree}" && {body}){tail}'
            changed = True
        out.append(text + sep)
        prev, last = sep, body
    return "".join(out) if changed else None


# -- 2026-12-24 (G17.23): 48 of 156 refused calls in one night were `sleep 60; cat .../tasks/ID.output`: a job looks at its
#    own background command. The line under the output says when the command ended, so the pause becomes a wait for it.
PAUSE = re.compile(r"\s*(?:sleep|Start-Sleep(?:\s+-s(?:econds)?)?)\s+(\d+)s?\s*", re.I)
TASK_OUTPUT = re.compile(r"[^\s\"'|;&<>()$`]*[\\/]tasks[\\/]\w+\.output\b")


#: a loop that does nothing but look at a file and sleep; a look that could run a program is not matched
_LOOK = r"""(?:!\s*)?(?:\[|test\s|grep\s)(?:"[^"`\n]*"|'[^'\n]*'|[^;&|"'`(\n])*"""
WAIT_LOOP = re.compile(r"(?:(?:until|while)\s+" + _LOOK + r";\s*do|for\s+\w+\s+in\s[^;\n]*;\s*do\s+" + _LOOK +
                       r"&&\s*break\s*;)\s*sleep\s+\d+s?\s*;\s*done(?=\s*(?:[;\n]|$))")
LOOP_WAIT_S = 540                              # the shell tool itself gives a command at most 600 seconds


def _wait_for(tree, path, seconds):
    """-> the line that waits for the end of the background command whose output is `path`, at most `seconds`."""
    path = path.replace("\\", "/")
    return f'(cd "{tree}" && {FK} wait --until-file "{path}" --matches "^\\[(exited|killed)" --timeout {seconds})'


def loop_rewrite(command):
    """-> `command` with its one sleeping loop on a background command's output turned into the wait for that command's
    end (2026-12-24: 7 of the 14 waits still refused in a day), or None."""
    tree, loops_ = updated_tree(), list(WAIT_LOOP.finditer(command))
    seen = TASK_OUTPUT.search(command)
    if not tree or not seen or len(loops_) != 1 or "<<" in command:
        return None
    loop, path = loops_[0], seen.group(0)
    name = re.match(r"\s*(\w+)=[\"']?" + re.escape(path) + r"[\"']?\s*;", command)
    if path not in loop.group(0) and not (name and re.search(r"\$\{?" + name.group(1) + r"\b", loop.group(0))):
        return None
    return command[:loop.start()] + _wait_for(tree, path, LOOP_WAIT_S) + command[loop.end():]


def sleep_rewrite(command):
    return loop_rewrite(command) or pause_rewrite(command)


def _one_pause(parts):
    """-> the place of the one plain pause in a line of plain statements that starts with it, else None."""
    first = next((i for i, (text, _sep) in enumerate(parts) if text.strip()), 0)
    plain = not any(_COMPOUND.match(text.strip()) for text, _sep in parts)
    pauses = sum(bool(PAUSE.fullmatch(text)) for text, _sep in parts)
    return first if plain and pauses == 1 and PAUSE.fullmatch(parts[first][0]) and parts[first][1] in (";", "&&", "\n") else None


def pause_rewrite(command):
    """-> `command` with the pause at its start corrected: before a look at a background command's output it becomes a
    wait for the end of that command, no longer than the pause; before anything else it is left out, so the look
    happens now (2026-12-24: 33 of 343 refused calls in a day were `sleep 60; git log -1`). None for any other line."""
    tree, parts = updated_tree(), _split_top(command)
    i = _one_pause(parts) if parts and "<<" not in command else None
    if i is None:
        return None
    rest = "".join(text + sep for text, sep in parts[i + 1:])
    seen = TASK_OUTPUT.search(rest)
    if not seen:
        return rest.strip() or None
    if not tree:
        return None
    parts[i] = (_wait_for(tree, seen.group(0), max(6, int(PAUSE.fullmatch(parts[i][0]).group(1)))), ";")
    return "".join(text + sep for text, sep in parts)


# -- 2026-12-24 (owner: "whenever you want to run a local model, use the presets that gives us the best speed"): a trial
#    ran on a plain `lms load` while the measured presets for the same model lay ready.
MODEL_LOAD = re.compile(_AT + r"[\"']?lms(?:\.exe)?[\"']?\s+load\b([^;&|\n]*)", re.I | re.M)
PLAIN_LOAD = {"route": "local-model-without-its-preset",
              "use": "load the model with our fastest measured preset (fieldkit models preset list shows them all); "
                     "a plain load runs on settings nobody measured",
              "example": FK + " models preset load KEY"}


def loops_or_model(command):
    """The last two rows: a loop that starts a program per file, a model loaded without its preset."""
    from . import loops
    return loops.refusal(command) or model_refusal(command)


def _preset_model(rest):
    """-> the model a `lms load ...` names, when a measured preset for it is shipped; an estimate loads nothing."""
    words = [w.strip("\"'") for w in rest.split()]
    if "--estimate-only" in words:
        return None
    from ..lifecycle import lmbench
    return next((w for w in words if not w.startswith("-") and lmbench.fastest_for(w)), None)


def model_refusal(command):
    """-> PLAIN_LOAD with the line to copy when a model with a measured preset is loaded without it; else None."""
    for m in MODEL_LOAD.finditer(command or ""):
        key = _preset_model(m.group(1))
        if key:
            return dict(PLAIN_LOAD, example=f"{FK} models preset load {key}")
    return None


def model_rewrite(command):
    """-> `command` when it is one plain load (nothing asked but the model), with the preset instead; else None."""
    m = MODEL_LOAD.fullmatch((command or "").strip())
    key = _preset_model(m.group(1)) if m else None
    if not key or [w for w in m.group(1).split() if w.strip("\"'") not in (key, "-y", "--yes")]:
        return None
    return f"{FK} models preset load {key}"


def rewrite(command, cwd=""):
    """-> (new command, the rule it corrected) or None."""
    r = route(command, cwd)
    if not r:
        return None
    new = (heredoc_rewrite(command) if r["route"] == "code-with-backslashes-in-a-heredoc"
           else guard_rewrite(command, cwd) if r["route"] == HEAVY_GUARD["route"]
           else wait_rewrite(command, cwd) if r["route"] == OLD_FOLDER_WAIT["route"]
           else model_rewrite(command) if r["route"] == PLAIN_LOAD["route"]
           else sleep_rewrite(command) if r["route"] == "sleep-to-wait" else None)
    if not new or new == command or route(new, cwd):
        return None                                   # the fix must leave nothing else refused
    return new, r["route"]


TABLE = "capture/refusal_table.yaml"          # measured by `fieldkit capture distill refusals`; data, never a rule source


def measured_correction(route_name, path=None):
    """-> the step that most often followed this refusal to success, with its count, or ''. A line scan of the table
    (no YAML parse: the hook decides in under 100 ms). Never raises: no table, no row, no measured step -> ''."""
    try:
        from pathlib import Path
        text = Path(path or Path(__file__).resolve().parent.parent / TABLE).read_text(encoding="utf-8")
        total, cmd, inside = 0, None, False
        for line in text.splitlines():
            m = re.match(r"- rule: (\S+)\s*$", line)
            if m:
                if inside:
                    break
                inside = m.group(1) in (route_name, "router:" + route_name)
            elif inside:
                if (t := re.match(r"  count: (\d+)\s*$", line)):
                    total = int(t.group(1))
                elif (c := re.match(r"  - command: (.+?)\s*$", line)):
                    cmd = c.group(1).strip("'\"")
                elif cmd and (n := re.match(r"    count: (\d+)\s*$", line)):
                    if not cmd.startswith("(no success"):     # rows are sorted by count; this is the best real step
                        return (f"Measured: after this refusal the step that most often worked was "
                                f"{cmd.replace('the family ', '')} ({n.group(1)} of {total} times).")
                    cmd = None
    except Exception:
        pass
    return ""


def message(r, command=""):
    """One line on what happened and the one command to copy (say.py, I-41)."""
    from . import say                                # only on a refusal or a read: the allowed call stays fast
    return say.line(r, command)


def _claims(call):
    """The agent net's ground claims ride on this hook (2026-10-26, fieldkit/zero/claims.py): a write on ground
    another station holds, or outside the station's ordered area, is refused. -> the deny JSON or None; never raises."""
    try:
        from ..zero import claims
        return claims.pretool(call)
    except Exception:  # noqa: BLE001 - fail open
        return None


def _checkout(call):
    """One writer per primary checkout (fieldkit/zero/checkout_guard.py): only Zero changes the main checkout. Fails open."""
    try:
        from ..zero import checkout_guard
        return checkout_guard.pretool(call)
    except Exception:  # noqa: BLE001
        return None


def _joblease(call):
    """One writer per worktree (fieldkit/lifecycle/joblease.py, I-59): a write in a worktree a live job holds, by a
    session that is not that job's worker, is refused. Fails open."""
    try:
        from ..lifecycle import joblease
        return joblease.pretool(call)
    except Exception:  # noqa: BLE001
        return None

def _rotate_stop(call):
    """Past the ROTATE line a session may only hand over (fieldkit/tokens/rotate_stop.py). Fails open."""
    try:
        from ..tokens import rotate_stop
        return rotate_stop.stop_refusal(call)
    except Exception:  # noqa: BLE001
        return None


def _breaker(call):
    """Circuit breakers (fieldkit/autopilot/breaker.py): the same call LIMIT times in a row is refused. Fails open."""
    try:
        from . import breaker
        return breaker.repeat_refusal(call)
    except Exception:  # noqa: BLE001
        return None


def _answer_first(call):
    """G19.485: a person's question that arrived mid-work gets its words before a second tool call (answerfirst.py)."""
    try:
        loaded = sys.modules.get("fieldkit.autopilot.hardlines")      # already loaded: its STATE (a test may set it)
        state = loaded.STATE if loaded else os.environ.get("FIELDKIT_AUTOPILOT_STATE") or os.path.join(os.path.expanduser("~"), ".fieldkit", "autopilot")
        if not os.path.isdir(os.path.join(state, "answerfirst")) or not os.listdir(os.path.join(state, "answerfirst")):
            return None                                  # no question is open: an allowed call imports nothing (hook.an-allowed-call-loads-no-module-it-does-not-need)
        from . import answerfirst
        return answerfirst.refusal(call) or None
    except Exception:  # noqa: BLE001 - fails open
        return None


def _retire(call):
    """Zero retires only into a new Zero (fieldkit/zero/retire.py): archive_session on Zero's session is refused until
    the seat was handed over to an UP station and HANDOFF.md was written. Fails open."""
    try:
        from ..zero import retire
        return retire.pretool(call)
    except Exception:  # noqa: BLE001
        return None


def _nested(call):
    """archive_session on this session is refused while a side session it started is still nested under it (the app
    archives those with it: Zero 16 archived Zero 17 that way, 2026-10-31). Fails open. Only archive_session loads it:
    the lifecycle package costs ~22 ms per tool call (hook speed bar, tests/test_zero_command.py)."""
    if not str(call.get("tool_name") or "").endswith("archive_session"):
        return None
    try:
        from ..lifecycle import nested
        return nested.pretool(call)
    except Exception:  # noqa: BLE001
        return None


def _permanence(call):
    """archive_session is refused while the session's work is uncommitted or unpushed (fieldkit/lifecycle/permanence.py).
    Only archive_session loads it (hook speed). Fails open."""
    if not str(call.get("tool_name") or "").endswith("archive_session"):
        return None
    try:
        from ..lifecycle import permanence
        return permanence.archive_refusal(call)
    except Exception:  # noqa: BLE001
        return None


def _fanout(call):
    """send_message to a sixth different session in 15 minutes is refused: read them with `fieldkit roundup` instead
    (fieldkit/lifecycle/roundup.py, I-51). Only send_message loads it (hook speed). Fails open."""
    name = str(call.get("tool_name") or "")
    if not (name.endswith("send_message") or name == "SendMessage"):    # both send tools count (2026-12-10)
        return None
    try:
        from ..lifecycle import roundup
        return roundup.fanout_refusal(call)
    except Exception:  # noqa: BLE001
        return None


def _unread(call):
    """archive_session / stop_session are refused while the session has notes nobody acked or answered
    (fieldkit/peers/unread_ledger.py, owner order 2026-12-10). Only those two tools load it (hook speed). Fails CLOSED."""
    if not str(call.get("tool_name") or "").endswith(("archive_session", "stop_session")):
        return None
    try:
        from ..peers import unread_ledger
        return unread_ledger.archive_refusal(call)
    except Exception as e:  # noqa: BLE001
        return f"REFUSED (UNREAD): the unread-note gate is broken ({type(e).__name__}); `fieldkit peers unread check`."


def _coldwake(call):
    """A message that would wake a cold or retired session is refused and goes to a fresh small job
    (fieldkit/lifecycle/costguard.py, owner 2026-12-11). Only the send tools load it (hook speed)."""
    name = str(call.get("tool_name") or "")
    if not (name == "SendMessage" or name.endswith("send_message")):
        return None
    try:
        from ..lifecycle import costguard
        return costguard.send_refusal(call)
    except Exception:  # noqa: BLE001
        return None


def _sitrep(call):
    """archive_session is refused until the session showed a checked sitrep (fieldkit/lifecycle/sitrepgate.py, owner
    2026-11-25). Only archive_session loads it (hook speed). Fails CLOSED."""
    if not str(call.get("tool_name") or "").endswith("archive_session"):
        return None
    try:
        from ..lifecycle import sitrepgate
        return sitrepgate.archive_refusal(call)
    except Exception as e:  # noqa: BLE001
        from ..lifecycle.archive_override import tail
        return tail(f"ARCHIVE REFUSED (SITREP): the sitrep gate is broken ({type(e).__name__}); "
                    "show the report, then the owner archives.")


def _jobstate_stop(call):
    """stop_session is refused while a job folder bound to the session has a stale state file (fieldkit/reports/
    jobstate.py, owner 2026-12-10). Only stop_session loads it (hook speed). Fails CLOSED."""
    if not str(call.get("tool_name") or "").endswith("stop_session"):
        return None
    try:
        from ..lifecycle import sitrepgate
        return sitrepgate.stop_refusal(call)
    except Exception as e:  # noqa: BLE001
        return f"STOP REFUSED (JOB STATE): the gate is broken ({type(e).__name__}); the owner stops it."


def _hold(call):
    """HOLD (fk hold, lifecycle/brevity.py): push, merge and CI re-run are refused while the flag is set. The flag
    file is looked for first, so an ordinary call imports nothing (hook speed). Fails open without a flag."""
    tool = str(call.get("tool_name") or "")
    if tool.lower() not in ("bash", "powershell", "run_shell_command", "exec_command", "run_command") and             not tool.endswith(("merge_pull_request", "set_auto_merge")):
        return None
    try:
        from ..lifecycle import brevity
        return brevity.hold_refusal(call)
    except Exception:  # noqa: BLE001
        return None


#: the archive gate's evidence and the HOLD flag are written by their commands only
PROOF_FILES = re.compile(r"lifecycle/+endex|coordination/+HOLD\.json", re.I)


def _proof_tamper(call):
    """A hand-written ENDEX record would be a forged proof, a deleted HOLD file a silent resume: a model's write or
    shell command naming either is refused."""
    tool = str(call.get("tool_name") or "").lower()
    ti = call.get("tool_input") or {}
    if tool in ("write", "edit", "multiedit", "notebookedit", "write_file", "replace", "edit_file"):
        target = str(ti.get("file_path") or ti.get("path") or ti.get("notebook_path") or "")
    elif tool in ("bash", "powershell", "run_shell_command"):
        target = str(ti.get("command") or "")
    else:
        return None
    if PROOF_FILES.search(target.replace("\\", "/")):
        return ("The ENDEX records and the HOLD flag are written only by their commands: fk endex SESSION, fk hold, "
                "fk resume.")
    return None


#: G14.62 (job W3, 2026-12-11): a hand-typed `git worktree remove --force` destroys a dirty or unpushed worktree, and
#: hardlines DELETE did not match it. `fieldkit size recycle` (fk rm) checks the worktree is safe on GitHub first.
WORKTREE_FORCE = re.compile(r"\bgit\b[^\n;&|]*\bworktree\s+remove\b[^\n;&|]*\s(--force\b|-f+\b)", re.I)


def _worktree_force(call):
    """A shell command that force-removes a git worktree is refused; the safe path is named."""
    tool = str(call.get("tool_name") or "").lower()
    if tool not in ("bash", "powershell", "run_shell_command"):
        return None
    if WORKTREE_FORCE.search(str((call.get("tool_input") or {}).get("command") or "")):
        return ("LOCAL DELETES (rules/CORE.md HARD LINES): git worktree remove --force can destroy uncommitted or "
                "unpushed work. Use fieldkit size recycle PATH (fk rm): it removes a worktree only when it is safe "
                "on GitHub.")
    return None


#: rules/CORE.md SIDE JOBS: "no own_initiative card". A card waits for the owner's click; on an event turn the app
#: refuses start_session and a model fell back to a card, so the job sat idle until the owner found it (2026-11-15:
#: an Opencode successor; owner: "If I was not here to press, what would have happened? MAKE SURE THIS NEVER HAPPENS
#: AGAIN"). The refusal names the no-click route.
NO_CARD = ("NO SESSION CARD (rules/CORE.md SIDE JOBS): an own_initiative card waits for the owner's click, so the job "
           "never starts unattended. Start it VISIBLE yourself: start_session initiation \"user_asked\", context "
           "\"fresh\". Visible, not headless: headless sessions ran uncontrolled, did not finish, filled their context "
           "and passed the job on (fieldkit/tokens/budget.py WHY_VISIBLE). If the app refuses user_asked (an event or "
           "session-message turn), reuse the rotated session: it stops its background tasks and runs clear_session "
           "\"self\", then send it the brief (budget.py WHY_VISIBLE); a card is never the answer.")


def _worker_ask(call):
    """A worker session never asks the owner (plan G11.18, fieldkit/lifecycle/workers.py). Fails open."""
    try:
        from ..mandate.quiet import _asks
        if not _asks(call.get("tool_name"), call.get("tool_input") or {}):
            return None
        from ..lifecycle import workers
        boss = workers.coordinator(call.get("session_id"))
        if boss is None:
            return None
        workers.log_defect(call.get("session_id"), call.get("tool_name"),
                           cause="a worker session called a question tool instead of its coordinator")
        return workers.reason(boss)
    except Exception:  # noqa: BLE001 - a broken check never blocks work
        return None


def _screen(call):
    """P106: computer-use is refused unless the owner-away flag is set (lifecycle/screenguard.py). Other tools never
    import it. Fails open for a broken import: only a computer-use call is ever at stake."""
    if not str(call.get("tool_name") or "").lower().startswith("mcp__computer"):
        return None
    try:
        from ..lifecycle import screenguard
        return screenguard.refusal(call)
    except Exception:  # noqa: BLE001
        return None

def _no_card(call):
    """start_session with initiation own_initiative is refused: a card is a stop the owner must click."""
    if not str(call.get("tool_name") or "").endswith("start_session"):
        return None
    ti = call.get("tool_input") or {}
    if str(ti.get("initiation") or "").strip().lower() == "own_initiative":
        return NO_CARD
    return None


def _mode_default(call, err):
    """G19.258: the mode could not be read: judge the call by the default mode (Economy: read/search helpers only) and say
    the fault once per kind in the roadblock log. Never a refusal of every worker."""
    try:
        from ..lifecycle import sessionmode
        sid = sessionmode.session_id(call)
        note = _path_once(type(err).__name__)
        sessionmode._path = sessionmode._path  # the default record is what current() answers for an unreadable file
        rec = sessionmode.default_record()
        if str((call.get("tool_input") or {}).get("subagent_type") or "").lower() == "explore":
            return None
        return (f"SESSION MODE {rec['mode']} (default, the mode file could not be read: {type(err).__name__}{note}): "
                "only read/search sub-agents. Ask for a pass: `fieldkit override mode-spawn --why WORDS --uses N`.")
    except Exception:  # noqa: BLE001
        return None


def _path_once(kind):
    return ""


def _mode_spawn(call):
    """An Agent/Task spawn is checked against the session's mode (fieldkit/lifecycle/sessionmode.py): Economy cheap searches only, Time-
    Sensitive 6, Fast 1000; an Explore search runs on Haiku only. Fails CLOSED to Economy when the mode cannot be read:
    an unreadable state must not open the gate (owner O4, 2026-11-22)."""
    try:
        from ..lifecycle import sessionmode
        why = sessionmode.spawn_refusal(call)
    except Exception as e:  # noqa: BLE001 - G19.258: an unreadable mode is the default mode, said once, never a stop
        why = _mode_default(call, e)
    return _deny(why) if why else None


MODEL_OK = re.compile(
    r"sonnet|haiku|gemini-3\.8-flash|gemini-4-(?:hydrogen|neon)|gpt-5\.(?:4-mini|6-luna)|gpt-oss",
    re.I,
)
MODEL_WHY = ("Workers run on Sonnet (CLAUDE.md MODELS). Pass model=claude-sonnet-5-5. Opus 5.5 or Fable only by the "
             "owner's signed policy ladder (fieldkit models policy show) or the owner's exception at a real terminal "
             "(fieldkit models allow opus-5-5 --why TEXT).")
_PARKED = re.compile(r"\bparked\b", re.I)
_REPAIR = re.compile(r"\brepair", re.I)
_REVIEW = re.compile(r"\breview", re.I)


EFFORT_OK = ("low", "medium")
EFFORT_WHY = ("A coder session starts at low effort (docs/MODEL-EFFORT-STRATEGY.md G3). Pass effort=low "
              "(medium at most); higher effort only through fieldkit escalate.")


def _effort_gap(tool, ti):
    """P49 G3: a start_session worker carries an effort, low or medium; high/xhigh/max or none is refused."""
    if not tool.endswith("start_session"):
        return None
    return None if str(ti.get("effort") or "").lower() in EFFORT_OK else EFFORT_WHY


def _standing_choice(ti, helper=False):
    """G14.77 / G19.258: True when the model asked for is the owner's standing worker choice (models allow, or the active
    profile). A Sonnet/Haiku choice never equals a premium name: names are compared (YAML read) only for a premium choice."""
    try:
        from ..lifecycle import modelpolicy
        wc = modelpolicy.worker_choice()
        w = wc["model"]
        if helper and str(wc.get("source") or "").startswith("models allow"):
            return False          # the owner's one-day exception names worker sessions: helpers (Agent/Task) never get it
        return (not MODEL_OK.search(str(w))) and modelpolicy.canonical(w) == modelpolicy.canonical(ti.get("model"))
    except Exception:  # noqa: BLE001 - unreadable: the refusal stands
        return False


def _model_guard(call):
    """start_session and Agent/Task need an explicit Sonnet or Haiku model: an omitted model inherits the parent's, so an
    Opus chief started Opus workers (hog-churn, 2026-11-22). Parked repairs and reviews may run stronger."""
    tool = str(call.get("tool_name") or "").lower()
    if not (tool.endswith("start_session") or tool in ("agent", "task")):
        return None
    ti = call.get("tool_input") or {}
    if ti.get("proposal_id") and not ti.get("prompt"):      # starting a stored proposal: its model was checked when it was made
        return None
    if MODEL_OK.search(str(ti.get("model") or "")):
        return _effort_gap(tool, ti)
    # 2026-12-10, owner: a worker SESSION may start on Opus 5.5 or Fable for a serious case, only while the owner's
    # exception from a real terminal is live (`fieldkit models allow`). Sub-agents (Agent/Task) never: helpers stay Haiku.
    if tool.endswith("start_session") and ti.get("model"):
        from ..lifecycle import modelexception
        if modelexception.active(ti.get("model")):
            return None
        # I-56 (owner, 2026-12-10): the owner's signed standing policy lets ONE job climb (2 red CI rounds, or a
        # security / release-critical brief), inside its budget; every climb is logged (fieldkit/lifecycle/modelpolicy.py).
        from ..lifecycle import modelpolicy
        if modelpolicy.decide(ti)["grant"]:
            return None
    if ti.get("model") and _standing_choice(ti, helper=not tool.endswith("start_session")):      # G19.258: a sub-agent too (the owner's `models allow` names workers)
        return None
    text = " ".join(str(ti.get(k) or "") for k in ("prompt", "title", "description", "brief"))
    if _REVIEW.search(text) or (_REPAIR.search(text) and _PARKED.search(text)):
        return None
    return MODEL_WHY


def _model_degrade(call):
    """I-56 point 3: a refused model start degrades, never halts. The refusal names the exact Sonnet (worker) or Haiku
    (helper) call to make now, and a worker's premium wish is queued for the owner's morning review."""
    why = _model_guard(call)
    if not why:
        return None
    try:
        from ..lifecycle import modelpolicy
        ti = call.get("tool_input") or {}
        tool = str(call.get("tool_name") or "")
        modelpolicy.queue_wish(tool, ti, why)
        return modelpolicy.degrade_text(tool, ti, why)
    except Exception:  # noqa: BLE001 - the plain refusal still names Sonnet
        return why


#: the owner's files a model never writes: the one-day exceptions and the signed standing policy (I-56)
OWNER_MODEL_FILES = re.compile(r"model-exceptions|model-policy", re.I)


def _exception_tamper(call):
    """The owner's model exceptions are written only by `fieldkit models allow` at a real terminal, the standing policy
    only by `fieldkit models policy sign` with the owner's passphrase: a model's write, edit or shell command that
    names either folder is refused (2026-12-10, I-56)."""
    tool = str(call.get("tool_name") or "").lower()
    ti = call.get("tool_input") or {}
    if tool in ("write", "edit", "multiedit", "notebookedit", "write_file", "replace", "edit_file"):
        target = str(ti.get("file_path") or ti.get("path") or ti.get("notebook_path") or "")
    elif tool in ("bash", "powershell", "run_shell_command"):
        target = str(ti.get("command") or "")
    else:
        return None
    if OWNER_MODEL_FILES.search(target.replace("\\", "/")):
        return ("The model exceptions and the model policy are the owner's: only `fieldkit models allow` at a real "
                "terminal and `fieldkit models policy sign` (the owner's passphrase) write them "
                "(`fieldkit models allowed` and `fieldkit models policy show` read them).")
    return None


# -- G1.4 (plan 1.6, X1): the model can never kill its own host. A name kill is refused above (kill-by-name); this
#    catches a kill by PID when that PID is a running agent host (gorilla-opencode, opencode, claude, gemini, codex,
#    agy). By image, not by parent chain: the verdict must be the same from the resident server (hookd, whose parents
#    are not the agent's) as from the direct hook, which the Rust parity proof checks.
HOST_IMAGES = {"gorilla-opencode", "opencode", "claude", "gemini", "codex", "agy", "antigravity"}
KILL_PIDS = re.compile(r"\bStop-Process\b(?:\s+-Id)?((?:[\s,]+\d+)+)|\btaskkill(?:\.exe)?\b[^|;\n]*?((?:\s/PID\s+\d+)+)|"
                       r"(?:^|[;&|]\s*)kill(?:\s+-(?:\d+|[A-Z]+|s\s+\w+))*((?:\s+\d+)+)", re.I | re.M)


def _image(pid):
    try:
        import psutil
        return os.path.splitext(psutil.Process(pid).name())[0].lower()
    except Exception:  # noqa: BLE001 - gone or unreadable: not a host we can prove
        return ""


def host_kill_refusal(command, image=_image):
    """-> the reason when a kill names the PID of a running agent host, else None."""
    pids = {int(n) for m in KILL_PIDS.finditer(command or "") for g in m.groups() if g
            for n in re.findall(r"\d+", g)}
    if not pids:
        return None
    for pid in sorted(pids):
        name = image(pid)
        if name in HOST_IMAGES:
            return (f"TOOL ROUTER: PID {pid} ({name}) is the program running the model; killing it "
                    "ends the session and loses its work (plan G1.4). Stop only the processes you started, by their PID.")
    return None


def _deny(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def _allow(command, rule, tool_input):
    """The corrected call: allow, with the rewritten command (the other tool_input fields stay) and the rule it fixed."""
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": f"TOOL ROUTER fixed {rule} for you: the command now runs as shown",
        "updatedInput": dict(tool_input, command=command)}}


AUDIT_TOOLS = {"mcp__fieldkit__clean_slate_audit", "mcp_fieldkit_clean_slate_audit", "fieldkit_clean_slate_audit"}


def explore_on_haiku(call):
    """G3.5 (P53, roadmap 3.2): -> the Agent/Task call with an Explore sub-agent moved to Haiku at low effort, or None
    when nothing has to change. The session mode, its count and its money limit are still judged on the result."""
    if str(call.get("tool_name") or "").lower() not in ("agent", "task"):
        return None
    ti = call.get("tool_input") or {}
    if str(ti.get("subagent_type") or "").strip().lower() != "explore" or "haiku" in str(ti.get("model") or "").lower():
        return None
    return dict(call, tool_input=dict(ti, model="haiku", effort="low"))


def verdict(call, spawn_rewrite=True):
    """-> the answer for a tool call: _judge's, and for a rewritten Explore spawn that passes, allow with the new input.
    spawn_rewrite=False for an agent that cannot take new input for a spawn: it gets the refusal instead."""
    fixed = explore_on_haiku(call) if spawn_rewrite else None
    if not fixed:
        return _judge(call) or _order_warn(call) or _chain(call)
    return _judge(fixed) or {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": "TOOL ROUTER put this Explore search on Haiku, low effort (rules: SUB-AGENTS)",
        "updatedInput": fixed["tool_input"]}}


def _order_warn(call):
    """G17.31: a Write or Edit that leaves an owner order with no plan row id in state/briefs/ is allowed with a warning."""
    ti = call.get("tool_input") or {}
    path = str(ti.get("file_path") or "").replace("\\", "/")
    if "state/briefs/" not in path or not str(call.get("tool_name") or "").endswith(("Write", "Edit")):
        return None
    try:
        from ..method import orderrows
        heads = orderrows.unrowed(ti.get("content") or ti.get("new_string") or "")
    except Exception:  # noqa: BLE001
        return None
    return heads and {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": "TOOL ROUTER WARNING (G17.31): " + orderrows.refusal(heads)}}


def _chain(call):
    """An allowed start_session gets its coordinator and Zero appended to the brief (plan G11.18)."""
    if not str(call.get("tool_name") or "").endswith("start_session"):
        return None
    try:
        from ..lifecycle import workers
        new = workers.with_chain(call)
    except Exception:  # noqa: BLE001 - the start goes ahead as written
        return None
    return new and {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow",
        "permissionDecisionReason": "TOOL ROUTER added the coordinator and Zero to the brief (plan G11.18)",
        "updatedInput": new}}


#: the gates in the order they are asked; each id is its row in fieldkit/autopilot/gates.yaml (workflow or hardline)
GATES = (("worker-ask", _worker_ask), ("screen-guard", _screen), ("no-card", _no_card), ("model-guard", _model_degrade), ("owner-files", _exception_tamper),
         ("proof-tamper", _proof_tamper), ("worktree-force", _worktree_force), ("hold", _hold), ("archive-nested", _nested),
         ("archive-permanence", _permanence), ("zero-retire", _retire), ("fanout", _fanout),
         ("cold-wake", _coldwake), ("archive-sitrep", _sitrep), ("stop-jobstate", _jobstate_stop), ("archive-unread", _unread),
         ("rotate-stop", _rotate_stop), ("breaker", _breaker), ("answer-first", _answer_first))
#: teaching refusals: overridable, but the refusal does not advertise the override (a route is almost always right)
QUIET_GATES = {"tool-router", "search-route", "missing-path"}
HINT = "\nIf this gate is wrong here "          # hook() keeps this line when say.guard_line rewords the refusal


class _Spent(dict):
    """The pass this call already used at an earlier gate of its group (override.allows `used`)."""


def _passed(gate, why, call, spent):
    """-> True when a workflow-gate pass lets this refused call through (fieldkit/autopilot/override.py: logged, one
    repair per gate). Only on the refusal path, so an allowed call imports nothing. Never raises."""
    try:
        from . import override
        p = override.allows(gate, why, call, used=spent.get("pass"))
    except Exception:  # noqa: BLE001 - the refusal stands
        return False
    if p:
        spent["pass"] = p
    return bool(p)


def _hint(gate, why):
    """A workflow refusal names its way out; a hard line never does."""
    if gate in QUIET_GATES:
        return why
    try:
        from . import override
        if override.gate_class(gate) == "hardline":
            return why
    except Exception:  # noqa: BLE001
        return why
    return (f"{why}{HINT}(a bug, or the owner approved it): fieldkit override {gate} --why "
            f"\"one sentence\", then retry. The pass is logged and opens a repair of the gate.")


def _judge(call):
    """-> the deny JSON for a tool call, or None: ground claims, the primary checkout, the gates (GATES), then (Bash and
    PowerShell) the route table. A workflow gate's refusal is let through once by a pass (fieldkit override GATE)."""
    spent = _Spent()
    for gate, fn in (("claims", _claims), ("primary-checkout", _checkout), ("job-lease", _joblease)):
        deny = fn(call)
        if deny:
            why = (deny.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")
            if not _passed(gate, why, call, spent):
                return _deny(_hint(gate, why))
    for gate, fn in GATES:
        stop = fn(call)
        if stop and not _passed(gate, stop, call, spent):
            return _deny(_hint(gate, stop))
    return _rest(call, spent)


def _gate_deny(gate, why, call, spent):
    """-> the deny JSON, or None when a pass lets it through."""
    if _passed(gate, why, call, spent):
        return None
    return _deny(_hint(gate, why))


def _rest(call, spent):
    tool = (call.get("tool_name") or "").lower()
    if os.getenv("FIELDKIT_AUDIT_ONLY") == "1" and tool not in AUDIT_TOOLS:
        return _deny("Audit mode permits only the fixed clean_slate_audit tool.")
    texts = {"grep", "search_file_content", "grep_search", "git_grep"}
    if tool in texts | {"glob", "find_by_name", "list_directory", "list_dir"}:
        ti = call.get("tool_input") or {}
        asked = next((str(ti[k]) for k in ("path", "Path", "dir_path", "DirectoryPath", "SearchDirectory", "SearchPath")
                      if ti.get(k)), "")
        cwd = call.get("cwd") or ""
        # a relative folder with no cwd is unknown: refused (fail closed), as before item 2
        where = asked if os.path.isabs(asked) or re.match(r"[A-Za-z]:|~|\$", asked) else (
            os.path.join(cwd, asked) if cwd and asked else cwd)
        if where and not broad(where):            # item 2: a search in a project folder is the answer itself
            return None
        from . import say
        route_ = PFIND_ROUTE if tool in texts else SIZE_FIND_ROUTE
        built = say.tool_search(tool, ti)                              # F3: its own pattern and folder
        return _gate_deny("search-route", message(dict(route_, command=built) if built else route_), call, spent)
    if tool in {"read", "read_file", "view_file"}:
        from . import say
        ti = call.get("tool_input") or {}
        asked = str(ti.get("file_path") or ti.get("path") or "")
        if why := say.missing(asked, call.get("cwd") or ""):          # F6: the wrong path is the problem, say so
            return _gate_deny("missing-path", why, call, spent)
        if not (say._secret(asked) or (asked and say._secret(os.path.realpath(asked)))):
            return None                           # item 2: any read but a credential file (the Read tool pages itself)
        return _deny("TOOL ROUTER: a credential file is never opened (hard line: secrets). Ask Zero for what you need.")
    if tool in ("agent", "task", "invoke_subagent", "run_workflow", "swarm"):
        deny = _mode_spawn(call)
        if deny:
            return _gate_deny("mode-spawn", deny["hookSpecificOutput"]["permissionDecisionReason"], call, spent)
        return None
    if tool not in ("bash", "powershell", "exec_command", "run_shell_command", "run_command"):
        return None
    ti = call.get("tool_input") or {}
    try:
        from ..lifecycle import session_choice
        sc_why = session_choice.call_refusal(call)
    except Exception:  # noqa: BLE001
        sc_why = None
    if sc_why and (deny := _gate_deny("session-choice", sc_why, call, spent)):
        return deny
    command = ti.get("command", "")
    if why := host_kill_refusal(command):
        return _deny(why)
    from . import say
    if why := say.missing_read(command, call.get("cwd") or ""):      # F6: a read of a missing file gets close paths
        if deny := _gate_deny("missing-path", why, call, spent):
            return deny
        return None
    r = route(command, call.get("cwd") or "", tool)
    if not r:
        return None
    if fixed := search_rewrite(command, r):
        return _allow(fixed, r["route"], ti)
    fix = rewrite(command, call.get("cwd") or "") if tool == "bash" else None
    if fix:
        return _allow(fix[0], fix[1], ti)
    return _gate_deny("tool-router", message(r, command), call, spent)


def route_passed(command, text, session=None):
    """For the other agents' shell doors (shell_hook, Antigravity guard): -> True when a pass lets a route refusal
    through. Never raises."""
    try:
        from . import override
        return bool(override.allows("tool-router", text, {"tool_name": "shell", "tool_input": {"command": command}},
                                    session=session))
    except Exception:  # noqa: BLE001
        return False


CABLE_SSH = re.compile(r"(?:^|[;&|]\s*)(?:ssh|scp)(?:\.exe)?\s[^;&|\n]*\b10\.77\.0\.\d{1,3}\b", re.I | re.M)


def cable_ssh_warning(call, link_up=None):
    """A hand-run ssh/scp to a cable peer (10.77.0.x) while the cable link answers: a warning, never a deny (owner
    2026-11-23: the cable first, ssh only when the cable hello fails). Fails open (no warning) when the link is unreadable."""
    ti = call.get("tool_input") or {}
    if (call.get("tool_name") or "").lower() not in ("bash", "powershell") or not CABLE_SSH.search(ti.get("command", "")):
        return ""
    try:
        if link_up is None:
            from ..peers import link
            link_up = lambda: bool(link.call({"verb": "hello"}, timeout=4).get("ok"))  # noqa: E731
        up = link_up()
    except Exception:  # noqa: BLE001
        return ""
    return ("TOOL ROUTER WARNING: you are running ssh to the cable peer while the cable link answers. Use the cable "
            "first: fieldkit peers link ask|put|run (ssh only when `fieldkit peers link hello` fails).") if up else ""


#: a hand-made READ of GitHub state (W3, owner 2026-12-12). Reading crosses no boundary, so this is a hint, never a deny
#: (unhobbling item 2): the model is told once per call that one cached command answers it for every session.
GH_READ = re.compile(r"(?:^|[;&|(`\s]|\$\()gh(?:\.exe)?\s+(?:api\b(?![^;&|\n]*-X\s*(?:POST|PUT|PATCH|DELETE))|"
                     r"run\s+(?:view|list)\b|pr\s+(?:view|list|checks|status)\b)", re.I | re.M)


def hint_once(call, key, text, now=time.time, seen_dir=None, again=6 * 3600):
    """-> `text` the first time this session sees `key`, again only after `again` seconds (a compacted session forgot);
    "" in between. G18.92: the same hint on every call was 456 repeats of one line in one day's record. Never raises."""
    if not text or not call.get("session_id"):          # no session to remember: show it
        return text
    try:
        d = Path(seen_dir or (Path(os.environ.get("FIELDKIT_AUTOPILOT_STATE") or (Path.home() / ".fieldkit" / "autopilot"))
                              / "hint-seen"))
        f = d / (re.sub(r"[^\w.-]", "_", str(call.get("session_id") or "no-session"))[:80] + ".json")
        try:
            seen = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            seen = {}
        t = now()
        if key in seen and t - float(seen[key]) <= again:
            return ""
        seen[key] = t
        d.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(seen), encoding="utf-8")
    except Exception:  # noqa: BLE001 - a hint never stops a command
        pass
    return text


def gh_state_hint(call):
    """-> one plain line pointing at `fk gh` when a shell command reads GitHub state by hand; "" otherwise."""
    ti = call.get("tool_input") or {}
    if (call.get("tool_name") or "").lower() not in ("bash", "powershell") or not GH_READ.search(ti.get("command", "")):
        return ""
    return hint_once(call, "gh", "TOOL ROUTER HINT: GitHub state: fk gh (never a hand-made script). One cached read answers "
                     f"every session: {FK} gh (sitrep, every repo), gh pr [N], gh runs, gh log N --repo O/N, gh branches, gh --since 48h.")


#: a scripted file write that changes line endings on Windows (memory windows-file-writes-keep-line-endings): hint only
EOL_WRITE = re.compile(r"\.write_text\(|Set-Content\b|Out-File\b|\bsed\s+-i\b", re.I)
#: a command that takes the real keyboard or foreground window (memory announce-before-keyboard-driving-tests)
KEYBOARD = re.compile(r"SendKeys|SetForegroundWindow|verify_address_bar|keybd_event|pyautogui|xdotool\s+(?:key|type)"
                      r"|osascript[^\n]*keystroke", re.I)


def _shell_command(call):
    ti = call.get("tool_input") or {}
    ok = (call.get("tool_name") or "").lower() in ("bash", "powershell")
    return ti.get("command", "") if ok else ""


def eol_hint(call):
    """-> one plain line when a shell command rewrites files by script (line endings may flip on Windows); else ""."""
    if not EOL_WRITE.search(_shell_command(call)):
        return ""
    return hint_once(call, "eol", "TOOL ROUTER HINT: a scripted file write can flip LF to CRLF on Windows (a two-line edit became "
                     "a whole-file rewrite). Prefer the Edit/Write tools, or read_bytes/write_bytes; then check `git diff --stat` is small.")


def keyboard_hint(call):
    """-> one plain line when a command drives the real keyboard or window: tell the owner first, with a countdown."""
    if not KEYBOARD.search(_shell_command(call)):
        return ""
    return ("TOOL ROUTER HINT: this command takes the keyboard or foreground window. Warn the owner in chat first (what it "
            "does, how long, a countdown) so they can save work and stop typing; then run it, no yes needed. "
            "Or run it in a hidden session (`fieldkit guard --`).")


def dont_hint(call):
    """-> the DON'T / DO rules of the area a model is about to change (a hook, loop, guard, CI step, rules file, port):
    put in its context before the edit, once per session and area (owner 2026-12-22; fieldkit/method/dont.yaml)."""
    if (call.get("tool_name") or "").lower() not in ("edit", "write", "multiedit", "notebookedit"):
        return ""
    ti = call.get("tool_input") or {}
    try:
        from ..method import mistakes
        return mistakes.dont_hint(ti.get("file_path") or ti.get("path") or ti.get("notebook_path"),
                                  call.get("session_id") or "")
    except Exception:  # noqa: BLE001 - a hint never stops an edit
        return ""


def _rule_line(call):
    """G19.562: a refusal names the don't rule that fits the command or file at hand (id and its do line)."""
    from ..method.mistakes import rule_at
    ti = call.get("tool_input") or {}
    r = rule_at(_shell_command(call) or ti.get("file_path") or ti.get("path") or "")
    return "\n" + r if r else ""


def _with_rule(reason, call):
    return reason + _rule_line(call)


def _room(call):
    """The shared room, the hog's registry, the net lease and the rotation line, for an allowed call, in this process
    (C6, 2026-10-28: they were a second Python start per tool call, PostToolUse). Fails open."""
    try:
        from . import room
        return room.pretool(call)
    except Exception:  # noqa: BLE001
        return ""


def hook(stdin=None):
    """Claude Code PreToolUse, the one hook process per tool call: Bash and PowerShell commands, and (ground claims
    only) Edit / Write / MultiEdit / NotebookEdit; an allowed call then gets the room's part (room.pretool) as added
    context. Fails open on a malformed call (the hard lines are the safety layer; this one teaches)."""
    try:
        call = json.loads((stdin or sys.stdin).read() or "{}")
    except ValueError:
        return 0
    deny = verdict(call)
    try:
        from . import repeatrefused                  # G17.25: says that the same call was refused a moment ago
        if deny:                                     # only a call the gate refuses NOW: an old answer never stops one
            out, again = deny.get("hookSpecificOutput") or {}, repeatrefused.repeat_reason(call)
            repeatrefused.remember(call, out.get("permissionDecisionReason"))
            out["permissionDecisionReason"] = (again or "") + (out.get("permissionDecisionReason") or "")
    except Exception:  # noqa: BLE001 - fails open
        pass
    if deny:
        from . import say                           # wording only (P18): the decision is already made
        out = deny.get("hookSpecificOutput") or {}
        if out.get("permissionDecisionReason"):
            head, sep, tail = out["permissionDecisionReason"].partition(HINT)    # the way out survives the rewording
            out["permissionDecisionReason"] = say.guard_line(head, call) + sep + tail
            out["permissionDecisionReason"] = _with_rule(out["permissionDecisionReason"], call)
        print(json.dumps(deny))
        return 0
    ctx = "\n".join(x for x in (cable_ssh_warning(call), gh_state_hint(call), eol_hint(call), keyboard_hint(call),
                          dont_hint(call), _room(call)) if x)
    if ctx:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": ctx}}))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--hook"]:
        from ..core import nowindow
        nowindow.prepare()                 # pythonw: a real stdout for the deny, no console for the children
        return hook()
    command = " ".join(argv)
    r = route(command)
    print(message(r, command) if r else "allowed")
    return 2 if r else 0


if __name__ == "__main__":
    sys.exit(main())
