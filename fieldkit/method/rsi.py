"""P170 (idea I-169): capture and learning are one harness, `rsi`, shown as a tree. No new tool: each name runs the
command that already exists, and every old name keeps working. The workflow is one page: docs/RSI.md."""
import sys

from .. import readable

#: name -> (the command it runs, what follows it when nothing is typed, one plain line)
NAMES = {
    "capture": (["capture"], ["status"], "record the scripts and commands an AI makes; clean slate first"),
    "mistakes": (["lessons"], ["rate"], "record a mistake, read the don't list, check no lesson is lost"),
    "share": (["lessons", "wire"], [], "which lessons each harness has taken from the others"),
    "repairs": (["keeper", "repairs"], [], "the repair jobs Fieldkit started by itself: why, proof, result, false alarms"),
    "floors": (["goals"], ["show"], "what was reached and must stay"),
}


def tree():
    lines = ["rsi - the harness that learns: record, distil, rule, check, share (docs/RSI.md)"]
    for name, (cmd, first, does) in NAMES.items():
        lines.append(f"  {name:9} {does}  (= fieldkit {' '.join(cmd)})")
    return "\n".join(lines + ["NEXT: fk rsi NAME"])


def command(args):
    """-> the existing command `rsi ARGS` stands for, or None when the first word is no name of the tree."""
    if args[0] not in NAMES:
        return None
    cmd, first, _ = NAMES[args[0]]
    return [*cmd, *(args[1:] or first)]


def main(args=None, run=None, prog="fieldkit rsi"):
    args = list(sys.argv[1:] if args is None else args)
    if args[:1] in (["-h"], ["--help"]):
        print(f"usage: {prog} [NAME ...]\n\n{tree()}")
        raise SystemExit(0)
    if not args or args[0] == "tree":
        print(tree())
        return 0
    cmd = command(args)
    if cmd is None:
        readable.err(f"rsi: no name '{args[0]}'; the names are {', '.join(NAMES)}.\nNEXT: fk rsi")
        return 2
    if run is None:
        from .. import cli
        run = cli.main
    return run(cmd)
