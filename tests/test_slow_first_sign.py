"""G18.45: a test that starts a program and waits a fixed short number of seconds for its first sign fails on a loaded
Windows CI machine (2026-12-22: run 51171872160 lost 25 minutes to two such waits).

Rule: a test waits for the sign itself (a file, a line, a port), or the wait is one of the named ALLOWANCES below, counted
per file. A new short fixed wait (timeout or wait of 10 seconds or less) makes this test fail: either wait for the sign,
or raise that file's count here in the same change, with the reason.

The first stage (this PR) lists them and stops new ones. Repairing each listed wait is the rest of the row.
"""
import ast
from pathlib import Path

SHORT = 10

# file -> how many short fixed waits it may keep. Owner-visible repairs: wait for the sign itself, then lower the count.
ALLOWANCES = {
    "test_agent_security.py": 2, "test_appcapture.py": 1, "test_buildh_capture.py": 1, "test_buildh_doors.py": 1,
    "test_buildh_probe_posix.py": 1, "test_contain_limit.py": 1,     # the limit is what they test: time without a sign of work
    "test_buildh_probe_servers.py": 3, "test_contain_reap.py": 1, "test_core.py": 1, "test_cut_texts.py": 1,
    "test_evidence.py": 1, "test_g15_46_roadblocks.py": 1,
    "test_ghpace.py": 3,     # no program starts (subprocess.run is replaced): 5 and twice 0.3 are the callers' own limits the hold must respect
    "test_goal_peer.py": 3,
    "test_heldfile.py": 1, "test_hog.py": 1, "test_hog_flash.py": 1, "test_leakgate_actions.py": 3,
    "test_leakgate_actions_run.py": 3, "test_leakgate_early_hints.py": 1, "test_leakgate_sensors_tree.py": 4,
    "test_linkcheck.py": 2, "test_liveness.py": 3, "test_long_horizon.py": 3, "test_lowprio_heat.py": 1,
    "test_many.py": 1, "test_methods.py": 2, "test_once.py": 1, "test_peers.py": 1, "test_peers_link.py": 3,
    "test_peers_link_heal.py": 2, "test_proc_idle.py": 3, "test_proc_security.py": 1,
    "test_rental_inventory_photos.py": 2, "test_roles.py": 2, "test_rotate.py": 1, "test_skills.py": 1,
    "test_slow_lifecycle.py": 1, "test_status_find.py": 1, "test_task_stop.py": 1,
    "test_tests_no_real_cable.py": 1, "test_web_fetch.py": 6, "test_wifi_channelsurvey.py": 1,
}


def short_waits(src):
    """Pure: the line numbers of short fixed waits in a test file's source."""
    out = []
    for n in ast.walk(ast.parse(src)):
        if not isinstance(n, ast.Call):
            continue
        for kw in n.keywords:
            if kw.arg == "timeout" and _short(kw.value):
                out.append(n.lineno)
        f = n.func
        if isinstance(f, ast.Attribute) and f.attr == "wait" and n.args and _short(n.args[0]):
            out.append(n.lineno)
        if isinstance(f, ast.Name) and f.id == "_wait_file" and len(n.args) > 1 and _short(n.args[1]):
            out.append(n.lineno)
    return out


def _short(node):
    return (isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool) and node.value <= SHORT)


def test_the_detector_sees_a_short_fixed_wait_and_not_a_long_one():
    assert short_waits("import subprocess\np.wait(5)\n") == [2]
    assert short_waits("f(x, timeout=3)\n") == [1]
    assert short_waits("p.wait(60)\nf(timeout=30)\n") == []


def test_no_test_file_has_more_short_fixed_waits_than_allowed():
    here = Path(__file__).parent
    over = {}
    for f in sorted(here.glob("test_*.py")):
        if f.name == Path(__file__).name:
            continue
        n = len(short_waits(f.read_text(encoding="utf-8", errors="replace")))
        if n > ALLOWANCES.get(f.name, 0):
            over[f.name] = (n, ALLOWANCES.get(f.name, 0))
    assert not over, f"short fixed waits over the allowance (file: (found, allowed)): {over}"
