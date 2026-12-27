"""fieldkit aiclean compare ORIGINAL COPY [--only ID[,ID]]: compare two CLEAN-PREVIEW files, tool by tool.

Reads only. Each file is read line by line and one tool's section at a time (the other tool's section
is never held), so an old two-core laptop is not kept at full load. It prints, per tool, the places
only the original lists, the places only the copy lists, and whether the sizes agree.
Exit 0: no difference. Exit 3: a difference. Exit 2: bad usage."""
import re
import sys

_ROW = re.compile(r"^\s+\[[^\]]*\]\s+(\S+ ?\S*)\s{2,}(.*?)(?:\s{3}- .*)?$")


def sections(path):
    """Yield (tool id, {place: size text}) one tool at a time from a preview file."""
    tool, rows = None, {}
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if line.startswith("=== "):
                if tool is not None:
                    yield tool, rows
                head = line[4:].split("  ")[0].strip()
                tool, rows = (head if "registry" not in head and "in use" not in head and "left alone" not in head
                              else None), {}
            elif tool is not None:
                m = _ROW.match(line)
                if m:
                    rows[m.group(2).strip()] = m.group(1).strip()
        if tool is not None:
            yield tool, rows


def _index(path, only):
    """Tool id -> number of places; the sections themselves are not kept."""
    return {t: len(r) for t, r in sections(path) if not only or t in only}


def compare(orig, copy, only=None):
    """Return {tool: (only_orig, only_copy, size_differs)} for tools with a difference, and the tool list."""
    only = set(only or [])
    tools = sorted(set(_index(orig, only)) | set(_index(copy, only)))
    diffs = {}
    for t in tools:                                   # one tool at a time: read its section, compare, drop it
        a = next((r for k, r in sections(orig) if k == t), {})
        b = next((r for k, r in sections(copy) if k == t), {})
        d = ([p for p in a if p not in b], [p for p in b if p not in a], [p for p in a if p in b and a[p] != b[p]])
        if any(d):
            diffs[t] = d
    return diffs, tools


def main(argv):
    if not argv or argv[0] in ("-h", "--help") or len(argv) < 2:
        print(__doc__.strip())
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    only = []
    if "--only" in argv:
        i = argv.index("--only")
        only = [x for x in argv[i + 1].split(",") if x] if i + 1 < len(argv) else []
        argv = argv[:i] + argv[i + 2:]
    diffs, tools = compare(argv[0], argv[1], only)
    for t in tools:
        d = diffs.get(t)
        print("%s: %s" % (t, "same" if not d else "only original %d, only copy %d, size differs %d" % tuple(map(len, d))))
        for label, items in zip(("only original", "only copy", "size differs"), d or ()):
            for p in items[:5]:
                print("    %s: %s" % (label, p))
    print("%d tools compared, %d differ." % (len(tools), len(diffs)))
    if diffs:
        print("NEXT: fieldkit aiclean compare %s %s --only %s" % (argv[0], argv[1], ",".join(diffs)))
    return 3 if diffs else 0
