"""G19.464: no source prints `fieldkit net ack ID`; the command to type is `fieldkit zero ack ID --did WHAT`."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_no_printed_net_ack_line():
    out = subprocess.run(["git", "grep", "-nE", r"(fieldkit|fk) net ack", "--", "fieldkit"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    assert out.strip() == "", out
