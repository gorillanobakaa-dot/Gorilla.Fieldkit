"""G19.277 (W93): a cooling wait follows the temperature: still falling means keep waiting, flat means "does not cool"."""
from fieldkit.core import calibrate


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _run(readings):
    clk = Clock()
    it = iter(readings)
    last = [readings[0]]

    def sensor():
        last[0] = next(it, last[0])
        return last[0]
    return calibrate.thermal(sensor, minutes=0, clock=clk, sleep=clk.sleep, load=lambda n: [], start_c=45.0), clk


def test_g19_277_a_falling_cpu_is_waited_for_and_a_flat_one_is_named():
    slow = [80.0 - 0.5 * i for i in range(80)]          # 80 -> 40.5 C, 10 s a step: 790 s, over COOL_MAX_S in total
    done, clk = _run(slow)
    assert clk.t > calibrate.COOL_MAX_S and "does not cool" not in done["verdict"] and done["idle_c"] <= 45.0
    flat, _ = _run([70.0] * 200)
    assert "does not cool" in flat["verdict"] and "70.0 C" in flat["verdict"] and flat["minutes_to_target"] is None
