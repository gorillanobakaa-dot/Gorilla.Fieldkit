"""Every file we ship is readable by the oldest Python pyproject.toml promises (G17.77).

CI runs one Python, a newer one, so a line only the newer one reads passes every test and then stops the whole
program on an older computer: Debian 12 has Python 3.11, and `fieldkit/zero/schedule.py` could not be imported there
(2026-12-22: 14 places in 2 files, written as `f"{job["unit"]}.timer"`). This reads the source the way the newer
Python does and names every such place, so the promise is checked without a second Python on the runner.
"""
import ast
import io
import re
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHIPPED = ("fieldkit", "kits", "inventory.py", "install_skills.py")
newer = pytest.mark.skipif(sys.version_info < (3, 12), reason="an older Python refuses such a file by itself")


def floor(root=ROOT):
    """The oldest Python the project promises -> (3, 11)."""
    m = re.search(r'^requires-python\s*=\s*">=\s*(\d+)\.(\d+)', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    return (int(m.group(1)), int(m.group(2)))


def _quote(text):
    """The quote a string token opens with: one character, or three."""
    body = text.lstrip("rRbBuUfF")
    return body[:3] if body[:3] in ('"""', "'''") else body[:1]


def needs_312(source):
    """Places only Python 3.12 or later reads -> [(line, why)]. Needs Python 3.12 itself to run."""
    found, open_ = [], []        # open_: the quote of each f-string we are inside, outermost first

    def clash(q):
        return any(q == s or (len(s) == 1 and q[0] == s) for s in open_)
    for t in tokenize.generate_tokens(io.StringIO(source).readline):
        if t.type == tokenize.FSTRING_START:
            if clash(_quote(t.string)):
                found.append((t.start[0], "the quote of the f-string is used again inside its braces"))
            open_.append(_quote(t.string))
        elif t.type == tokenize.FSTRING_END:
            open_.pop()
        elif not open_:
            continue
        elif t.type == tokenize.STRING:
            if clash(_quote(t.string)):
                found.append((t.start[0], "the quote of the f-string is used again inside its braces"))
            elif "\\" in t.string:
                found.append((t.start[0], "a backslash inside the braces of an f-string"))
        elif t.type == tokenize.FSTRING_MIDDLE and len(open_) > 1 and "\\" in t.string:
            found.append((t.start[0], "a backslash inside the braces of an f-string"))
        elif t.type == tokenize.COMMENT:
            found.append((t.start[0], "a comment inside the braces of an f-string"))
        elif t.type == tokenize.NL and any(len(s) == 1 for s in open_):
            found.append((t.start[0], "a line break inside the braces of a one-line f-string"))
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.TypeAlias):
            found.append((node.lineno, "a `type X = ...` line"))
        elif getattr(node, "type_params", None):
            found.append((node.lineno, "type parameters in square brackets after a name"))
    return sorted(set(found))


def shipped(root=ROOT):
    for name in SHIPPED:
        p = root / name
        yield from (sorted(p.rglob("*.py")) if p.is_dir() else [p] if p.is_file() else [])


@newer
@pytest.mark.parametrize("line, why", [
    ('x = f"{job["unit"]}.timer"', "quote"),
    ("x = f'{job['unit']}.timer'", "quote"),
    ('x = f"{f"{a}"}"', "quote"),
    ('x = f"""{f"""{a}"""}"""', "quote"),
    ('x = f"{", ".join(a)}"', "quote"),
    ("x = f\"{'\\n'.join(a)}\"", "backslash"),
    ("x = f\"{re.sub(r'^\\s+', '', a)} b\"", "backslash"),
    ("x = f\"{f'a\\n{b}'}\"", "backslash"),
    ('x = f"""{a  # why\n}"""', "comment"),
    ('x = f"{a +\n b}"', "line break"),
    ("type Pair = tuple[int, int]", "type X"),
    ("def first[T](a: list[T]) -> T:\n    return a[0]", "type parameters"),
    ("class Box[T]:\n    pass", "type parameters"),
])
def test_each_newer_form_is_named(line, why):
    got = needs_312(line + "\n")
    assert got and why in got[0][1], got


@newer
@pytest.mark.parametrize("line", [
    "x = f\"{job['unit']}.timer\"",
    "x = f'{job[\"unit\"]}.timer'",
    'x = f"""{job["unit"]}.timer"""',
    "x = f\"{f'{a}'}\"",
    'x = f"a\\n{b}"',
    'x = f"{a:>{w}}"',
    'x = f"""{a +\n b}"""',
    'x = "{" + "\\n".join(a) + "}"',
    "x = rf'^\\s+{a}'",
])
def test_what_the_older_python_reads_is_left_alone(line):
    assert needs_312(line + "\n") == []


def test_the_floor_is_read_from_the_project_file(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nrequires-python = ">=3.10"\n', encoding="utf-8")
    assert floor(tmp_path) == (3, 10) and floor() >= (3, 9)


@newer
def test_no_shipped_file_needs_a_newer_python_than_promised():
    if floor() >= (3, 12):
        pytest.skip("the project promises 3.12 or later: these forms are allowed")
    bad = [f"{f.relative_to(ROOT).as_posix()}:{line}: {why}"
           for f in shipped() for line, why in needs_312(f.read_text(encoding="utf-8"))]
    assert not bad, "Python %d.%d cannot read:\n  " % floor() + "\n  ".join(bad[:40])


def test_the_scan_covers_the_program_itself():
    files = list(shipped())
    assert len(files) > 500 and ROOT / "fieldkit" / "zero" / "schedule.py" in files
