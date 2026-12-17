"""The weaken gate (fieldkit/method/weaken.py): a branch may not quietly weaken the tests that judge it."""
from fieldkit.method import weaken

HEAD = "diff --git a/tests/test_x.py b/tests/test_x.py\n--- a/tests/test_x.py\n+++ b/tests/test_x.py\n"


def test_a_removed_assert_is_a_finding():
    diff = HEAD + "@@ -3,2 +3,1 @@\n     x = f()\n-    assert x == 1\n"
    found = weaken.finding(diff)
    assert found and "1 assert(s) removed" in found and "tests/test_x.py" in found


def test_a_removed_test_function_is_a_finding():
    diff = HEAD + "@@ -1,3 +0,0 @@\n-def test_old():\n-    x = 1\n"
    assert "1 test function(s) removed" in (weaken.finding(diff) or "")


def test_an_added_skip_or_xfail_or_deselect_is_a_finding():
    for line in ("+@pytest.mark.skip(reason='later')", "+@pytest.mark.xfail", "+    pytest.skip('flaky')",
                 "+addopts = --deselect tests/test_x.py::test_a"):
        assert "marker(s) added" in (weaken.finding(HEAD + "@@ -1 +1 @@\n" + line + "\n") or ""), line


def test_a_new_test_with_its_own_skip_and_a_platform_skip_pass():
    new = HEAD + "@@ -0,0 +1,3 @@\n+def test_new():\n+    pytest.skip('no LibreOffice here')\n+    assert 1\n"
    assert weaken.finding(new) is None
    marker = "+" + "@pytest.mark.skipif(sys.platform != 'win32', reason='Windows only')"
    plat = HEAD + "@@ -1 +1,2 @@\n" + marker + "\n"
    assert weaken.finding(plat) is None


def test_a_moved_test_nets_to_zero():
    other = "diff --git a/tests/test_y.py b/tests/test_y.py\n--- a/tests/test_y.py\n+++ b/tests/test_y.py\n"
    diff = (HEAD + "@@ -1,2 +0,0 @@\n-def test_a():\n-    assert 1\n"
            + other + "@@ -0,0 +1,2 @@\n+def test_a():\n+    assert 1\n")
    assert weaken.finding(diff) is None


def test_a_changed_assert_and_new_tests_pass():
    diff = HEAD + "@@ -1 +1,3 @@\n-    assert x == 1\n+    assert x == 2\n+def test_new():\n+    assert y\n"
    assert weaken.finding(diff) is None


def test_code_outside_test_paths_does_not_count():
    diff = ("diff --git a/fieldkit/x.py b/fieldkit/x.py\n--- a/fieldkit/x.py\n+++ b/fieldkit/x.py\n"
            "@@ -1 +0,0 @@\n-    assert ready\n")
    assert weaken.finding(diff) is None


def test_a_stated_reason_lets_it_pass_and_only_then():
    diff = HEAD + "@@ -1 +0,0 @@\n-    assert x == 1\n"
    assert weaken.finding(diff, ["fix: drop old check"]) is not None
    assert weaken.finding(diff, ["fix: drop old check\n\nWeakens-tests: replaced by test_y.py::test_z"]) is None
    assert weaken.reason(["x\nWeakens-tests: obsolete API"]) == "obsolete API"


def test_the_gate_is_in_the_preflight_data():
    from fieldkit.method import shippreflight
    gate = next(g for g in shippreflight.load() if g["id"] == "weaken")
    assert gate["fn"] == "fieldkit.method.weaken:gate"
    assert shippreflight.wakes(gate, ["tests/sub/test_q.py"]) and not shippreflight.wakes(gate, ["docs/x.md"])
