"""fieldkit models bench plan|run refuses a CPU without AVX2 with a plain reason. No LM Studio, no model."""
from fieldkit.lifecycle import lmbench
from fieldkit.lifecycle.lmbench import cpu

NO_AVX2 = "processor\t: 0\nflags\t\t: fpu vme sse sse2 ssse3 sse4_1 sse4_2 avx\nprocessor\t: 1\nflags\t\t: fpu sse avx\n"
AVX2 = "processor\t: 0\nflags\t\t: fpu sse avx avx2 fma\n"


def test_cpuinfo_without_avx2_is_false():
    assert cpu.flags_say_avx2(NO_AVX2) is False


def test_cpuinfo_with_avx2_is_true():
    assert cpu.flags_say_avx2(AVX2) is True


def test_avx_alone_is_not_avx2():
    assert cpu.flags_say_avx2("flags\t: avx avx512f\n") is False


def test_cpuinfo_without_flags_is_unknown():
    assert cpu.flags_say_avx2("model name\t: something\n") is None


def test_only_a_definite_no_refuses():
    assert cpu.refusal(False) == cpu.REASON
    assert cpu.refusal(True) is None
    assert "not-this-platform" in cpu.REASON and "AVX2" in cpu.REASON


def test_arm_is_not_x86():
    assert cpu.x86("arm64") is False and cpu.x86("aarch64") is False
    assert cpu.x86("AMD64") is True and cpu.x86("x86_64") is True


def test_plan_refused_without_avx2(monkeypatch, capsys):
    monkeypatch.setattr(cpu, "avx2", lambda: False)
    assert lmbench.bench(["plan"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("not-this-platform: this CPU has no AVX2")
    assert "NEXT:" in out


def test_run_refused_without_avx2(monkeypatch, capsys):
    monkeypatch.setattr(cpu, "avx2", lambda: False)
    assert lmbench.bench(["run", "--model", "x"]) == 1
    assert "no AVX2" in capsys.readouterr().out


def test_help_still_shown_without_avx2(monkeypatch, capsys):
    monkeypatch.setattr(cpu, "avx2", lambda: False)
    assert lmbench.bench(["--help"]) == 0
    assert "usage:" in capsys.readouterr().out
