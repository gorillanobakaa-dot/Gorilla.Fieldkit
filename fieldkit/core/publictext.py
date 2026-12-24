"""Every text a `gh` command puts on GitHub, cleaned before it leaves (owner 2026-12-24).

The push scan reads files and commits. A comment, a title, a request's text or a release page never passed it, so the
name of the owner's computer stood in 143 public comments. fieldkit.proc hands every `gh` child to `clean` first.

It cleans and never refuses: a refused comment would stop an unattended run, and the text means the same without the
private word. A home folder becomes `~`, any other finding `[private-term removed]` or its own kind.
Only the options that hold text are read; an address, a branch or a file to upload stays as it is.
"""
from __future__ import annotations

import json

from fieldkit import ghpace

TEXT = {"--body", "-b", "--title", "-t", "--notes", "-n", "--comment", "-c", "--subject"}
FILE = {"--body-file", "--notes-file"}                    # `-F` too, outside `gh api`
API_TEXT = {"-f", "-F", "--field", "--raw-field"}
API_AT = {"-F", "--field"}                               # `name=@FILE`: gh sends the text of that file
API_FILE = {"--input"}


def _deep(x, fix):
    if isinstance(x, str):
        return fix(x)
    if isinstance(x, list):
        return [_deep(i, fix) for i in x]
    if isinstance(x, dict):
        return {k: _deep(v, fix) for k, v in x.items()}
    return x


def _document(raw, fix):
    """A body for `gh api`: JSON is cleaned value by value, so a line break written as two characters hides nothing."""
    try:
        doc = json.loads(raw)
    except ValueError:
        return fix(raw)
    new = _deep(doc, fix)
    return raw if new == doc else json.dumps(new)


def _pairs(argv):
    """(index, option, value, joined) for every option of the command that has a value."""
    for i, a in enumerate(argv):
        if not a.startswith("-"):
            continue
        name, eq, value = a.partition("=")
        if eq and a.startswith("--"):
            yield i, name, value, True
        elif i + 1 < len(argv):
            yield i, a, argv[i + 1], False


def _read(path, said):
    """The text of a file option (`-` is what the caller sends in), None when there is none to read."""
    if path == "-":
        return said.decode("utf-8", "replace") if isinstance(said, bytes) else said
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None                                       # gh says so itself


def _values(argv):
    """The text and file options of a command that publishes; none for one that only reads."""
    api = argv[1:2] == ["api"]
    if not api and ghpace.kind(argv[1:]) != "write":
        return []
    texts, files = (API_TEXT, API_FILE) if api else (TEXT, FILE | {"-F"})
    return [(*p, p[1] in files) for p in _pairs(argv) if p[1] in texts or p[1] in files]


def _field(value, fix):
    """`name=text` of `gh api`: the name stays."""
    key, eq, rest = value.partition("=")
    return key + eq + fix(rest)


def _from_file(path, said, fix):
    """-> (path, said): the same, or `-` with the cleaned text to send in. The file itself is never changed."""
    old = _read(path, said)
    new = old if old is None else fix(old)
    if new == old:
        return path, said
    return "-", new.encode("utf-8") if isinstance(said, bytes) else new


def _worded(name, value, said, fix, text):
    """-> (value, said) of an option that holds words, or `name=@FILE`: gh reads that file, so its text is cleaned and
    its path stays."""
    key, _, path = value.partition("=")
    if name in API_AT and path.startswith("@"):
        path, said = _from_file(path[1:], said, fix)
        return f"{key}=@{path}", said
    return text(value, fix), said


def clean(argv, said=None, terms=None):
    """-> (argv, said) for a `gh` command, where `said` is its standard input. Unchanged unless something was found."""
    argv = [str(a) for a in argv]
    here = _values(argv)
    if not here:                                          # most calls: nothing is loaded for them
        return argv, said
    from fieldkit.core import privacy
    terms = privacy.private_terms() if terms is None else terms
    fix = lambda s: privacy.redact(s, terms)
    text, body = (_field, _document) if argv[1] == "api" else (lambda s, fix: fix(s), lambda s, fix: fix(s))
    for i, name, value, joined, is_file in here:
        if is_file:
            value, said = _from_file(value, said, lambda s: body(s, fix))
        else:
            value, said = _worded(name, value, said, fix, text)
        argv[i if joined else i + 1] = f"{name}={value}" if joined else value
    return argv, said
