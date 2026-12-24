"""G17.29 wave 2, the last readers: `metrics net-part`, `metrics tasks-part`, `refusals blocking` and `kpi sitrep` of the Rust program
(src/counters_w2d.rs) give the same answers as the old Python functions (metrics.net_part, metrics.tasks_part,
refusals.blocking_defect, kpi.saved_line), field by field, on a fixture made here (no owner data). The old readers stay.

Known, written difference: a stamp is read as UTC by the Rust program; the fixture stamps all carry a zone."""
import importlib.util
import json
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CRATE = ROOT / "rust" / "gorilla-audit"
POLICY = ROOT / "fieldkit" / "refusals_policy.yaml"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and subprocess.run([str(c), "help", "metrics"], capture_output=True, text=True).stdout.count("metrics net-part"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-2d verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args):
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout


def dt(s):
    return datetime.fromisoformat(s)


def window(a, b):
    return (datetime.fromisoformat(a), datetime.fromisoformat(b))


# ---------------------------------------------------------------- metrics.net_part

ENTRIES = [
    {"at": "2026-12-01T08:00:00+00:00", "kind": "open", "epoch": 60, "text": "Zero opened the net"},
    {"at": "2026-12-05T09:30:00.250000+00:00", "kind": "checkin", "from": "claude:aaaa1111@L15-WIN"},
    {"at": "2026-12-05T10:00:00Z", "kind": "checkin", "from": "claude:bbbb2222@VAIO-LNX"},
    {"at": "2026-12-05T10:05:00Z", "kind": "checkin", "from": "claude:aaaa1111@L15-WIN"},
    {"at": "2026-12-06T10:05:00Z", "kind": "checkin", "from": "no-machine-station"},
    {"at": "2026-12-10T12:00:00+02:00", "kind": "handover", "epoch": 61, "text": "H" * 130},
    {"at": "not a time", "kind": "open", "epoch": 99, "text": "skipped: no stamp"},
    {"kind": "open", "epoch": 98, "text": "skipped: none"},
    {"at": "2026-12-20T00:00:00+00:00", "kind": "note", "text": "inside, not a change"},
    {"at": "2026-12-30T00:00:00+00:00", "kind": "open", "epoch": 70, "text": "after the window"},
]
NETS = [{"net": "open", "epoch": 61, "zero": {"station": "claude:cccc3333@L15-WIN"}},
        {"net": "closed", "epoch": 5, "zero": {"station": "claude:cccc3333@L15-WIN"}},
        {"net": "open", "epoch": 7, "zero": {}}, {}]


def _net_same(tmp_path, since, until, net, entries):
    from fieldkit import metrics
    f, nf = tmp_path / "net.jsonl", tmp_path / "net.json"
    f.write_text("\n".join([json.dumps(e) for e in entries] + ["{torn line", "[1, 2]"]) + "\n", encoding="utf-8")
    nf.write_text(json.dumps(net), encoding="utf-8")
    old = metrics.net_part(*window(since, until), entries=list(enumerate(entries)), net=net)
    new = json.loads(rust("metrics", "net-part", "--entries", f, "--net", nf, "--since", since, "--until", until))
    assert set(old) == set(new) == {"first", "last", "epoch_now", "zero_now", "zero_changes", "stations", "machines"}
    for k in ("first", "last"):
        assert (dt(new[k]) if new[k] else None) == old[k], k
    for k in ("epoch_now", "zero_now", "zero_changes", "stations", "machines"):
        assert new[k] == old[k], k
    return new


@pytest.mark.parametrize("net", NETS)
def test_the_net_part_is_the_same_field_by_field(tmp_path, net):
    r = _net_same(tmp_path, "2026-12-01T00:00:00+00:00", "2026-12-25T00:00:00+00:00", net, ENTRIES)
    assert r["stations"] == 3 and r["machines"] == ["L15-WIN", "VAIO-LNX"] and len(r["zero_changes"]) == 2
    assert len(r["zero_changes"][1]["text"]) == 100


def test_the_net_part_of_a_narrow_window_and_of_an_empty_log_is_the_same(tmp_path):
    r = _net_same(tmp_path, "2026-12-05T10:00:00+00:00", "2026-12-05T10:05:00+00:00", NETS[0], ENTRIES)
    assert r["stations"] == 1 and r["zero_changes"] == []
    r = _net_same(tmp_path, "2026-12-01T00:00:00+00:00", "2026-12-25T00:00:00+00:00", NETS[0], [])
    assert r["first"] is None and r["last"] is None and r["stations"] == 0


# ---------------------------------------------------------------- metrics.tasks_part

LEDGER = {
    "T-1": {"at": "2026-12-02T08:00:00+00:00", "on": "here", "status": "done"},
    "T-2": {"at": "2026-12-03T08:00:00Z", "status": "failed"},
    "T-3": {"at": "2026-12-04T08:00:00+00:00", "on": "peer", "status": "done"},
    "T-4": {"at": "2026-12-05T08:00:00+00:00", "on": "VAIO", "status": "running"},
    "T-5": {"at": "2026-12-06T08:00:00+00:00", "on": "VAIO"},
    "T-6": {"at": "2026-11-20T08:00:00.5+00:00", "on": "here", "status": "done"},
    "T-7": {"on": "here", "status": "done"},
    "T-8": {"at": "2027-01-02T08:00:00+00:00", "on": "here", "status": "done"},
}


@pytest.mark.parametrize("since,until", [("2026-12-01T00:00:00+00:00", "2026-12-25T00:00:00+00:00"),
                                         ("2026-12-03T08:00:00+00:00", "2026-12-05T08:00:00+00:00"),
                                         ("2020-01-01T00:00:00+00:00", "2020-01-02T00:00:00+00:00")])
def test_the_tasks_part_is_the_same_field_by_field(tmp_path, since, until):
    from fieldkit import metrics
    f = tmp_path / "ledger.json"
    f.write_text(json.dumps(LEDGER), encoding="utf-8")
    old = metrics.tasks_part(*window(since, until), led=LEDGER)
    new = json.loads(rust("metrics", "tasks-part", "--ledger", f, "--since", since, "--until", until))
    assert new["total"] == old["total"] and new["by_device"] == old["by_device"] and new["by_status"] == old["by_status"]
    assert list(new["by_device"]) == list(old["by_device"])
    assert (dt(new["first"]) if new["first"] else None) == old["first"]


# ---------------------------------------------------------------- refusals.blocking_defect

def _defect(key, jobs, last="a refusal", status="open", blocks=True):
    return {"key": key, "tool": "Bash", "status": status, "readonly": True, "blocks": blocks, "jobs": jobs, "machines": ["L15-WIN"],
            "count": 2, "opened": "2026-12-15T10:00:00", "closed": None, "test": "", "last": last}


def _row(key, job, command):
    return {"t": "2026-12-15T10:00:00", "key": key, "job": job, "command": command, "text": "refused", "machine": "L15-WIN"}


@pytest.fixture
def state(tmp_path):
    root = tmp_path / "root"
    st = root / "state"
    st.mkdir(parents=True)
    defects = {
        "Bash: git log": _defect("Bash: git log", ["T-A"]),
        "Bash: closed": _defect("Bash: closed", ["T-B"], status="closed"),
        "Bash: no blocks": _defect("Bash: no blocks", ["T-C"], blocks=False),
        "Bash: a stop": _defect("Bash: a stop", ["T-D"], last="SESSION ROTATION at 151k"),
        "Bash: wrote": _defect("Bash: wrote", ["T-E"]),
        "Bash: old": _defect("Bash: old", ["T-F"]),
        "Bash: other job": _defect("Bash: other job", ["T-G", "T-H"]),
    }
    (st / "refusal-defects.json").write_text(json.dumps(defects), encoding="utf-8")
    rows = [_row("Bash: git log", "T-A", "git log --oneline && ls"), _row("Bash: closed", "T-B", "ls"),
            _row("Bash: no blocks", "T-C", "ls"), _row("Bash: a stop", "T-D", "ls"),
            _row("Bash: wrote", "T-E", "git log > out.txt"), _row("Bash: wrote", "T-E", "echo `x`"),
            _row("Bash: other job", "T-X", "ls"), _row("Bash: other job", "T-H", "fieldkit ship status; ls"),
            _row("Bash: old", "T-F", "fieldkit ship status 2>&1")]
    (st / "refusals.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\ntorn\n", encoding="utf-8")
    tasks = {"T-A": {"hash": "h-a"}, "T-B": {"hash": "h-b"}, "T-C": {"hash": "h-c"}, "T-D": {"hash": "h-d"}, "T-E": {"hash": "h-e"},
             "T-F": {"hash": "h-f"}, "T-G": {"hash": "h-g"}, "T-H": {"hash": "h-g"}}
    (tmp_path / "tasks.json").write_text(json.dumps(tasks), encoding="utf-8")
    return root, st, tasks, tmp_path / "tasks.json"


@pytest.mark.parametrize("h", ["h-a", "h-b", "h-c", "h-d", "h-e", "h-f", "h-g", "h-none"])
def test_the_blocking_defect_is_the_same_for_every_branch(state, h):
    from fieldkit import refusals
    root, st, tasks, tf = state
    old = refusals.blocking_defect(h, tasks, root=root)
    new = json.loads(rust("refusals", "blocking", "--hash", h, "--tasks", tf, "--state", st, "--policy", POLICY))
    assert new == old


def test_the_blocking_answers_are_what_the_fixture_means(state):
    root, st, tasks, tf = state
    got = {h: json.loads(rust("refusals", "blocking", "--hash", h, "--tasks", tf, "--state", st, "--policy", POLICY))
           for h in ("h-a", "h-b", "h-c", "h-d", "h-e", "h-f", "h-g")}
    assert got["h-a"]["key"] == "Bash: git log"
    assert got["h-b"] is None and got["h-c"] is None and got["h-d"] is None and got["h-e"] is None


def test_every_readonly_pattern_reads_the_commands_like_python():
    """The matcher behind it: the same answer as is_readonly for a list of commands, plain and written."""
    from fieldkit import refusals
    cmds = ["git log", "git log; fieldkit ship status", "echo x >> F", "cat >> F <<EOF", "ls 2>&1", "ls 2>/dev/null", "ls > /dev/null",
            "fieldkit sync --apply", "fieldkit sync", "fieldkit refusals list", "gh pr view 5", "gh pr merge 5", "grep -r x . | wc -l",
            "ls && git status", "tee x", "echo $(date)", "", "FIELDKIT TOOLS", "git  diff   --stat", "echo a>b", "cat x|tee y"]
    for c in cmds:
        with tempfile.TemporaryDirectory() as d:
            st = Path(d) / "state"
            st.mkdir()
            (st / "refusal-defects.json").write_text(json.dumps({"k": _defect("k", ["J"])}), encoding="utf-8")
            (st / "refusals.jsonl").write_text(json.dumps(_row("k", "J", c)) + "\n", encoding="utf-8")
            tf = Path(d) / "t.json"
            tf.write_text(json.dumps({"J": {"hash": "h"}}), encoding="utf-8")
            old = refusals.blocking_defect("h", {"J": {"hash": "h"}}, root=Path(d))
            new = json.loads(rust("refusals", "blocking", "--hash", "h", "--tasks", tf, "--state", st, "--policy", POLICY))
            assert new == old, c


# ---------------------------------------------------------------- kpi.saved_line

def _kpi(**more):
    res = {"at": 1_800_000_000.0, "goal": 2000, "limit": 34, "busy": 12, "merged_today": 40, "main_red_min": 0, "top_blocker": "none", "kpis": []}
    res.update(more)
    return res


TRAFFIC = {"at": 1_799_000_000.0, "days": {"2027-01-14": {"views": 10, "uniques": 4, "clones": 2}, "2027-01-15": {"views": 5, "uniques": 3, "clones": 1},
                                           "2026-12-01": {"views": 99, "uniques": 9, "clones": 9}},
           "stars": {"2027-01-01": 10, "2027-01-14": 12, "2026-12-01": 7}, "referrers": [{"site": "news.example.org"}]}


@pytest.mark.parametrize("name,res,traffic,age", [
    ("plain", _kpi(), None, 0),
    ("old pass", _kpi(), None, 90 * 60),
    ("short blocker", _kpi(top_blocker="ci-red: main is red"), None, 0),
    ("long blocker", _kpi(top_blocker="ci-queue: " + " ".join(f"word{i}" for i in range(40))), None, 45 * 60),
    ("unknown numbers", _kpi(merged_today=None, busy=None, main_red_min=None), None, 0),
    ("traffic", _kpi(), TRAFFIC, 0),
    ("old traffic", _kpi(), dict(TRAFFIC, at=1_800_000_000.0 - 3 * 86400), 10),
    ("traffic with stars only", _kpi(), {"at": 1_800_000_000.0, "stars": {"2027-01-14": 3}}, 0),
    ("traffic with nothing", _kpi(), {"at": 1_800_000_000.0}, 0),
])
def test_the_sitrep_line_is_the_same(tmp_path, monkeypatch, name, res, traffic, age):
    from fieldkit.github import kpi
    kd, td = tmp_path / "kpi", tmp_path / "traffic"
    kd.mkdir()
    td.mkdir()
    (kd / "kpi.json").write_text(json.dumps(res), encoding="utf-8")
    if traffic is not None:
        (td / "days.json").write_text(json.dumps(traffic), encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_KPI_DIR", str(kd))
    monkeypatch.setenv("FIELDKIT_TRAFFIC_DIR", str(td))
    now = res["at"] + age
    old = kpi.saved_line(now)
    new = rust("kpi", "sitrep", "--state", kd, "--traffic-dir", td, "--now", repr(now)).rstrip("\n")
    assert new == old, name
    assert old.startswith("KPI: ")


def test_no_saved_pass_gives_no_line_and_says_why(tmp_path, monkeypatch):
    from fieldkit.github import kpi
    monkeypatch.setenv("FIELDKIT_KPI_DIR", str(tmp_path))
    assert kpi.saved_line(time.time()) == ""
    r = subprocess.run([str(EXE), "kpi", "sitrep", "--state", str(tmp_path)], capture_output=True, text=True, encoding="utf-8")
    assert (r.returncode, r.stdout.strip()) == (1, "") and "fk kpi --compute" in r.stderr
