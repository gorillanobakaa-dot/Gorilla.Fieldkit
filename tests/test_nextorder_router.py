"""Unhobbling item 9: the router never refuses the next-order command the Stop hook orders.

The installed copy's command tree can be older than the code that prints the order, so the order is printed in the
module form, which every copy runs, and both forms pass the router of this checkout."""
import inspect
import re

from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import nextorder

VERB = "fieldkit " + "next-order"


def test_the_router_knows_next_order_in_both_forms():
    for cmd in (f"{VERB} release row:G0.2 --why done elsewhere", f"python -m {VERB} leases",
                "python -m fieldkit.lifecycle.nextorder release row:G0.2 --why done elsewhere"):
        assert toolrouter.route(cmd) is None, (cmd, toolrouter.route(cmd))


def test_the_order_names_the_module_form():
    src = re.sub(r'"\s*f?"', "", inspect.getsource(nextorder))                     # join split string literals
    assert src.count("python -m fieldkit.lifecycle.nextorder release") >= 2      # the order and the NEXT hint
