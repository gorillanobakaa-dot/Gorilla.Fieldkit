from fieldkit.lifecycle import slotfill


def test_g19_518_idle_line_names_a_full_processor():
    m = {"free_gb": 30, "ram_gb": 64, "cpu": 97, "klass": "modern"}
    par = {"use_percent": {"modern": 80}}
    out = slotfill.full_machine_note(lambda: (m, par))
    assert "97 % in use" in out
    assert slotfill.full_machine_note(lambda: (dict(m, cpu=10), par)) == ""
