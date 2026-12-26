"""fieldkit ship preflight --audit (alias `fk preflight-audit`): does every CI step have a local gate that wakes on every
file the step reads? (owner 2026-12-19, plan G12.11: no PR goes red for a reason the harness already knows.)

Three findings, each with the exact fix:
  1. a command in a PR-blocking workflow (`ci_workflows` in preflight.yaml) that no `ci_steps` row names: a new CI step
     without a gate (or a stated reason it cannot have one);
  2. a gate that mirrors a CI step, has a `when` filter, and does not wake on a file class it `reads:` (or declares no
     `reads:`): the gate sleeps while CI fails (PR 2019: docs/PLATFORMS.md; PR 2017: site/*.html);
  3. a signature in ci-gates.yaml whose `gate:` is missing, or is neither a preflight gate nor an existing file.
No pytest runs here (rules/CORE.md TESTS ONCE); it reads YAML and globs, well under a second.
"""
import fnmatch
import re
import sys
from pathlib import Path

CMD = re.compile(r"python3? (?:-m [\w.]+|[\w./-]+\.py)[^;&|\n#]*|(?:(?<=\n)|^|(?<=[;&|]))[ \t]*(?:fieldkit|fk) [a-z][^;&|\n#]*")
SKIP = ("-m pip", "-m uv", "pip install")


def samples(glob):
    """The path a glob stands for, matched the way `when` is (fnmatch: `*` also crosses folders)."""
    return {glob.replace("**/", "a/b/").replace("*", "x")}


def wakes_on(when, glob):
    """True when a gate filtered by `when` runs for every file the glob can name (no filter = always)."""
    return not when or all(any(fnmatch.fnmatch(s, w) for w in when) for s in samples(glob))


def ci_commands(root, workflows):
    """Every python, fieldkit and fk command in the `run:` steps of the given workflows, one entry each, whitespace folded."""
    from ..core import settings
    out = {}
    for rel in workflows:
        path = Path(root) / rel
        if not path.is_file():
            continue
        for job in ((settings.read_file(path) or {}).get("jobs") or {}).values():
            for step in job.get("steps") or []:
                for c in CMD.findall(str(step.get("run") or "")):
                    c = " ".join(c.split())
                    if not any(s in c for s in SKIP):
                        out.setdefault(c, rel)
    return out


def audit(root=".", spec=None):
    from ..core import settings
    from . import shippreflight as sp
    root = Path(root)
    spec = spec or root / "fieldkit" / "method" / "preflight.yaml"
    data = settings.read_file(spec) or {}
    gates = {g["id"]: g for g in sp.load(spec)}
    rows = data.get("ci_steps") or []
    found = []
    cmds = ci_commands(root, data.get("ci_workflows") or [])
    for cmd, wf in sorted(cmds.items()):
        if not any(r.get("run") and r["run"] in cmd for r in rows):
            found.append(f"CI step `{cmd}` ({Path(wf).name}) has no gate: add a gate in preflight.yaml and a ci_steps row "
                         "{run, gate}, or a row {run, exempt: WHY} when it cannot run here")
    for r in rows:
        tag = r.get("run", "?")
        if not r.get("run") or bool(r.get("gate")) == bool(r.get("exempt")):
            found.append(f"ci_steps row {tag!r} needs run and exactly one of gate / exempt (a reason)")
            continue
        if r.get("gate") and r["gate"] not in gates:
            found.append(f"ci_steps row {tag!r} names gate {r['gate']!r}, which preflight.yaml does not have")
        if cmds and not any(tag in c for c in cmds):
            found.append(f"ci_steps row {tag!r} matches no CI command any more: remove the row")
        g = gates.get(r.get("gate"))
        if g and g.get("when"):
            reads = g.get("reads") or []
            if not reads:
                found.append(f"gate {g['id']} has a `when` filter but declares no `reads:` (the file classes `{tag}` reads): "
                             "declare them, or drop `when` so the gate always runs")
            for glob in reads:
                if not wakes_on(g["when"], glob):
                    found.append(f"gate {g['id']} does not wake on {glob} although `{tag}` reads it: add the pattern to its "
                                 "`when`, or drop `when`")
    sigs = root / "fieldkit" / "build" / "signatures" / "ci-gates.yaml"
    if sigs.is_file():
        for s in (settings.read_file(sigs) or {}).get("signatures", []) or []:
            gate = str(s.get("gate") or "")
            if not gate:
                found.append(f"signature {s.get('id')} names no gate: add `gate:` (a preflight gate id or the test that fails)")
            elif gate not in gates and not (root / gate).is_file():
                found.append(f"signature {s.get('id')} names gate {gate!r}, which is neither a preflight gate nor a file")
    return found


# A test that touches any of these needs a process, a temp folder or a patched world: not a file check.
_DOES_MORE = ("tmp_path", "tmpdir", "monkeypatch", "subprocess", "fkproc", "proc.run", "socket", "mock", "capsys", "fixture",
              "Popen", "threading", "os.environ", "requests", "urllib")
_READS_REPO = ("__file__", "git ls-files", "read_text(", "safe_load", "load_yaml", "settings.read_file")


def _file_only(f, named):
    try:
        src = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    stem = f.stem[len("test_"):]
    return (any(w in src for w in _READS_REPO) and not any(w in src for w in _DOES_MORE)
            and f.name not in named and f"fieldkit.method.{stem}" not in named and f"{stem}:" not in named)


def file_only_tests(root="."):
    """-> the CI test files (tests/**/test_*.py, as `subfolder/test_x.py` relative to tests/) that only read repository
    files (no temp folder, patch, process or network, and they open a file of the repository) and that neither a gate of
    preflight.yaml names nor `file_only_reasons:` (path -> why no gate can do it) explains. Each gets a gate in
    preflight.yaml (`fn: module:gate`, `when:`) or a written reason (G19.159 part 2, 2026-12-25)."""
    root = Path(root)
    spec = root / "fieldkit" / "method" / "preflight.yaml"
    text = spec.read_text(encoding="utf-8", errors="replace") if spec.is_file() else ""
    reasons = _reasons(text)
    text = re.sub(r"^file_only_reasons:.*?(?=^\S|\Z)", "", text, flags=re.M | re.S)   # the table names files; it is no gate
    tests = root / "tests"
    return [rel for rel in sorted(f.relative_to(tests).as_posix() for f in tests.rglob("test_*.py"))
            if rel not in reasons and _file_only(tests / rel, text)]


def _reasons(text):
    """-> {test path: reason} from the `file_only_reasons:` table of preflight.yaml (an empty reason is no reason)."""
    from fieldkit.core.settings import load_yaml
    table = (load_yaml(text) or {}).get("file_only_reasons") or {} if text else {}
    return {k: v for k, v in table.items() if isinstance(v, str) and v.strip()}


def main(argv=None, prog="fieldkit ship preflight --audit"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    found = audit(a.repo) + [f"CI test file tests/{t} only reads repository files: give it a gate in preflight.yaml "
                             "(`fn: module:gate`, `when:`) or a reason in `file_only_reasons:`" for t in file_only_tests(a.repo)]
    if a.json:
        import json
        print(json.dumps({"ok": not found, "findings": found}, indent=1))
    else:
        print(f"PREFLIGHT AUDIT {'FAIL' if found else 'PASS'}: {len(found)} gap(s)")
        for f in found:
            print("  GAP " + f)
        print("NEXT: " + ("fix each GAP as it says, then run `fk preflight-audit` again" if found else "fk preflight"))
    return 3 if found else 0


def gate(root):
    """The preflight gate: None (pass) or the findings as one line."""
    return "; ".join(audit(root)[:4]) or None


if __name__ == "__main__":
    sys.exit(main())
