"""A parametrized case holds only values that are the same in every worker (don't rule
ci.no-number-of-this-run-in-a-test-name). 2026-12-27: a case held os.getpid(); CI runs four workers, each collected
another test name, and 14 shards ended with 'Different tests were collected' before any test ran. The push gate that
runs new tests once uses one worker and saw nothing."""
import ast
from pathlib import Path

CHANGING = {"os.getpid", "os.getppid", "time.time", "time.monotonic", "time.perf_counter", "uuid.uuid4", "uuid.uuid1",
            "random.random", "random.randint", "random.choice", "tempfile.mkdtemp", "tempfile.gettempdir",
            "datetime.now", "datetime.datetime.now", "date.today", "datetime.date.today"}
THROUGH = (ast.BinOp, ast.UnaryOp, ast.JoinedStr, ast.FormattedValue)   # a sum or a text made from the value
PLAIN = {"str", "int", "float", "repr", "round"}                        # still a plain value afterwards


def _name(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return ".".join(reversed(parts + [node.id])) if isinstance(node, ast.Name) else ""


def _in_name(node):
    """The changing calls that reach the test's name. pytest names a case by its plain values (numbers, text) and by
    a counter for anything else, so a call inside a dict or a list is not part of the name."""
    kids = []
    if isinstance(node, ast.Call):
        if _name(node.func) in CHANGING:
            return [(node.lineno, _name(node.func))]
        kids = node.args if _name(node.func) in PLAIN else []
    elif isinstance(node, THROUGH):
        kids = list(ast.iter_child_nodes(node))
    return [hit for kid in kids for hit in _in_name(kid)]


def _values(case):
    if isinstance(case, ast.Call) and _name(case.func).endswith("param"):
        return [] if any(k.arg == "id" for k in case.keywords) else case.args
    return case.elts if isinstance(case, ast.Tuple) else [case]


def changing(source):
    """-> [(line, call)] for every case value of a parametrize list that differs from process to process."""
    out = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and _name(node.func).endswith("parametrize") and len(node.args) > 1):
            continue
        if any(k.arg == "ids" for k in node.keywords) or not isinstance(node.args[1], (ast.List, ast.Tuple)):
            continue
        for case in node.args[1].elts:
            out += [hit for value in _values(case) for hit in _in_name(value)]
    return out


HEAD = "import os, time, pytest\n"
TAIL = "\ndef test_x(v):\n    pass\n"


def test_a_process_number_in_a_case_is_found():
    bad = HEAD + '@pytest.mark.parametrize("v, ok", [(os.getpid(), True), (5, False)])' + TAIL
    assert changing(bad) == [(2, "os.getpid")]
    assert changing(HEAD + '@pytest.mark.parametrize("v", [os.getppid(), 5])' + TAIL) == [(2, "os.getppid")]


def test_a_sum_or_a_text_made_from_it_is_found_too():
    bad = HEAD + '@pytest.mark.parametrize("v", [time.time() - 5, str(os.getpid()), f"p{os.getpid()}"])' + TAIL
    assert [what for _line, what in changing(bad)] == ["time.time", "os.getpid", "os.getpid"]


def test_what_is_not_part_of_the_name_is_let_through():
    in_a_dict = HEAD + '@pytest.mark.parametrize("v", [{"seen": time.time() - 5}, [os.getpid()]])' + TAIL
    fixed_word = HEAD + '@pytest.mark.parametrize("v", [pytest.param(os.getpid(), id="me")])' + TAIL
    named_list = HEAD + '@pytest.mark.parametrize("v", [os.getpid()], ids=["me"])' + TAIL
    assert changing(in_a_dict) == [] and changing(fixed_word) == [] and changing(named_list) == []
    assert changing(HEAD + '@pytest.mark.parametrize("v", [pytest.param(os.getpid())])' + TAIL) == [(2, "os.getpid")]


def test_no_test_file_holds_a_changing_value_in_a_case():
    found = []
    for path in sorted(Path(__file__).parent.rglob("test_*.py")):
        found += ["%s:%d %s" % (path.name, line, what) for line, what in changing(path.read_text(encoding="utf-8"))]
    assert not found, ("give each case a fixed word and read the changing value inside the test "
                       "(fk dont ci.no-number-of-this-run-in-a-test-name):\n" + "\n".join(found))
