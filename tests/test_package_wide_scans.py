"""Checks that read every module of the package, taken out of slow test files so that every code change can run them
(tests/testmap.yaml, `fieldkit/*.py`). 2026-12-22: a stage that made its own release reached main because the check that
reads every module was not chosen for that pull request; main was red and nobody saw it for an hour."""
import re
from pathlib import Path

import pytest

from fieldkit import portable
from fieldkit.core import sync

ROOT = Path(portable.__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    for d in (".claude", ".gemini", ".codex"):                 # the agents "installed" on the stranger's computer
        (h / d).mkdir(parents=True)
    return h


def test_every_hook_command_in_the_source_reaches_the_portable_list(home):
    """A new `"{py}" -m fieldkit.X --hook` (or `"{py}" "{launch}" fieldkit.X --hook`, G17.86) line anywhere in the code must come out of a fresh apply; else it was left out."""
    import re
    found = set()
    for f in (ROOT / "fieldkit").rglob("*.py"):
        if "test" in f.name:
            continue
        for m in re.finditer(r"""["']\{py\}["']?\s+(?:-m\s+|["']\{launch\}["']\s+)(fieldkit[\w.]+)\s+(--(?:stop-)?hook)""", f.read_text(encoding="utf-8", errors="replace")):
            found.add((m.group(1), m.group(2)))
    assert found, "the scan found no hook command at all: the pattern is stale"
    portable.apply(home, "public")
    cmds = " ".join(c for _ev, _m, c in portable._hook_commands(home))
    left_out = sorted(f"{mod} {flag}" for mod, flag in found if f"{mod} {flag}" not in cmds)
    assert not left_out, f"hook command(s) in the source that a fresh install does not write: {left_out}"


def test_a_proof_list_beside_its_code_can_still_run():
    """`fieldkit mutate --check-plans` reads only tests/*mutations*.yaml. 2026-12-24: three rows of the lists that lie beside
    their code named text that was gone, one of them for months, and the check said "0 of 4462"."""
    from fieldkit.method import mutate
    lists = [p for d in ("fieldkit", "kits", "tests") for p in (ROOT / d).rglob("*mutations*.yaml") if p.parent != ROOT / "tests"]
    assert len(lists) > 5, "the scan found no list: the pattern is stale"
    dead = []
    for p in lists:
        for n, f, old, count in mutate.plan_rows(p.read_text(encoding="utf-8")) or []:
            text = (ROOT / f).read_text(encoding="utf-8") if (ROOT / f).is_file() else None
            why = mutate.row_refusal(old, count, text)
            if why:
                dead.append(f"{p.relative_to(ROOT).as_posix()} row {n} ({f}) {why}")
    assert not dead, dead


def test_no_module_defines_the_same_function_twice():
    """A second def of the same name wins silently and the first becomes a decoy.

    Found 2026-10-13 in release.py: a bad paste left two check()s. The second
    ran; the first was half of check() and half of prove(), and would have
    raised NameError had it ever been called. A maintainer editing the one a
    reader finds first would have changed nothing. Four helpers beside it were
    byte-identical second copies. Nothing failed, which is why a test has to
    look instead of a person.
    """
    import ast
    from collections import Counter
    from fieldkit.core import settings

    bad = {}
    for f in sorted((settings.ROOT / "fieldkit").rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        names = [n.name for n in tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        again = [n for n, c in Counter(names).items() if c > 1]
        if again:
            bad[f.relative_to(settings.ROOT).as_posix()] = again
    assert not bad, f"top-level names defined more than once: {bad}"


def test_no_reader_takes_the_first_page_of_check_runs_for_all():
    """The same mistake was mended in the dispatcher and in the merge train before, one place at a time."""
    root = Path(sync.__file__).resolve().parents[1]
    bad = []
    for p in root.rglob("*.py"):
        lines = p.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if "/check-runs" not in line or "/annotations" in line or line.lstrip().startswith(("#", '"""')):
                continue
            near = "\n".join(lines[max(0, i - 2):i + 3])
            if not any(w in near for w in ("--paginate", "page={page}", '"page": page', "check_name=", "_ci_pages(")):
                bad.append(f"{p.relative_to(root)}:{i + 1}")
    assert not bad, f"reads one page of check runs: {bad}; use sync.check_runs_cmd or engine.check_runs"


def test_no_new_bare_os_replace_baseline_only_shrinks():
    """A new bare os.replace is refused: use heldfile.replace for any file a person may have open (G17.51)."""
    import re
    base = {}
    for line in (ROOT / "tests" / "heldfile_baseline.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, n = line.rsplit(" ", 1)
            base[name] = int(n)
    for p in sorted((ROOT / "fieldkit").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        if rel == "fieldkit/core/heldfile.py":
            continue
        n = len(re.findall(r"\bos\.replace\(", p.read_text(encoding="utf-8", errors="replace")))
        assert n <= base.get(rel, 0), f"{rel}: {n} bare os.replace, baseline {base.get(rel, 0)}; use heldfile.replace"
        assert n >= base.get(rel, 0), (f"{rel}: {n} bare os.replace, baseline {base.get(rel, 0)}: lower the line in "
                                       "tests/heldfile_baseline.txt so the list only shrinks")


def _told():
    """[(file, table, key, English)] of every fixed sentence whose English stays in the code: the _tell calls, REASONS, DRY."""
    import ast
    import importlib

    from fieldkit import review, review_blocks, review_view
    from fieldkit.core import uilang
    root, out = Path(uilang.__file__).resolve().parents[1], []
    own = {root / "hog" / "churn.py": "churn_words.yaml", root / "hog" / "leaks.py": "findings_words.yaml"}
    for path in sorted(root.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if path not in own and "review_blocks import tell as _tell" not in text:
            continue
        table = path.with_name(own[path]) if path in own else review_blocks.TABLE
        module = "fieldkit." + ".".join(path.relative_to(root).with_suffix("").parts)
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_tell":
                e = n.args[1]
                english = e.value if isinstance(e, ast.Constant) else getattr(importlib.import_module(module), e.id)
                out.append((path.name, table, n.args[0].value, english))
    return out + [("reasons", review.TABLE, k, v) for k, v in {**review.REASONS, **review_view.DRY}.items()]


def test_the_english_in_the_code_is_the_english_of_the_table_and_no_word_is_left_unused():
    from fieldkit import review_blocks
    from fieldkit.core import uilang
    told = _told()
    assert {"autoaccept.py", "counsel.py", "models.py", "modelpolicy.py", "inboxauto.py", "lessons.py", "research_due.py",
            "vision_check.py", "leaks.py", "churn.py", "reasons"} <= {f for f, *_ in told}
    assert [(f, k) for f, table, k, english in told if uilang.words(table)["en"].get(k) != english] == []
    assert set(uilang.words(review_blocks.TABLE)["en"]) == {k for _, table, k, _ in told if table == review_blocks.TABLE}


_BY_HAND = re.compile(r"tracemalloc\s*\.\s*" + "start" + r"\s*\(|from\s+tracemalloc\s+import[^\n]*\b" + "start" + r"\b")


def _starts_by_hand(text):
    return bool(_BY_HAND.search(text))


def test_no_test_file_starts_tracemalloc_outside_the_shared_helper():
    """G19.163 part 2: one measure of a memory peak is judged on another thread's bytes; peak() in memhelp.py measures again."""
    planted = "import tracemalloc\n" + "tracemalloc." + "start()\n"
    assert _starts_by_hand(planted) and _starts_by_hand("from tracemalloc " + "import start\n")
    assert not _starts_by_hand("import tracemalloc\ntracemalloc.get_traced_memory()\n")
    tests = Path(__file__).parent
    offenders = sorted(str(p.relative_to(tests)) for p in tests.rglob("*.py")
                       if p.name != "memhelp.py" and _starts_by_hand(p.read_text(encoding="utf-8", errors="replace")))
    assert not offenders, f"start tracemalloc by hand, use memhelp.peak(): {offenders}"


# G19.166 point 3: every reader of the plan folders names the folder it needs
def test_every_reader_of_the_plan_folders_names_its_folder():
    import re
    from fieldkit.core.settings import load_yaml
    table = load_yaml((ROOT / "fieldkit" / "plan_readers.yaml").read_text(encoding="utf-8"))["readers"]
    marker = re.compile(r'docs/plan/rows|docs/plan/done|planrows\.(FOLDER|DONE_FOLDER|files|load|path_of)|ROWS_REL|"plan" / "rows"')
    touching = {p.relative_to(ROOT).as_posix() for p in (ROOT / "fieldkit").rglob("*.py")
                if marker.search(p.read_text(encoding="utf-8", errors="replace"))}
    touching.add("fieldkit/planclose.py")
    assert sorted(touching - set(table)) == [], "a reader names no folder: add it to fieldkit/plan_readers.yaml"
    assert sorted(set(table) - touching) == [], "a line in fieldkit/plan_readers.yaml names a module that reads no plan folder"
    assert {v["needs"] for v in table.values()} <= {"open", "both", "closed"}


# 2026-12-28: a batch of 24 changes went red because a test's made-up program 4242 was a real program on GitHub's
# Windows machine and the stop guard, rightly, refused to stop it. The list below only shrinks.
MADE_UP_SMALL = ['tests/test_antigravity_rotate_300k.py',
                 'tests/test_antigravity_session_start_ide.py',
                 'tests/test_app.py',
                 'tests/test_autopilot_runbook.py',
                 'tests/test_batch.py',
                 'tests/test_buildh_security_review.py',
                 'tests/test_ear_at_checkin.py',
                 'tests/test_g154_barriers.py',
                 'tests/test_hog.py',
                 'tests/test_hog_consoles.py',
                 'tests/test_leakgate.py',
                 'tests/test_link_one_listener.py',
                 'tests/test_lowprio_heat.py',
                 'tests/test_models.py',
                 'tests/test_own_start.py',
                 'tests/test_pager.py',
                 'tests/test_peers_link.py',
                 'tests/test_peers_link_relay.py',
                 'tests/test_peers_link_resume.py',
                 'tests/test_terminal.py',
                 'tests/test_undo.py']


def test_no_new_test_makes_up_a_program_number_a_computer_can_give():
    import re
    # the second form (28 Dec 13:43, tests/test_web_fetch.py): `self.a, self.pid = x, 4242` on a stand-in program
    small = re.compile(r"^\s+pid = \d{1,7}$|^.*\.pid\b[^#=\n]*=[^=#\n]*\b\d{1,7}\s*$", re.M)
    found = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("*.py")
                   if small.search(p.read_text(encoding="utf-8", errors="replace")))
    new = sorted(set(found) - set(MADE_UP_SMALL))
    assert not new, f"a made-up program number must be one no computer gives (2_000_000_001): {new}"
    assert sorted(set(MADE_UP_SMALL) - set(found)) == [], "a file was repaired: take it off MADE_UP_SMALL"
