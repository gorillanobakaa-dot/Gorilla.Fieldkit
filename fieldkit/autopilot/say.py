"""What a tool-router refusal says: one line on what happened, then the ONE exact command to copy (I-41, plan items
P18 and P44, owner 2026-12-01). The same text for a person and for a small local model: no choices, no paragraphs.
A command is printed only when it is built from the refused command (or tool input), or is complete with no
invented argument. Otherwise the refusal says in words what to do: an example is never printed as a command (F1).
Also the safe reads the router runs itself instead of refusing. Nothing here decides what is refused.
"""
import difflib
import os
import re
from pathlib import Path

FK = "python -m fieldkit"

#: route -> what happened. DATA: change the words here, not the code.
WHAT = {
    "recursive-file-search": "hand-made file search refused",
    "folder-size": "hand-made size count refused",
    "text-search-in-tree": "hand-made text search refused",
    "static-file-read": "raw file read refused",
    "permanent-delete": "permanent delete refused, this recycles instead",
    "ci-wait-by-hand": "hand-made CI wait refused",
    "sleep-to-wait": "sleeping to wait refused",
    "git-push-by-hand": "hand-typed git push refused",
    "gh-pr-merge-by-hand": "hand-typed merge refused",
    "ship-push-wrong-checkout": "push from another checkout refused",
    "heavy-work-outside-the-guard": "heavy command outside the guard refused",
    "kill-by-name": "stopping processes by name refused",
    "download-by-hand": "hand-made download refused",
    "registry-edit-by-hand": "hand-made registry edit refused",
    "unknown-fieldkit-command": "no such fieldkit command",
    "tests-run-in-github-ci": "tests run in GitHub CI, not here",
    "go-build-by-hand": "hand-run go build refused, builds go through fieldkit emerge",
    "process-per-file-loop": "a program per file in a loop refused",
    "code-with-backslashes-in-a-heredoc": "the shell would mangle this heredoc",
}

#: the largest file the Read tool may open directly, and the most a rewritten `cat` shows
READ_LIMIT = 256 * 1024
CAT_BYTES = 64 * 1024

#: route examples that are whole commands with nothing invented in them: safe to print for any call of the route
COMPLETE = {FK + tail for tail in (" ship push --auto", " tidy prove", " icons cache", " agent describe nettriage",
                                    " emerge list")}

#: route -> what to do when no faithful command can be built. A route not listed says its own `use`.
DO = {
    "recursive-file-search": "use fieldkit size find, giving the folder you meant after --paths and the file name "
                             "pattern after --name",
    "text-search-in-tree": "use pfind --content, giving your search text and then the folder",
    "static-file-read": "use fieldkit size find with --head, --tail or --lines and the one file you meant",
    "heavy-work-outside-the-guard": "run the heavy program on its own, from its project folder, with fieldkit guard -- "
                                    "in front of it",
}

_WORD = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|<>]+")


def _bare(word):
    return word[1:-1] if len(word) > 1 and word[0] in "\"'" and word[-1] == word[0] else word


def quote(text):
    """A word for Bash and PowerShell alike; None when it cannot be quoted safely for both."""
    if re.search(r"[\"`$\n]", text):
        return None
    return f'"{text}"' if re.search(r"[\s'&|;<>()*?{}\[\]#,]", text) else text


def _last_path(command):
    """The last argument of the first statement when it reads as a path, else None."""
    first = re.split(r"\s*(?:;|&&|\|\||\||\n|\d?>)\s*", command.strip())[0]
    words = _WORD.findall(first)
    if len(words) < 2 or words[-1].startswith("-"):
        return None
    return quote(_bare(words[-1]))


# -- F3 (2026-12-03): the replacement for a search or a listing keeps its pattern, folder, depth and type. Anything it
#    cannot carry over gives no command at all (the refusal then says what to do in words).
_TOKEN = re.compile(r"""(?P<noise>2>&1|2>[ \t]*(?:/dev/null|\$null))|(?P<gap>[ \t\r]+)|(?P<op>&&|\|\||[;|&\n<>])|"""
                    r"""(?P<word>(?:"[^"\n]*"|'[^'\n]*'|[^\s;&|<>"'])+)""")
_WRAP = re.compile(r"\s*(?:bash|sh|powershell|pwsh)(?:\.exe)?(?:\s+-NoProfile)?\s+(?:-c|-lc|-Command)\s+([\"'])(.*)\1\s*",
                   re.S | re.I)
_EXT = re.compile(r"(?:\*\*/)?\*\.(\w+)")


def _pipeline(command):
    """-> (the folder the leading `cd`s lead to, [words of each piped part]) of the one non-cd statement, or None."""
    statements, pos = [[[]]], 0
    while pos < len(command):
        m = _TOKEN.match(command, pos)
        if not m:
            return None
        pos = m.end()
        if m["word"]:
            statements[-1][-1].append(re.sub(r"\"([^\"]*)\"|'([^']*)'", lambda q: q[1] if q[1] is not None else q[2],
                                             m["word"]))
        elif m["op"] == "|":
            statements[-1].append([])
        elif m["op"] in ("<", ">", "&", "||"):
            return None
        elif m["op"]:
            statements.append([[]])
    folder, rest = "", []
    for st in (s for s in statements if s != [[]]):
        if not rest and len(st) == 1 and st[0][0].lower() in ("cd", "pushd", "set-location") and len(st[0]) == 2:
            folder = _join(folder, st[0][1])
        else:
            rest.append(st)
    return (folder, rest[0]) if len(rest) == 1 and all(rest[0]) else None


def _join(folder, path):
    path = path.replace("\\", "/")
    if not folder or re.match(r"/|~|\$|[A-Za-z]:", path):
        return path
    return folder if path in (".", "./") else f"{folder.rstrip('/')}/{path}"


def _word(text):
    return f'"{text}"' if "\\" in text and quote(text) == text else quote(text)


def _find_command(paths, name=None, kind=None, depth=None, ext=None):
    parts = ["fieldkit size find"]
    for flag, value in (("--name", name), ("--type", kind), ("--ext", ext),
                        ("--exclude", None if depth is None else "/".join("*" * (depth + 1)))):
        if value is not None:
            parts += [flag, _word(value)]
    parts += ["--paths"] + [_word(p) for p in paths or ["."]]
    return None if None in parts else " ".join(parts)


def _pfind_command(pattern, paths, ext=None):
    if not pattern or len(paths) > 1:
        return None
    parts = ["pfind --content"] + (["--ext", _word(ext)] if ext else [])
    parts += ["--", _word(pattern)] + [_word(p) for p in paths]
    return None if None in parts else " ".join(parts)


def _unix_find(args):
    paths, i = [], 0
    while i < len(args) and not args[i].startswith(("-", "!", "(")):
        paths.append(args[i])
        i += 1
    got = {}
    while i < len(args):
        flag = args[i]
        if flag == "-print":
            i += 1
            continue
        key = {"-name": "name", "-iname": "name", "-type": "kind", "-maxdepth": "depth"}.get(flag)
        if not key or key in got or i + 1 >= len(args):
            return None
        got[key] = args[i + 1]
        i += 2
    if got.get("kind", "f") not in ("f", "d", "l") or not got.get("depth", "1").isdigit() or got.get("depth") == "0":
        return None
    if "depth" in got:
        got["depth"] = int(got["depth"])
    return {"paths": paths, **got}


def _ps_list(args):
    got, free, recurse, i = {}, [], False, 0
    while i < len(args):
        a = args[i].lower()
        if a in ("-recurse", "-r", "-s"):
            recurse = True
        elif a in ("-file", "-directory"):
            got["kind"] = "f" if a == "-file" else "d"
        elif a in ("-force", "-name"):
            pass
        elif a in ("-path", "-literalpath", "-filter", "-include", "-depth", "-erroraction", "-ea") and i + 1 < len(args):
            value, i = args[i + 1], i + 1
            if a in ("-path", "-literalpath"):
                free.insert(0, value)
            elif a in ("-filter", "-include"):
                if "name" in got or "," in value:
                    return None
                got["name"] = value
            elif a == "-depth":
                if not value.isdigit():
                    return None
                got["depth"], recurse = int(value) + 1, True
        elif a.startswith("-"):
            return None
        else:
            free.append(args[i])
        i += 1
    if len(free) > 1 and "name" not in got:
        got["name"] = free.pop(1)
    if len(free) > 1 or any("," in p for p in free):
        return None
    if not recurse:
        got["depth"] = 1
    return {"paths": free, **got}


def _listing(words):
    """-> the filters of one find / ls / Get-ChildItem / rg --files part, or None."""
    verb, args = re.sub(r"\.exe$", "", words[0].lower()), words[1:]
    if verb == "find":
        return _unix_find(args)
    if verb == "ls" and all(re.fullmatch(r"-[alhAF1R]+|--recursive", a) for a in args if a.startswith("-")):
        flags = [a for a in args if a.startswith("-")]
        deep = any(a == "--recursive" or "R" in a for a in flags)
        return {"paths": [a for a in args if not a.startswith("-")], **({} if deep else {"depth": 1})}
    if verb in ("get-childitem", "gci", "ls", "dir"):
        return _ps_list(args)
    if verb == "rg" and "--files" in args:
        rest = [a for a in args if a != "--files"]
        return None if any(a.startswith("-") for a in rest) else {"paths": rest, "kind": "f"}
    if verb == "where" and len(args) == 3 and args[0].lower() == "/r":
        return {"paths": [args[1]], "name": args[2], "kind": "f"}
    return None


def _text_search(words):
    """-> (pattern, paths, ext) of one grep / rg / findstr / Select-String part, or None."""
    verb, args = re.sub(r"\.exe$", "", words[0].lower()), words[1:]
    pattern, free, ext, i = None, [], None, 0
    while i < len(args):
        a, low = args[i], args[i].lower()
        value = args[i + 1] if i + 1 < len(args) else None
        if verb in ("select-string", "sls"):
            if low in ("-pattern", "-path", "-literalpath") and value is not None:
                if low == "-pattern":
                    pattern = value
                else:
                    free.append(value)
                i += 1
            elif low in ("-simplematch", "-casesensitive"):
                pass
            elif a.startswith("-"):
                return None
            elif pattern is None:
                pattern = a
            else:
                free.append(a)
        elif verb == "findstr" and re.fullmatch(r"/[sinrlp]", low):
            pass
        elif a.startswith("--include=") or (a in ("-g", "--glob") and value is not None):
            glob = a.split("=", 1)[1] if "=" in a else value
            i += 0 if "=" in a else 1
            m = _EXT.fullmatch(glob)
            if not m or ext:
                return None
            ext = m[1]
        elif a == "-e" and value is not None and pattern is None:
            pattern, i = value, i + 1
        elif re.fullmatch(r"-[rRniHIEFSPslw]+|--recursive|--line-number|--ignore-case", a):
            pass
        elif a.startswith("-"):
            return None
        elif pattern is None:
            pattern = a
        else:
            free.append(a)
        i += 1
    if len(free) == 1:                                      # dir/*.py: the folder and the extension
        head, _, tail = free[0].replace("\\", "/").rpartition("/")
        if (m := _EXT.fullmatch(tail)) and not ext:
            ext, free = m[1], [head] if head else []
    return None if pattern is None or any("*" in p for p in free) else (pattern, free, ext)


def search_command(command):
    """-> the harness command doing what a refused search or listing asked, or None when it cannot be carried over."""
    if wrapped := _WRAP.fullmatch(command):
        command = wrapped[2]
    parsed = _pipeline(command)
    if not parsed:
        return None
    folder, parts = parsed
    first, tail = parts[0], parts[1:]
    text = tail.pop(0) if tail and tail[0][0].lower() in ("select-string", "sls") else None
    for extra in tail:                                      # only what shortens or tidies the output may be dropped
        if not (extra[0].lower() in ("head", "sort") or [w.lower() for w in extra] == ["select-object", "fullname"]):
            return None
    verb = re.sub(r"\.exe$", "", first[0].lower())
    if verb in ("grep", "egrep", "fgrep", "ag", "findstr", "select-string", "sls") or (verb == "rg" and "--files" not in first):
        found = None if text else _text_search(first)
        if not found:
            return None
        pattern, paths, ext = found
    else:
        listed = _listing(first)
        if listed is None:
            return None
        paths = [_join(folder, p) for p in listed.pop("paths")] or ([folder] if folder else [])
        if not text:
            return _find_command(paths, **listed)
        found = _text_search(text)
        if not found or found[1] or listed.get("depth") or listed.get("kind") == "d":
            return None
        pattern, ext = found[0], found[2]
        if "name" in listed:
            m = _EXT.fullmatch(listed["name"])
            if not m:
                return None
            ext = m[1]
        return _pfind_command(pattern, paths, ext)
    paths = [_join(folder, p) for p in paths] or ([folder] if folder else [])
    return _pfind_command(pattern, paths, ext)


def tool_search(tool, ti):
    """-> the command for a refused built-in grep / glob / list tool call, from its own inputs, or None."""
    def get(*keys):
        return next((str(ti[k]) for k in keys if ti.get(k)), "")
    pattern = get("pattern", "Pattern", "query", "Query")
    path = get("path", "Path", "dir_path", "DirectoryPath", "SearchDirectory", "SearchPath").replace("\\", "/")
    if tool in ("grep", "search_file_content", "grep_search", "git_grep"):
        glob, ext = get("glob", "include", "Includes"), get("type") or None
        if glob:
            m = _EXT.fullmatch(glob)
            if not m or ext:
                return None
            ext = m[1]
        return _pfind_command(pattern, [path] if path else [], ext)
    if tool in ("list_directory", "list_dir"):
        return _find_command([path or "."], depth=1)
    if not pattern:
        return None
    head, _, name = pattern.replace("\\", "/").rpartition("/")
    head = re.sub(r"(?:^|/)\*\*$", "", head)
    if "*" in head or "{" in pattern:
        return None
    if head:
        path = _join(path, head)
    return _find_command([path or "."], name=name)


#: a read-only output filter that may follow a guarded heavy command
_FILTER = re.compile(r"(?:head|tail)(?:\s+-(?:n\s*)?\d+)?|select-object\s+-(?:first|last)\s+\d+", re.I)


def heavy_command(command):
    """F2: a chain like `cd X; <heavy> 2>&1` -> `cd X; fieldkit guard -- <heavy>`: keep the leading `cd`s as the
    working folder, wrap only the one heavy statement, drop a trailing `2>&1`. None when the chain is not that simple."""
    command = re.sub(r"\s*2>&1\s*$", "", command.strip())
    pieces = [p for p in re.split(r"\s*(?:;|&&|\n)\s*", command) if p]
    if not pieces:
        return None
    *cds, heavy = pieces
    # F2: `<heavy> | head -20` -> the guard wraps the heavy part, the harmless filter stays outside
    heavy, bar, filt = heavy.partition("|")
    heavy = re.sub(r"\s*2>&1\s*$", "", heavy.strip())
    if bar and not _FILTER.fullmatch(filt.strip()):
        return None
    if re.search(r"[|&<>]", heavy) or any(
            not re.fullmatch(r"(?:cd|pushd|set-location)\s+\S[^|&<>]*", c, re.I) for c in cds):
        return None
    return "; ".join(cds + [f"{FK} guard -- {heavy}" + (f" | {filt.strip()}" if bar else "")])


def exact_command(route, command, example):
    """-> the one command to copy for this refusal, or None when there is no faithful one."""
    name, command = route, (command or "").strip()
    path = _last_path(command) if command else None
    if name == "static-file-read" and path:
        return f"{FK} size find --head 200 {path}"
    if name == "folder-size" and path:
        return f"{FK} size {path}"
    if name == "permanent-delete" and path and not re.search(r"[;&|\n]", command):
        return f"{FK} size recycle {path}"
    if name == "ci-wait-by-hand":
        pr = re.search(r"\b(?:checks|view|watch)\s+(\d+)\b", command)
        if pr:
            return f"{FK} ship ci-wait {pr[1]}"
    if name in ("recursive-file-search", "text-search-in-tree") and command:
        return search_command(command)
    if name == "heavy-work-outside-the-guard" and command:
        return heavy_command(command)
    if name == "process-per-file-loop" and command:
        from . import loops
        return loops.exact(command)
    if name == "git-push-by-hand":
        return f"{FK} ship push"
    if name == "unknown-fieldkit-command":
        verb = re.search(r"fieldkit\s+([\w-]+)", command)
        return f"{FK} tools find {verb[1]}" if verb else None
    return example if example in COMPLETE else None


def _w(key, default):
    """One word of a refusal in the person's language (refusal_words.yaml, G17.50); the English given where one is missing."""
    import yaml
    from ..core import uilang
    lang = uilang.pick()
    if lang == "en":
        return default
    try:
        d = yaml.safe_load((Path(__file__).with_name("refusal_words.yaml")).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return default
    return (d.get(lang) or {}).get(key) or default


def line(r, command=""):
    """-> the refusal: `TOOL ROUTER: what (route).` then the command to copy, or what to do in words
    (capture/distill.py reads the first line). r["command"]: already built from a tool's own inputs."""
    what = _w("w_" + r["route"], WHAT.get(r["route"]) or re.split(r"(?<=\w)[.:;(]\s", r["use"])[0].strip())
    exact = r.get("command") or exact_command(r["route"], command, r["example"])
    then = f"\n{r['then']}" if r.get("then") else ""
    if exact:
        return f"TOOL ROUTER: {what} ({r['route']}). {_w('copy', 'Copy this:')}\n  {exact}{then}"
    todo = " ".join(_w("d_" + r["route"], DO.get(r["route"], r["use"])).split())
    return f"TOOL ROUTER: {what} ({r['route']}). {_w('no_exact', 'No exact command for this call. Do this:')}\n  {todo}{then}"


_ACCOUNT = re.compile(r"(?i)(^|/)(\.claude(\.json|/)|\.codex/|\.gemini/|\.ssh/|\.gnupg/|\.aws/|\.config/(gh|gcloud)/)"
                      r"|(^|/)auth\.json$|\.env|id_(rsa|ed25519)|\.(pem|key|pfx|p12|kdbx)$|\.vscdb$|cookies|login data")
#: names an application's own store uses and a project uses for plain data: a browser's `Profiles/` and `User Data/`,
#: `config.json`, `state.json` (`auth.json` stays closed always). Closed, except program text and data tables that git tracks: 4 tracked tables under
#: fieldkit/bugreport/profiles/ and 20 tracked STATE.json files of docs/dual-track/ were refused as "a credential
#: file" (found 2026-12-22: audit batch B104 could not be read). What git tracks in a public repository is not a secret.
_ACCOUNT_SHAPE = re.compile(r"(?i)(^|/)(config|settings|state)\.json$|/(user data|profiles?)/")
#: a word that marks a credential store, except in program text that git tracks: fieldkit/tokens/trim.py and 61 more
#: tracked source files were refused as "a credential file" for the word alone (found 2026-12-22, no model could Read them)
_WORDS = re.compile(r"(?i)oauth|token|credential|secret")
_CODE = re.compile(r"(?i)\.(py|pyi|rs|go|c|h|cpp|js|ts)$")
_DATA = re.compile(r"(?i)\.(ya?ml|toml|json|md|txt)$")
_STORE_WORDS = re.compile(r"(?i)oauth|credential|secret")


def _tracked(path):
    """True when git tracks this file. Program text git does not know (a private get_token.py with a real key typed
    into it) stays closed; no git, no repository or a slow git reads as not tracked. Asked only for a flagged name."""
    from . import hardlines
    folder, name = os.path.split(os.path.abspath(path))
    return hardlines._git(folder, "ls-files", "--error-unmatch", "--", name) is not None


def _secret(path):
    from . import hardlines
    norm = "/" + path.replace("\\", "/")
    if hardlines.CREDENTIAL.search(norm) or _ACCOUNT.search(norm):
        return True
    from ..harvest.discover import is_secret
    name = norm.rsplit("/", 1)[-1]       # not os.path.basename: on Linux a backslash path would be one "name" holding the folder words
    if _ACCOUNT_SHAPE.search(norm) and not ((_CODE.search(norm) or _DATA.search(name)) and _tracked(path)):
        return True
    if not (_WORDS.search(norm) or is_secret(name)):
        return False
    # a data file opens only when the one flagged word is `token` in a FOLDER name (fieldkit/tokens/surfaces.yaml: three
    # tracked tables of the session-length check were still refused on 2026-12-22). A file NAMED token.json or
    # secrets.yaml stays closed, and so does any data file under a folder called secrets, credentials or oauth.
    plain = _CODE.search(norm) or (_DATA.search(name) and not _WORDS.search(name) and not is_secret(name)
                                   and not _STORE_WORDS.search(norm))
    return not (plain and _tracked(path))


def _same_project(folder, other):
    """True when `other` (a parent folder) and `folder` sit in one project: a .git is at or above `folder`."""
    cur = os.path.abspath(folder)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return True
        up = os.path.dirname(cur)
        if up == cur:
            return False
        cur = up


#: a stderr redirect that changes nothing about what is read
_ERR = r"(?:[ \t]+2>(?:&1|\$null|[ \t]*/dev/null))?"
_READ = re.compile(r"\s*(cat|head|tail|type|view|Get-Content|gc)((?:\s+-(?:n\s*)?\d+|\s+-(?:TotalCount|Tail)\s+\d+)?)"
                   r"\s+(\"[^\"\n]*\"|'[^'\n]*'|[\w./\\:~+@-]+)" + _ERR +
                   r"(?:[ \t]*\|[ \t]*head(?![\w-])((?:[ \t]+-(?:n[ \t]*)?\d+)?)" + _ERR + r")?\s*", re.I)


def read_rewrite(command):
    """-> the harness command that shows what a one-file cat / head / tail / Get-Content asked for, or None (then the
    refusal stands). A trailing `2>&1` / `2>$null`, and `| head -N` after a whole-file read, are accepted (F5). Never
    for a credential file, another pipe or redirect, a glob, a variable or more than one file."""
    m = _READ.fullmatch(command or "")
    if not m:
        return None
    verb, option, path, piped = m[1].lower(), m[2], _bare(m[3]), m[4]
    if piped is not None:
        if verb in ("head", "tail") or option:
            return None                       # two limits: no single faithful read
        verb, option = "head", piped
    if path.startswith(("-", "~", "/proc/", "/sys/", "/dev/")) or re.search(r"[*?\[\]]", path):
        return None
    if _secret(path) or not quote(path):
        return None
    count = re.search(r"\d+", option)
    if verb == "tail" or "-tail" in option.lower():
        how = f"--tail {count[0] if count else 10}"
    elif verb == "head" or count:
        how = f"--head {count[0] if count else 10}"
    else:
        how = f"--lines 1: --max-bytes {CAT_BYTES}"
    # forward slashes: Git Bash eats a bare backslash, PowerShell accepts either
    return f"{FK} size find {how} {quote(path.replace(chr(92), '/'))}"


def _local(path, cwd):
    """-> the path on this computer, or None when its meaning depends on the shell (a Git Bash /tmp on Windows)."""
    if os.name == "nt" and path.startswith("/"):
        drive = re.match(r"/([A-Za-z])/(.*)", path)
        if not drive:
            return None
        path = f"{drive[1]}:/{drive[2]}"
    return os.path.normpath(os.path.join(cwd or os.getcwd(), path))


def close_paths(full, most=3, budget=3000):
    """-> existing files whose name is close to the missing one, looked for near its nearest existing folder (bounded:
    two levels, `budget` entries, no hidden or build folders, never a credential file)."""
    base = os.path.dirname(full)
    while not os.path.isdir(base) and os.path.dirname(base) != base:
        base = os.path.dirname(base)
    wide = os.path.dirname(base) == base or os.path.normcase(base) == os.path.normcase(os.path.expanduser("~"))
    want, found, seen = os.path.basename(full).lower(), {}, 0
    queue = [(base, 0)] + ([] if wide or not _same_project(base, os.path.dirname(base)) else [(os.path.dirname(base), 1)])
    while queue and seen < budget:
        folder, depth = queue.pop(0)
        try:
            with os.scandir(folder) as entries:
                for e in sorted(entries, key=lambda e: e.name):     # disk order differs per disk; the budget cut must not
                    seen += 1
                    if seen > budget:
                        break
                    if e.is_dir(follow_symlinks=False):
                        if depth < (0 if wide else 2) and not e.name.startswith(".") and e.name not in ("node_modules", "target", "__pycache__"):
                            queue.append((e.path, depth + 1))
                        continue
                    score = difflib.SequenceMatcher(None, want, e.name.lower()).ratio()
                    if score >= 0.6 and not _secret(e.path):
                        found[e.path] = score
        except OSError:
            continue
    best = sorted(found, key=lambda p: (-found[p], len(p), p))[:most]
    return [p.replace("\\", "/") for p in best]


def missing(path, cwd=""):
    """-> the refusal for a read of a file that does not exist (F6), or None when it exists, is a credential path or
    cannot be judged here."""
    full = path and not re.search(r"[*?\n]", path) and not _secret(path) and _local(path, cwd)
    if not full or os.path.exists(full):
        return None
    near = close_paths(full)
    hint = ("Close existing paths: " + " ; ".join(near) + ". Read the one you meant." if near
            else "No file with a close name was found near it. List its folder to find the right path.")
    shown = full.replace("\\", "/")
    return (f"TOOL ROUTER: that file does not exist (static-file-read). No exact command for this call. Do this:\n"
            f"  {shown} does not exist. {hint}")


def missing_read(command, cwd=""):
    """-> missing() for a one-file read command that read_rewrite understands, else None."""
    if not read_rewrite(command):
        return None
    return missing(_bare(_READ.fullmatch(command)[3]), cwd)


def read_is_safe(tool_input):
    """True for an agent's own Read of one existing, bounded, non-credential file: it is shown, not refused."""
    path = str(tool_input.get("file_path") or tool_input.get("path") or "")
    try:
        return bool(path) and os.path.isfile(path) and os.path.getsize(path) <= READ_LIMIT and not (
            _secret(path) or _secret(os.path.realpath(path)))
    except OSError:
        return False


#: the other guards (P18): how their text starts -> (what happened, the one command). DATA. {why}: the guard's own first
#: sentence; {sid}: this session; {target}: what was refused. A guard not listed keeps its own text.
GUARDS = [
    ("GROUND CLAIM", "{why}", FK + ' zero send --to ZERO "may I write {target}?"'),
    ("CHECKOUT GUARD", "{why}", FK + ' zero send --to ZERO "I need a git change in the main checkout"'),
    ("SESSION ROTATION STOP (unknown state)", "this session's rotate mark is unreadable, only the handover runs",
     FK + " rotate check"),
    ("SESSION ROTATION STOP", "this session is too long, only the handover runs (commit, push, HANDOFF.md)",
     FK + ' rotate handover --session {sid} --title "continue" --next "read HANDOFF.md"'),
    ("CIRCUIT BREAKER", "the same call was repeated, stop and do something else",
     FK + ' rotate handover --session {sid} --title "stuck in a loop" --next "try another way"'),
    ("ARCHIVE REFUSED (SITREP)", "no checked sitrep was shown in chat, so no archive", FK + " sitrep gather --render"),
    ("HARD LINE 1", "{why}", FK + " ship push --auto"),
    ("HARD LINE 2", "{why}", FK + " size recycle {path}"),
    ("HARD LINE 3", "{why}", FK + ' inbox add "blocked by {tag}" "the owner decides this guard or mandate" --kind hardline'),
    ("HARD LINE 4", "{why}", FK + ' inbox add "blocked by {tag}" "only the owner does this step" --kind hardline'),
    ("HARD LINE 5", "{why}", FK + ' inbox add "blocked by {tag}" "a secret or credential step is the owner\'s" --kind hardline'),
    ("HARD LINE", "{why}", FK + ' inbox add "blocked by {tag}" "a model needs the owner for this"'),
]


def guard_line(why, call=None):
    """-> the same refusal as one line and one command; the block itself is untouched. Unknown text is returned as is."""
    call = call or {}
    for start, what, command in GUARDS:
        if not why.startswith(start):
            continue
        tag = re.match(r"HARD LINE \d|[A-Z][A-Z ]*[A-Z]", why)[0]
        body = re.sub(r"^[^:]*:\s*", "", why)
        first = re.split(r"(?<=[\w)])\.\s|\n", body)[0].strip().rstrip(".")
        target = re.search(r"REFUSED (.+?): ", why)
        ti = call.get("tool_input") or {}
        if tag == "HARD LINE 1":     # G15.26: a refused push says the push itself is allowed and how to write it
            from fieldkit.lifecycle import pushhint
            fix = pushhint.hint(str(ti.get("command") or ""))
            if fix:
                return f"{tag}: {fix.rsplit(':', 1)[0]}. Copy this:{chr(10)}  {pushhint.PUSH_FIX}"
        path = _last_path(str(ti.get("command") or ""))
        if "{path}" in command and not path:
            path = "PATH"
        sid = re.sub(r"[^\w-]", "", str(call.get("session_id") or "")) or "SESSION"
        command = (command.replace("{sid}", sid).replace("{tag}", tag).replace("{path}", path or "")
                   .replace("{target}", re.sub(r'["`$]', "", target[1] if target else "this file")))
        return f"{tag}: {what.replace('{why}', first)}. Copy this:{chr(10)}  {command}"
    return why
