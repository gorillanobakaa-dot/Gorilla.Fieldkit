"""rust/gorilla-audit/parity_callers.py: which old session readers something else still needs (G17.29).
2026-12-22: a table made by hand called session-cost removable while the cost guard and rotate import it."""
import importlib.util
from pathlib import Path

CRATE = Path(__file__).resolve().parents[1] / "rust" / "gorilla-audit"
_spec = importlib.util.spec_from_file_location("parity_callers", CRATE / "parity_callers.py")
pc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pc)

READER = '''
WORDS = {"x": "--deep"}
def lonely(): return "--only"
def _inner(): return WORDS
def shared(): return _inner()
def writer(): return kept_help()
def kept_help(): return 1
class Box:
    def method(self): return 2
def main(): return lonely()
'''


def _table(**files):
    rows = [("fn:reader." + n, "routine", f"fieldkit/reader.py::{n}", "rust") for n in ("lonely", "_inner", "shared", "kept_help", "method", "main")]
    rows += [("opt:--only", "option", "--only", "rust"), ("opt:--deep", "option", "--deep", "rust"), ("output:text", "output", "text table", "rust"),
             ("fn:reader.writer", "routine", "fieldkit/reader.py::writer", "keep-python")]
    entries = [{"id": f"old:{i}", "kind": k, "what": w, "status": s} for i, k, w, s in rows]
    data = {"hooks": [], "commands": {"old": {"modules": ["fieldkit/reader.py"], "entries": entries}, "none": {
        "modules": [], "entries": [{"id": "none:verb:x", "kind": "verb", "what": "x", "status": "rust"}]}}}
    texts = {"fieldkit/reader.py": READER, **{k.replace("__", "/") + ".py": v for k, v in files.items()}}
    return {r["row"]: r for r in pc.table(data, texts)}, data, texts


def test_a_function_only_its_own_command_uses_is_a_candidate():
    rows, _, _ = _table(fieldkit__cli="from . import reader\nreader.main()\n", tests__test_reader="from fieldkit import reader\nreader.lonely()\n")
    for row in ("fn:reader.lonely", "fn:reader.main", "opt:--only", "fn:reader.shared", "output:text"):
        assert rows[row]["verdict"] == "candidate", row
    assert rows["fn:reader.lonely"]["tests"] == ["tests/test_reader.py"]
    assert rows["output:text"]["function"] == ["reader.main"]
    assert rows["verb:x"]["verdict"] == "no code"


def test_what_a_keep_python_function_needs_stays():
    rows, _, _ = _table()
    assert rows["fn:reader.kept_help"]["verdict"] == "stays" and rows["fn:reader.kept_help"]["keep_python"] == ["reader.writer"]
    assert "fn:reader.writer" not in rows


def test_a_reader_another_file_imports_stays_and_so_does_what_it_needs():
    for how in ("from . import reader as r\nr.shared()\n", "from .reader import shared\n", "import fieldkit.reader\nfieldkit.reader.shared()\n",
                "def f():\n    from fieldkit.reader import shared as s\n    return s()\n", "ENTRY = 'fieldkit.reader:shared'\n"):
        rows, _, _ = _table(fieldkit__guard=how)
        assert rows["fn:reader.shared"]["callers"] == ["fieldkit/guard.py"], how
        assert rows["fn:reader._inner"]["verdict"] == rows["opt:--deep"]["verdict"] == "stays", how
        assert rows["fn:reader._inner"]["through_callers"] == ["fieldkit/guard.py"], how
        assert rows["fn:reader.lonely"]["verdict"] == "candidate", how


def test_a_method_stays_with_its_class():
    rows, _, _ = _table(fieldkit__guard="from .reader import Box\nBox().method()\n")
    assert rows["fn:reader.method"]["function"] == ["reader.Box"] and rows["fn:reader.method"]["verdict"] == "stays"


def test_the_page_says_every_row_and_that_nothing_goes_today():
    _, data, texts = _table(fieldkit__guard="from .reader import shared\n")
    text = pc.page(data, pc.table(data, texts), texts)
    assert "No line is removable today" in text and "| old | 9 | 4 | 5 | 0 |" in text
    assert "| `fn:reader._inner` | `reader._inner` | - | 0 | stays | needed by `shared`, used in `fieldkit/guard.py` |" in text


def test_the_hooks_that_import_the_real_session_cost_are_seen():
    import yaml
    data = yaml.safe_load((CRATE / "parity.yaml").read_text(encoding="utf-8"))
    hooks = ["fieldkit/lifecycle/costguard.py", "fieldkit/autopilot/budget.py"]
    paths = {p for c in data["commands"].values() for p in c["modules"]} | set(hooks)
    texts = {p: (CRATE.parents[1] / p).read_text(encoding="utf-8") for p in paths if (CRATE.parents[1] / p).is_file()}
    rows = [r for r in pc.table(data, texts) if r["command"] == "session-cost"]
    for hook in hooks:
        assert "session_cost as sc" not in texts[hook] or any(hook in r["callers"] and r["verdict"] == "stays" for r in rows), hook
