from fieldkit.antigravity import session_start as ss


def test_multiline_arg_is_one_powershell_element():
    q = ss._ps_quote("a\nb")
    assert q.startswith("(") and q.endswith(")")  # '+' must not escape the array comma


def test_single_line_arg_unchanged():
    assert ss._ps_quote("a b") == "'a b'"


def test_f2_heavy_chain_keeps_cd_and_wraps_only_heavy_part():
    from fieldkit.autopilot import say
    assert say.heavy_command("cd X; cargo check 2>&1") == f"cd X; {say.FK} guard -- cargo check"
    assert say.heavy_command("cargo build") == f"{say.FK} guard -- cargo build"
    assert say.heavy_command("cargo build | tee x") is None
