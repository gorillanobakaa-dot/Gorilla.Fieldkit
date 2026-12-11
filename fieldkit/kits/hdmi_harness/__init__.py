"""HDMI Harness - diagnostics, tests, repair and auto-connect for HDMI TVs on Windows."""

import os

__version__ = "1.0.0"

# ROOT: the folder `python -m fieldkit.kits.hdmi_harness` runs from. HOME: where this computer's state lives.
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOME = os.environ.get("HDMI_HARNESS_HOME") or os.path.join(os.path.expanduser("~"), ".fieldkit", "hdmi-harness")
MODULE = "fieldkit.kits.hdmi_harness"
LOG_DIR = os.path.join(HOME, "logs")
REPORT_DIR = os.path.join(HOME, "reports")
STATE_DIR = os.path.join(HOME, "state")
CONFIG_PATH = os.path.join(HOME, "config.json")

for _d in (LOG_DIR, REPORT_DIR, STATE_DIR):
    os.makedirs(_d, exist_ok=True)
