"""G11.45 memory design-for-extreme-scale: the text scanners that run on every turn grow no faster than n log n."""
from fieldkit import sitrep
from fieldkit.core import scalecurve
from fieldkit.method import honesty

ROWS = {"zero": set(), "plan": set(), "board": ""}


def _report(n):
    return "\n".join(f"Line {i}: the colour of the thing is checked `x{i}` and passed" for i in range(n)) + "\n"


def test_the_honesty_scan_grows_no_faster_than_n_log_n():
    scalecurve.assert_scales(lambda t: honesty.check(t, "", offline=True, rows=ROWS), _report, (500, 2000, 8000))


def test_the_spelling_scan_grows_no_faster_than_n_log_n():
    scalecurve.assert_scales(lambda t: sitrep.us_spelling_problems(t, {"colour": "color"}), _report, (2000, 8000, 32000))


def test_the_curve_check_catches_a_quadratic_scanner():
    """The check must be able to fail: a scanner comparing every line with every line is refused."""
    def quadratic(lines):
        return sum(1 for a in lines for b in lines if a == b)
    pts = scalecurve.curve(quadratic, lambda n: [str(i) for i in range(n)], (500, 2000, 8000), repeats=3)
    assert not scalecurve.grows_no_faster_than_n_log_n(pts)
