from __future__ import annotations

import json
from pathlib import Path

from fieldkit import compileonce


def test_compileonce_build_and_check(tmp_path: Path):
    pkg = tmp_path / "fieldkit"
    pkg.mkdir()
    mod = pkg / "sample.py"
    mod.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    kits = tmp_path / "kits" / "demo"
    kits.mkdir(parents=True)
    kmod = kits / "tool.py"
    kmod.write_text("X = 42\n", encoding="utf-8")

    # Initially stale (no .pyc yet)
    chk0 = compileonce.check(tmp_path, dirs=("fieldkit", "kits"))
    assert chk0["ok"] is False
    assert chk0["stale_count"] == 2

    # Build once
    res1 = compileonce.build(tmp_path, dirs=("fieldkit", "kits"))
    assert res1["ok"] is True
    assert res1["total"] == 2
    assert res1["compiled_now"] == 2
    assert res1["errors"] == []

    # Check after build -> fresh
    chk1 = compileonce.check(tmp_path, dirs=("fieldkit", "kits"))
    assert chk1["ok"] is True
    assert chk1["fresh"] == 2
    assert chk1["stale_count"] == 0

    # Second build without changes compiles 0 files
    res2 = compileonce.build(tmp_path, dirs=("fieldkit", "kits"))
    assert res2["ok"] is True
    assert res2["compiled_now"] == 0

    # Touching source marks it stale until rebuilt
    mod.write_text("def add(a, b):\n    return a + b + 1\n", encoding="utf-8")
    chk_stale = compileonce.check(tmp_path, dirs=("fieldkit", "kits"))
    assert chk_stale["ok"] is False
    assert any(s["file"].replace("\\", "/") == "fieldkit/sample.py" for s in chk_stale["stale"])

    res3 = compileonce.build(tmp_path, dirs=("fieldkit", "kits"))
    assert res3["ok"] is True
    assert res3["compiled_now"] >= 1
    assert compileonce.check(tmp_path, dirs=("fieldkit", "kits"))["ok"] is True


def test_an_update_compiles_only_what_changed_and_starts_no_other_python(tmp_path, monkeypatch):
    """2026-12-24: every update started one Python per processor and gave them all the files."""
    import concurrent.futures

    from fieldkit.pycache import core

    def no_pool(*a, **k):
        raise AssertionError("a pool of programs was started")
    monkeypatch.setattr(concurrent.futures, "ProcessPoolExecutor", no_pool)
    pkg = tmp_path / "fieldkit"
    pkg.mkdir()
    for n in range(4):
        (pkg / f"m{n}.py").write_text("X = 1\n", encoding="utf-8")
    done, real = [], compileonce.compile_source
    monkeypatch.setattr(compileonce, "compile_source", lambda f, root: done.append(f.name) or real(f, root))
    assert compileonce.build(tmp_path)["compiled_now"] == 4
    (pkg / "m2.py").write_text("X = 22\n", encoding="utf-8")
    done.clear()
    res = compileonce.build(tmp_path)
    assert done == ["m2.py"] and (res["ok"], res["fresh"], res["total"]) == (True, 4, 4)
    (pkg / "m3.py").write_text("X = = 3\n", encoding="utf-8")
    bad = compileonce.build(tmp_path)
    assert not bad["ok"] and bad["stale_count"] == 1 and [e["file"][-5:] for e in bad["errors"]] == ["m3.py"]
    (pkg / "m3.py").unlink()
    assert core.warm(tmp_path)[2]


def test_bytecode_that_may_not_be_written_is_moved_aside_once(tmp_path, monkeypatch):
    pkg = tmp_path / "fieldkit"
    (pkg / "__pycache__").mkdir(parents=True)
    (pkg / "a.py").write_text("X = 1\n", encoding="utf-8")
    real, tries = compileonce.compile_source, []

    def once_refused(f, root):
        tries.append(f)
        if len(tries) == 1:
            raise PermissionError("root owns it")
        return real(f, root)
    monkeypatch.setattr(compileonce, "compile_source", once_refused)
    assert compileonce.build(tmp_path)["ok"] and len(tries) == 2
    assert [p.name for p in pkg.iterdir() if p.name.startswith(".pycache-stale-")]


def test_compileonce_cli_json(tmp_path: Path, capsys):
    pkg = tmp_path / "fieldkit"
    pkg.mkdir()
    (pkg / "a.py").write_text("VAL = 1\n", encoding="utf-8")

    rc_b = compileonce.main(["build", "--root", str(tmp_path), "--json"])
    out_b = json.loads(capsys.readouterr().out)
    assert rc_b == 0
    assert out_b["ok"] is True
    assert out_b["compiled_now"] == 1

    rc_c = compileonce.main(["check", "--root", str(tmp_path), "--json"])
    out_c = json.loads(capsys.readouterr().out)
    assert rc_c == 0
    assert out_c["ok"] is True
    assert out_c["fresh"] == 1


def test_pfind_help_is_available_before_gather(tmp_path, monkeypatch, capsys):
    from fieldkit.desk import pfind

    monkeypatch.setattr(pfind.settings, "ROOT", tmp_path)
    assert pfind.main(["--help"]) == 0
    assert "fieldkit gather --only pfind" in capsys.readouterr().out
    assert pfind.main(["needle"]) == 2
    assert "tool source missing" in capsys.readouterr().err


def test_pfind_launcher_refuses_missing_and_same_size_stale_bytecode(tmp_path, monkeypatch, capsys):
    import os

    from fieldkit.desk import pfind

    source = tmp_path / compileonce.PFIND_FILE
    source.parent.mkdir(parents=True)
    source.write_text('def main():\n    print("found")\n    return 0\n', encoding="utf-8")
    monkeypatch.setattr(pfind.settings, "ROOT", tmp_path)
    monkeypatch.setattr(pfind.sys, "argv", ["pfind"])
    monkeypatch.setattr(pfind.sys, "path", list(pfind.sys.path))
    assert pfind.main() == 3
    assert "compileonce build" in capsys.readouterr().err
    assert compileonce.build(tmp_path)["compiled_now"] == 1
    _, bytecode, _ = compileonce.pyc_is_fresh(source)
    before = bytecode.stat().st_mtime_ns
    assert pfind.main() == pfind.main() == 0
    assert capsys.readouterr().out == "found\nfound\n"
    assert bytecode.stat().st_mtime_ns == before
    mtime = source.stat().st_mtime_ns
    source.write_text('def main():\n    print("other")\n    return 0\n', encoding="utf-8")
    os.utime(source, ns=(mtime, mtime))
    assert pfind.main() == 3
    assert "stale pfind bytecode" in capsys.readouterr().err
    assert bytecode.stat().st_mtime_ns == before
    assert compileonce.build(tmp_path)["compiled_now"] == 1
    assert pfind.main() == 0
    assert capsys.readouterr().out == "other\n"


def test_pfind_prepared_startup_translates_no_source_twice(tmp_path):
    """P45: two normal starts on a prepared tree translate nothing (-v prints "code object from x.py")."""
    import re
    import subprocess
    import sys

    source = tmp_path / compileonce.PFIND_FILE
    source.parent.mkdir(parents=True)
    source.write_text('def main():\n    print("found")\n    return 0\n', encoding="utf-8")
    compileonce.build(tmp_path)
    compileonce.build(compileonce.ROOT)
    code = ("import sys; from pathlib import Path; from fieldkit.desk import pfind; "
            "pfind.settings.ROOT = Path(sys.argv.pop(1)); sys.exit(pfind.main())")
    for _ in range(2):
        run = subprocess.run([sys.executable, "-v", "-c", code, str(tmp_path)], cwd=compileonce.ROOT,
                             capture_output=True, text=True, errors="replace")
        assert run.returncode == 0 and run.stdout == "found\n"
        translated = re.findall(r"^# code object from '?(.*[.]py)'?$", run.stderr, re.M)
        assert [p for p in translated if "pfind" in p or str(compileonce.ROOT / "fieldkit") in p] == []

