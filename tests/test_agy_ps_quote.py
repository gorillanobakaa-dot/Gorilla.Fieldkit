from fieldkit.antigravity import session_start as ss


def test_multiline_arg_is_one_powershell_element():
    q = ss._ps_quote("a\nb")
    assert q.startswith("(") and q.endswith(")")  # '+' must not escape the array comma


def test_single_line_arg_unchanged():
    assert ss._ps_quote("a b") == "'a b'"
