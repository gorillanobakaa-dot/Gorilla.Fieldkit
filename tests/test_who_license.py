"""who license: the Sysinternals license is accepted by the person's one yes on the mandate, and only by it. The
registry is a dict here; nothing on this computer is read or written."""
import yaml

from fieldkit.core import settings
from fieldkit.mandate import machine, mandate as M
from fieldkit.who import license

CFG = {"tools": {"handle": {"eula": r"Software\Sysinternals\Handle"},
                 "autoruns": {"eula": r"Software\Sysinternals\Autoruns"},
                 "lms": {"eula": ""}}}


def _reg(monkeypatch, **have):
    """A registry as a dict: {key: 1}. -> (read, write, the dict)."""
    monkeypatch.setattr(license, "system", lambda: "win32")
    reg = dict(have)
    return (lambda k: reg.get(k) == 1), (lambda k: reg.__setitem__(k, 1)), reg


def test_without_the_mandate_line_nothing_is_accepted(monkeypatch, tmp_path):
    read, write, reg = _reg(monkeypatch)
    r = license.accept(CFG, mandate="", read=read, write=write, path=tmp_path / "rec.json")
    assert r["status"] == "refused" and reg == {} and not (tmp_path / "rec.json").exists()
    assert "approve screen" in r["why"]


def test_the_mandate_line_accepts_every_program_and_records_it(monkeypatch, tmp_path):
    read, write, reg = _reg(monkeypatch, **{r"Software\Sysinternals\Handle": 1})      # the person accepted Handle by hand
    rec = tmp_path / "rec.json"
    r = license.accept(CFG, mandate="owner-wide", read=read, write=write, path=rec, now=5)
    assert r["status"] == "accepted" and r["set"] == [r"Software\Sysinternals\Autoruns"]
    assert reg == {r"Software\Sysinternals\Handle": 1, r"Software\Sysinternals\Autoruns": 1}
    d = license.recorded(rec)
    assert d["mandate"] == "owner-wide" and d["set"] == [r"Software\Sysinternals\Autoruns"] and d["terms"] == license.TERMS
    by = {x["program"]: x["by"] for x in license.state(CFG, read, rec)}
    assert by == {"handle": "you", "autoruns": "the mandate"}, "a program with no license (lms) is not listed"
    again = license.accept(CFG, mandate="owner-wide", read=read, write=write, path=rec)
    assert again["status"] == "present" and again["set"] == []


def test_a_value_that_did_not_take_is_not_reported_accepted(monkeypatch, tmp_path):
    read, _write, reg = _reg(monkeypatch)
    r = license.accept(CFG, mandate="owner-wide", read=read, write=lambda k: None, path=tmp_path / "rec.json")
    assert r["status"] == "failed" and r["set"] == [] and reg == {}, "the registry is read back, not the call trusted"


def test_undo_takes_back_only_what_fieldkit_recorded(monkeypatch, tmp_path):
    read, write, reg = _reg(monkeypatch, **{r"Software\Sysinternals\Handle": 1})
    rec = tmp_path / "rec.json"
    license.accept(CFG, mandate="owner-wide", read=read, write=write, path=rec)
    r = license.undo(clear=lambda k: reg.pop(k, None), path=rec)
    assert r["cleared"] == [r"Software\Sysinternals\Autoruns"] and reg == {r"Software\Sysinternals\Handle": 1}
    assert license.undo(clear=lambda k: reg.pop(k, None), path=rec)["status"] == "nothing"


def test_covered_only_by_a_mandate_in_force_that_carries_the_line():
    line = {"machine_prerequisites": [{"id": license.ENTRY}]}
    other = {"machine_prerequisites": [{"id": "git-longpaths"}]}
    assert license.covered(lambda: ["a.yaml", "b.yaml"], {"a.yaml": other, "b.yaml": line}.get) == "b"
    assert license.covered(lambda: ["a.yaml"], {"a.yaml": other}.get) == ""
    assert license.covered(lambda: [], line.get) == "", "no mandate in force: nothing is covered"

    def broken(p):
        raise ValueError("unreadable")
    assert license.covered(lambda: ["a.yaml"], broken) == "", "a mandate that does not load covers nothing"


def test_nothing_to_accept_off_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(license, "system", lambda: "linux")
    assert license.present(CFG, lambda k: False) is True
    wrote = []
    r = license.accept(CFG, mandate="owner-wide", read=lambda k: False, write=wrote.append, path=tmp_path / "r.json")
    assert r["status"] == "not-this-platform" and wrote == []
    assert license.say(license.state(CFG, lambda k: False, tmp_path / "r.json"), "") == \
        ["LICENSE: nothing to accept on this system"]


def test_the_answer_names_who_accepted_and_the_next_step(monkeypatch, tmp_path):
    read, _w, _reg_ = _reg(monkeypatch, **{r"Software\Sysinternals\Handle": 1})
    rows = license.state(CFG, read, tmp_path / "none.json")
    lines = license.say(rows, "")
    assert lines[0] == "LICENSE: 1 of 2 Sysinternals programs accepted"
    assert "accepted by you" in lines[1] and "not accepted" in lines[2]
    assert lines[-1].startswith("NEXT: fieldkit mandate renew") and "owner-wide.prereqs.yaml" in lines[-1]
    assert "mandate prereqs apply" in license.say(rows, "owner-wide")[-1], "the mandate has the line: apply, no new yes"
    assert not any(x.startswith("NEXT") for x in license.say([dict(r, accepted=True, by="you") for r in rows], ""))


def test_the_mandate_shows_the_license_as_one_plain_line():
    m = yaml.safe_load((settings.ROOT / "fieldkit" / "mandate" / "owner-wide.prereqs.yaml").read_text(encoding="utf-8"))
    e = next(x for x in machine.entries(m) if x["id"] == license.ENTRY)
    assert e["os"] == "windows" and e["admin"] is False and e["verify"] == "sysinternals_license"
    assert e["command"][-3:] == ["who", "license", "accept"] and e["undo_command"][-3:] == ["who", "license", "undo"]
    assert license.TERMS in e["what"] and "YOU ACCEPT" in e["what"]
    line = next(x for x in M.doors(m) if license.ENTRY in x)
    assert line.startswith("YOUR YES IS NEEDED FOR: the Sysinternals programs to work"), "what the yes is for comes first"
    assert "undo: fieldkit mandate prereqs undo sysinternals-license" in line
    for name in ("Handle", "ProcDump", "Autoruns", "Sysmon", "TCPView", "PsList", "RAMMap", "VMMap", "Coreinfo", "Procmon"):
        assert name in e["what"], name
    assert len(license.keys()) == 10, "who.yaml and the mandate line name the same ten programs (owner 2026-12-25, inbox 689)"
    assert license.unnamed(None, e["what"]) == [], "every program with a license is named in the line the person reads"


def test_the_renew_screen_shows_what_the_yes_adds_first():
    from fieldkit.mandate import upkeep
    old = ["push feat/*", "ends: 2027-01-01"]
    new = ["push feat/*", "YOUR YES IS NEEDED FOR: x. MACHINE PREREQUISITE sysinternals-license", "ends: 2027-02-09"]
    s = upkeep.door_screen(new, old)
    assert s[0] == "YOUR YES ADDS 1 NEW line(s). Read these first:" and s[1] == "  + " + new[1]
    assert s[3:] == ["  - push feat/*", "  - NEW " + new[1], "  - ends: 2027-02-09"], "every door still shown; a date is not new"
    assert upkeep.door_screen(new, None) == ["  - " + x for x in new], "only the date changes: nothing is called new"
    assert upkeep.door_screen(old, old) == ["  - " + x for x in old]


def test_a_line_without_needed_for_reads_as_before():
    m = {"machine_prerequisites": [{"id": "x", "os": "any", "admin": False, "what": "w", "cost": "c",
                                    "command": ["git", "--version"]}]}
    assert machine.door_lines(m)[0].startswith("MACHINE PREREQUISITE x (any, as you): w; COST: c")


def test_undo_of_a_python_line_runs_with_this_python():
    import sys
    seen = []

    class R:
        returncode = 0
    m = {"machine_prerequisites": [{"id": license.ENTRY, "admin": False, "command": ["git", "--version"],
                                    "undo_command": ["python3", "-m", "fieldkit", "who", "license", "undo"]}]}
    code, lines = machine.undo(m, license.ENTRY, run=lambda cmd, **kw: seen.append(cmd) or R())
    assert code == 0 and seen == [[sys.executable, "-m", "fieldkit", "who", "license", "undo"]], seen


# ---- who tools install: the programs themselves, under the mandate's other line ---------------------------------------
def _disk(monkeypatch, *have):
    """A disk as a set of program names. -> (find, the set)."""
    from fieldkit.who import fetch
    monkeypatch.setattr(license, "system", lambda: "win32")
    disk = set(have)
    return fetch, (lambda name, cfg=None: {"path": name} if name in disk else None), disk


WCFG = dict(CFG, winget={"sysinternals": "Microsoft.Sysinternals.Suite", "powertoys": "Microsoft.PowerToys"})


class _Done:
    returncode = 0


def test_install_without_the_mandate_line_starts_nothing(monkeypatch):
    fetch, find, _disk_ = _disk(monkeypatch, "handle")
    ran = []
    r = fetch.install(WCFG, mandate="", find=find, run=lambda *a, **k: ran.append(a), which=lambda n: n)
    assert r["status"] == "refused" and r["missing"] == ["autoruns"] and ran == []
    assert fetch.words(r)[-1].startswith("NEXT: fieldkit mandate renew")


def test_install_under_the_line_asks_winget_once_and_reads_the_disk_back(monkeypatch):
    fetch, find, disk = _disk(monkeypatch, "handle")
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        disk.add("autoruns")
        return _Done()
    r = fetch.install(WCFG, mandate="owner-wide", find=find, run=run, which=lambda n: n)
    assert r["status"] == "installed" and r["missing"] == [] and len(ran) == 1
    assert ran[0][:4] == ["winget", "install", "--id", "Microsoft.Sysinternals.Suite"], "Microsoft's package, by its id"
    again = fetch.install(WCFG, mandate="owner-wide", find=find, run=run, which=lambda n: n)
    assert again["status"] == "present" and len(ran) == 1, "everything is here: winget is not started again"


def test_an_install_that_left_nothing_on_the_disk_is_failed(monkeypatch):
    fetch, find, _disk_ = _disk(monkeypatch)
    r = fetch.install(WCFG, mandate="owner-wide", find=find, run=lambda *a, **k: _Done(), which=lambda n: n)
    assert r["status"] == "failed" and r["missing"] == ["handle", "autoruns"], "exit 0 with no program is not installed"

    def broken(*a, **k):
        raise OSError("no such program")
    r = fetch.install(WCFG, mandate="owner-wide", find=find, run=broken, which=lambda n: n)
    assert r["status"] == "failed" and "did not run" in r["why"]


def test_no_winget_is_said_and_nothing_is_tried(monkeypatch):
    fetch, find, _disk_ = _disk(monkeypatch)
    ran = []
    r = fetch.install(WCFG, mandate="owner-wide", find=find, run=lambda *a, **k: ran.append(a), which=lambda n: None)
    assert r["status"] == "no-winget" and ran == [] and fetch.DOWNLOAD in r["why"]


def test_nothing_is_installed_off_windows(monkeypatch):
    from fieldkit.who import fetch
    monkeypatch.setattr(license, "system", lambda: "linux")
    ran = []
    assert fetch.present(WCFG, lambda n, c=None: None) is True
    r = fetch.install(WCFG, mandate="owner-wide", find=lambda n, c=None: None, run=lambda *a, **k: ran.append(a))
    assert r["status"] == "not-this-platform" and ran == []


def test_the_tools_answer_names_the_step_for_each_missing_program():
    from fieldkit.who import answers
    cfg = answers.config()
    rows = [{"tool": "handle", "state": "missing"}, {"tool": "sysmon", "state": "license not accepted"},
            {"tool": "powertoys", "state": "missing"}, {"tool": "appcrashview", "state": "missing"}]
    nxt = answers.tools_next(rows, cfg, "win32")
    assert nxt[0].startswith("fieldkit who tools install") and "handle" in nxt[0] and "appcrashview" not in nxt[0]
    assert "Microsoft.PowerToys" in nxt[1] and nxt[2].startswith("fieldkit who license")
    assert answers.tools_next([{"tool": "appcrashview", "state": "missing"}], cfg, "win32") == [], \
        "a program no mandate line covers is not promised by the install"
    assert answers.tools_next(rows[:1], cfg, "linux") == []


def test_the_mandate_shows_the_install_as_its_own_plain_line_before_the_license():
    m = yaml.safe_load((settings.ROOT / "fieldkit" / "mandate" / "owner-wide.prereqs.yaml").read_text(encoding="utf-8"))
    ids = [x["id"] for x in machine.entries(m)]
    assert ids.index("sysinternals-installed") + 1 == ids.index("sysinternals-license"), "install, then the license"
    e = machine.entries(m)[ids.index("sysinternals-installed")]
    assert e["os"] == "windows" and e["admin"] is False and e["verify"] == "sysinternals_installed"
    assert e["command"][-3:] == ["who", "tools", "install"] and "Microsoft.Sysinternals.Suite" in e["what"]
    assert "Microsoft" in e["cost"] and "sees" in e["cost"], "who learns what is said"
    line = next(x for x in M.doors(m) if "sysinternals-installed" in x)
    assert line.startswith("YOUR YES IS NEEDED FOR: the Sysinternals programs to be on this computer")


def test_a_program_with_a_license_the_mandate_line_does_not_name_is_refused_at_the_push(tmp_path):
    """2026-12-25: five programs with a license joined who.yaml alone; CI said so after the push, three runs later."""
    assert license.gate(settings.ROOT) is None, "the shipped list and the shipped line name the same programs"
    line = "YOU ACCEPT the terms for Handle, Autoruns and Sysmon"
    more = {"tools": {**CFG["tools"], "sysmon": {"eula": r"Software\Sysinternals\System Monitor"},
                      "pslist": {"eula": r"Software\Sysinternals\PsList"}}}
    assert license.unnamed(more, line) == ["pslist"], "Sysmon is named by its who.yaml name; a program with no license is not asked"
    assert license.unnamed({"tools": {"tcpvcon": {"eula": r"Software\Sysinternals\TCPView"}}}, "for TCPView") == []
    for sub in ("fieldkit/who", "fieldkit/mandate"):
        (tmp_path / sub).mkdir(parents=True)
    (tmp_path / "fieldkit/who/who.yaml").write_text(yaml.safe_dump(more), encoding="utf-8")
    pre = {"machine_prerequisites": [{"id": license.ENTRY, "what": line}]}
    (tmp_path / "fieldkit/mandate/owner-wide.prereqs.yaml").write_text(yaml.safe_dump(pre), encoding="utf-8")
    said = license.gate(tmp_path)
    assert "pslist" in said and "sysmon" not in said and "does not name" in said
    (tmp_path / "fieldkit/mandate/owner-wide.prereqs.yaml").write_text(yaml.safe_dump({}), encoding="utf-8")
    assert "no line sysinternals-license" in license.gate(tmp_path)


def test_g19_302_a_license_the_mandate_names_passes_and_an_unnamed_one_is_refused(tmp_path):
    def root(what):
        (tmp_path / "fieldkit" / "who").mkdir(parents=True, exist_ok=True)
        (tmp_path / "fieldkit" / "mandate").mkdir(parents=True, exist_ok=True)
        (tmp_path / "fieldkit" / "who" / "who.yaml").write_text(
            "tools:\n  pslist:\n    eula: 'Software\\Sysinternals\\PsList'\n", encoding="utf-8")
        (tmp_path / "fieldkit" / "mandate" / "owner-wide.prereqs.yaml").write_text(
            f"machine_prerequisites:\n  - id: {license.ENTRY}\n    what: '{what}'\n", encoding="utf-8")
        return tmp_path
    assert license.gate(root("YOU ACCEPT terms for PsList")) is None, "named by the mandate line: no inbox item"
    found = license.gate(root("YOU ACCEPT terms for Handle"))
    assert found and "pslist" in found, "not named: refused as before"
