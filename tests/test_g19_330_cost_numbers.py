from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "fieldkit" / "lifecycle"


def _line(name, start):
    for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(start):
            return line
    raise AssertionError(f"{name}: no line starting {start}")


def test_g19_330_every_cost_guard_number_has_a_source_line():
    for name, start in [("costguard.yaml", "max_tokens:"), ("costguard.yaml", "fallback_price_per_mtok:"),
                        ("costguard.yaml", "velocity_factor:"), ("models.yaml", "own_limit:"),
                        ("subslots.py", "JOB_USD ="), ("subslots.py", "RUNNING =")]:
        line = _line(name, start)
        prev = (ROOT / name).read_text(encoding="utf-8").split(line)[0].splitlines()[-1:]
        assert "not measured" in line or "owner order 2026-12-06" in "".join(prev), (name, start)
