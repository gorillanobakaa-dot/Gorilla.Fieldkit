"""A reader of rules/ finds the folder through the one resolver (fieldkit/core/rulesroot.py), never beside its own code.

2026-12-27: Fieldkit was installed as a wheel (a copy in site-packages). `fieldkit rules hooks --held` crashed there with
FileNotFoundError .../site-packages/rules/song.yaml: fieldkit/rules_song.py took the folder its code is in, while its
siblings (rules.py, rules_lint.py, rules_principles.py) already asked rules_root (G15.23). Two more readers had the same
line and had not crashed yet. The gate below reads every module, so the next reader is refused before it merges.
"""
import importlib
import re
from pathlib import Path

import pytest

from fieldkit.core import rulesroot

ROOT = Path(__file__).resolve().parents[1]

#: the text names a file or folder under rules/
NAMES_RULES = re.compile(r"""["']rules/[\w./-]+["']|/\s*["']rules["']""")
#: the module takes the folder its own code is in as the project folder
CODE_ROOT = re.compile(r"^ROOT\s*=\s*Path\(__file__\)", re.M)

#: a module that names rules/ and keeps the code folder, with the reason it may; a name that no longer fits fails the test
EXEMPT = {
    "fieldkit/vision_check.py": "goal_file() returns None when no goal file is there (no crash); its ROOT also says where "
                                "state/ is written, so it moves with the wider class: 27 modules read docs/, tests/, kits/ "
                                "or rust/ beside their code (counted 2026-12-27)",
}

READERS = ["fieldkit.rules_song", "fieldkit.memory_trace", "fieldkit.rules_repos",
           "fieldkit.masterplan", "fieldkit.planrows", "fieldkit.plan", "fieldkit.plan_progress"]

#: the text names the master plan's rows or tables (G19.506: `fk master` typed in the home folder read site-packages and
#: said "10 left, 11 rows" while the plan stood at 88 left of 223)
NAMES_PLAN = re.compile(r"docs/plan|PLAN_FILES|planrows\.|masterplan\.")
EXEMPT_PLAN = {
    "fieldkit/core/sync.py": "the sync hands over to the folder the wheel was built from before it reads anything (from_source)",
    "fieldkit/gaps/__init__.py": "names a plan file in a message only; its ROOT moves with the wider class of docs/ readers",
    "fieldkit/ideas.py": "calls planrows, which asks the resolver itself; its own ROOT says where state/ is written",
}


def skips_resolver_for_the_plan(text):
    """-> True when this source reads the master plan from the folder its code is in."""
    return bool(NAMES_PLAN.search(text)) and bool(CODE_ROOT.search(text))


def plan_offenders(root=ROOT):
    files = sorted((Path(root) / "fieldkit").rglob("*.py"))
    return [f.relative_to(root).as_posix() for f in files if skips_resolver_for_the_plan(f.read_text(encoding="utf-8", errors="replace"))]


def skips_resolver(text):
    """-> True when this source reads rules/ from the folder its code is in."""
    return bool(NAMES_RULES.search(text)) and bool(CODE_ROOT.search(text))


def offenders(root=ROOT):
    out = []
    for f in sorted((Path(root) / "fieldkit").rglob("*.py")):
        if skips_resolver(f.read_text(encoding="utf-8", errors="replace")):
            out.append(f.relative_to(root).as_posix())
    return out


def test_the_gate_sees_a_reader_that_skips_the_resolver():
    bad = 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nPOLICY = "rules/song.yaml"\n'
    good = bad.replace("ROOT = Path(__file__).resolve().parents[1]", "ROOT = rules_root(Path(__file__).resolve().parents[1])")
    joined = bad.replace('POLICY = "rules/song.yaml"', 'P = ROOT / "rules" / "song.yaml"')
    assert skips_resolver(bad) and skips_resolver(joined)
    assert not skips_resolver(good)
    assert not skips_resolver('ROOT = Path(__file__).resolve().parents[1]\nDOC = "docs/VISION.md"\n')   # not a rules/ reader


def test_no_reader_of_rules_takes_the_folder_of_its_code():
    found = offenders()
    new = [f for f in found if f not in EXEMPT]
    assert not new, (f"{new}: reads rules/ beside its own code; from a wheel that is site-packages and the file is not "
                     "there. Write: ROOT = rules_root(Path(__file__).resolve().parents[1])  (fieldkit/core/rulesroot.py)")
    stale = [f for f in EXEMPT if f not in found]
    assert not stale, f"{stale}: no longer needs its line in EXEMPT, take it out"


@pytest.mark.parametrize("name", READERS)
def test_a_reader_takes_its_folder_from_the_resolver(name, monkeypatch, tmp_path):
    mod = importlib.import_module(name)
    monkeypatch.setattr(rulesroot, "rules_root", lambda code_root=None, **k: tmp_path)
    try:
        importlib.reload(mod)
        assert mod.ROOT == tmp_path, f"{name}.ROOT is the folder of its code: a wheel has no rules/ there"
    finally:
        monkeypatch.undo()
        importlib.reload(mod)
    assert (Path(mod.ROOT) / "rules" / "rules.yaml").is_file()


def test_the_song_sheet_is_read_from_the_checkout_a_wheel_was_built_from(tmp_path, monkeypatch):
    """The crash itself: site-packages has no rules/, the install stamp names the checkout, the policy is read there."""
    from fieldkit import rules_song as S
    checkout, site = tmp_path / "checkout", tmp_path / "site-packages"
    (checkout / "rules").mkdir(parents=True)
    site.mkdir()
    (checkout / "rules" / "rules.yaml").write_text("core: []\n", encoding="utf-8")
    (checkout / "rules" / "song.yaml").write_bytes((ROOT / S.POLICY).read_bytes())
    monkeypatch.setenv("FIELDKIT_CACHE_DIR", str(tmp_path / "cache"))
    with pytest.raises(FileNotFoundError):
        S.policy(site)                                                       # what the wheel did until today
    found = rulesroot.rules_root(site, env={}, stamp={"source": str(checkout)})
    assert found == checkout
    assert S.policy(found) == S.policy(ROOT) and S.hook_policy(found) == S.policy(ROOT)


def test_g19_506_no_reader_of_the_plan_takes_the_folder_of_its_code():
    bad = 'from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\nROWS = "docs/plan/rows"\n'
    assert skips_resolver_for_the_plan(bad)
    assert not skips_resolver_for_the_plan(bad.replace("Path(__file__).resolve().parents[1]", "rules_root(Path(__file__).resolve().parents[1])"))
    found = plan_offenders()
    new = [f for f in found if f not in EXEMPT_PLAN]
    assert not new, (f"{new}: reads the master plan beside its own code; from a wheel that is site-packages and the plan "
                     "is not there. Write: ROOT = rules_root(Path(__file__).resolve().parents[1])")
    stale = [f for f in EXEMPT_PLAN if f not in found]
    assert not stale, f"{stale}: no longer needs its line in EXEMPT_PLAN, take it out"


def test_g19_506_the_plan_counted_from_a_wheel_is_the_checkouts_plan(tmp_path, monkeypatch):
    """The count `fk master` prints comes from the folder the resolver names, whatever folder the code is in."""
    from fieldkit import masterplan, planrows
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    for i in (1, 2, 3):
        (rows / f"T1.{i}.md").write_text(f"---\nstate: OPEN\nplan: T1\n---\nrow {i}\n", encoding="utf-8")
    monkeypatch.setattr(rulesroot, "rules_root", lambda code_root=None, **k: tmp_path)
    try:
        importlib.reload(planrows)
        importlib.reload(masterplan)
        assert masterplan.ROOT == tmp_path and sorted(masterplan.entries()) == ["T1.1", "T1.2", "T1.3"]
    finally:
        monkeypatch.undo()
        importlib.reload(planrows)
        importlib.reload(masterplan)



def test_g19_506_master_plan_prints_the_same_count_from_any_folder(tmp_path):
    """Step 3: `fieldkit plan master` typed in an empty folder gives the checkout's own MASTER PLAN line."""
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONPATH=str(ROOT))

    def plan_line(cwd):
        out = subprocess.run([sys.executable, "-m", "fieldkit", "plan", "master"], cwd=cwd, env=env,
                             capture_output=True, text=True, timeout=300).stdout
        return [ln for ln in out.splitlines() if ln.startswith("MASTER PLAN:")]
    here = plan_line(ROOT)
    assert here, "the checkout printed no MASTER PLAN line"
    assert plan_line(tmp_path) == here


def test_g19_506_sitrep_shows_its_report_from_any_folder(tmp_path):
    """Step 3: `fieldkit sitrep` typed in an empty folder shows the report, never "failed its own check"."""
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    out = subprocess.run([sys.executable, "-m", "fieldkit", "sitrep"], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=300).stdout
    assert "# One line" in out, "the report was not shown from an empty folder: " + out[:200]
    assert "failed its own check" not in out
