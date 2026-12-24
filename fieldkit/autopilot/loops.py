"""A shell loop that starts a program per file, typed by hand, and the `fieldkit many` line that does the same.

2026-12-07: one process per file, started in a loop, became about 410 terminal windows. The tool router refuses such a
loop and prints the line to copy. A loop over a few named things (at most FEW), or one that only uses the shell's own
words and the small file tools, passes.
"""
import re

FK = "python -m fieldkit"
FEW = 20                                           # one after the other, as many as fit on a screen (8 until 2026-12-24)
HEAD = re.compile(r"\|\s*head\s+(?:-n\s*)?-?(\d+)\s*\)$")
#: words of the shells, and small tools that end at once: no loop over them is refused
CHEAP = set("""echo printf test [ [[ cd pushd popd read export local declare set unset shift true false : break continue
    return exit eval source . wait if then else elif fi do done case esac while until for in foreach time basename dirname
    realpath readlink mkdir touch cp mv ln chmod cat head tail wc cut tr sed awk grep sort uniq tee date sleep seq stat
    type write-host""".split())
_Q = r"\"[^\"\n]*\"|'[^'\n]*'"
_FOR = re.compile(r"\bfor\s+(?P<var>\w+)\s+in\s+(?P<src>(?:\$\([^()]*\)|`[^`]*`|" + _Q + r"|[^;\n])+?)\s*[;\n]\s*do\s+"
                  r"(?P<body>.*?)[\s;]+done\b", re.S)
_WHILE = re.compile(r"(?P<src>[^;&\n]*?)\|\s*while\s+(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(?P<var>\w+)\s*[;\n]\s*do\s+"
                    r"(?P<body>.*?)[\s;]+done\b", re.S)
_WHILE_FROM = re.compile(r"\bwhile\s+(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(?P<var>\w+)\s*[;\n]\s*do\s+(?P<body>.*?)[\s;]+done"
                         r"\s*<\s*(?P<src>" + _Q + r"|[^\s;&|<>()]+)", re.S)
_XARGS = re.compile(r"(?P<src>[^;&\n]*?)\|\s*xargs(?P<opt>(?:\s+(?:-[nPLI]\s*(?:\d+|\{\}|%)|-[0r]+))*)\s+"
                    r"(?P<body>[^-\s][^;|\n]*)")
_PS_FOR = re.compile(r"\bforeach\s*\(\s*\$\w+\s+in\s+(?P<src>[^{}]*)\)\s*\{(?P<body>[^{}]*)\}", re.I)
_PS_EACH = re.compile(r"\|\s*(?:ForEach-Object|%)\s+(?:-\w+\s+(?:\d+\s+)?)*\{(?P<body>[^{}]*)\}", re.I)
_WRAPPED = re.compile(r"\b(?:(?:ba|z|da)?sh|pwsh|powershell)(?:\.exe)?\s+(?:-\w+\s+)*?-(?:l?c|Command)\s+([\"'])(.*?)\1", re.S | re.I)

ROUTE = {"route": "process-per-file-loop",
         "use": "write one command per line in a file and run it with fieldkit many FILE, or give the file names with "
                "fieldkit many --files LIST -- PROGRAM {}: one console, as many at once as the computer can carry",
         "example": FK + " many LIST.txt"}


def _programs(body, powershell=False):
    """The programs a loop body starts, without the shell's own words and the small tools."""
    out = []
    for st in re.split(r"&&|\|\||[;|\n]|(?<![>&\d])&(?=\s*(?:$|;))", re.sub(_Q, "Q", body)):
        words = [w for w in st.split() if w not in ("!", "then", "do", "else", "&", "(", "{")]
        while words and re.match(r"\w+\+?=", words[0]):
            words.pop(0)
        if not words:
            continue
        name = re.sub(r"\.exe$", "", re.split(r"[\\/]", words[0])[-1].lower())
        if name in CHEAP or name.startswith(("$", "#", ")", "}")):
            continue
        if powershell and (name.startswith(("[", "(", "@")) or (re.fullmatch(r"[a-z]+-[a-z]+", name)
                                                              and name not in ("start-process", "start-job"))):
            continue
        out.append(name)
    return out


def _many(src):
    """True when the loop may run over more than FEW things. One `$(... | head -N)` gives at most N."""
    top = HEAD.search(src.strip()) if src.strip().startswith("$(") and src.count("$(") == 1 else None
    if top:
        return int(top[1]) > FEW
    if re.search(r"[*?`]|\$\(|\$\{?\w|\{\d+\.\.\d+\}", re.sub(r"'[^'\n]*'", "Q", src)):
        return True
    return len(re.findall(_Q + r"|\S+", src)) > FEW


def _each(command):
    """(match, kind) for every loop outside quoted text."""
    dead = [m.span() for m in re.finditer(_Q, command)]
    for kind, pat in (("for", _FOR), ("while", _WHILE), ("from", _WHILE_FROM), ("xargs", _XARGS), ("ps", _PS_FOR),
                      ("ps", _PS_EACH)):
        for m in pat.finditer(command):
            at = m.start("body")
            if not any(a < at < b for a, b in dead):
                yield m, kind


def _found(m, kind):
    if kind == "for" and not _many(m["src"]):
        return False
    if kind == "xargs" and not re.search(r"-(?:[PI]|[nL]\s*1\b)", m["opt"]):
        return False                                             # plain xargs puts many files in one call already
    if kind == "ps" and "src" in m.groupdict() and not re.search(r"[$(*]", m["src"]) and m["src"].count(",") < FEW:
        return False
    return bool(_programs(m["body"], kind == "ps"))


def refusal(command):
    """-> ROUTE when the command loops over many things and starts a program for each; else None."""
    if not re.search(r"\bdone\b|\bxargs\b|\bforeach|\|\s*%", command or "", re.I):
        return None                                              # nearly every command ends here
    if any(_found(m, kind) for m, kind in _each(command)):
        return ROUTE
    return ROUTE if any(refusal(m[2]) for m in _WRAPPED.finditer(command)) else None


def exact(command):
    """-> the `fieldkit many` line for a loop with one plain command in it, or None when the loop does more than that."""
    command = re.sub(r"\s*(?:;\s*wait)?\s*(?:2>&1)?\s*$", "", command.strip())
    cd = re.match(r"(?:cd\s+(?:" + _Q + r"|[^\s;&|]+)\s*(?:&&|;)\s*)?", command)[0]
    rest = command[len(cd):]
    hit = next(((m, k) for m, k in _each(rest) if k != "ps" and m.span() == (0, len(rest))), None)
    if not hit:
        return None
    m, kind = hit
    src, body = m["src"].strip(), re.sub(r"\s*&\s*$", "", m["body"].strip())
    if kind == "xargs":
        body = body.replace("%", "{}") if re.search(r"-I\s*%", m["opt"]) else body
    else:
        body = re.sub(r"\"\$\{?" + m["var"] + r"\}?\"|\$\{" + m["var"] + r"\}|\$" + m["var"] + r"\b", "{}", body)
    if re.search(r"[;|<>`$\n]|&", body) or (kind != "xargs" and "{}" not in body):
        return None
    tail = f"--one -- {body}"
    if kind == "from" or (c := re.fullmatch(r"cat\s+(" + _Q + r"|[^\s;&|<>*?]+)", src)):
        return f"{cd}{FK} many --files {src if kind == 'from' else c[1]} {tail}"
    if kind == "for":
        inner = re.fullmatch(r"\$\(([^()]*)\)|`([^`]*)`", src)
        src = (inner[1] or inner[2]).strip() if inner else f"printf '%s\\n' {src}"
    return f"{cd}{src} | {FK} many --files - {tail}"
