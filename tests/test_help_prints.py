"""G15.5 (history audit gap G4): `fieldkit VERB --help` prints for every top-level verb and the sub-parser it delegates to.

A lay user or a small model reads `--help` first; a help text that crashes (a bare `%` in a help string, a broken
formatter) or exits non-zero leaves them with a traceback instead of the next step."""
import argparse
import contextlib
import io

from fieldkit import cli
from fieldkit.core import cmdtree


def _verbs():
    """-> [(verb, parser)]: the verb's own parser, and the one its sub-main builds for `VERB --help` when it delegates."""
    top = cli.build_parser()
    sub = next(a for a in top._actions if a.dest == "cmd")
    out = []
    for name, sp in sorted(sub.choices.items()):
        out.append((name, sp))
        cap = None if sp.get_default("_external_parser") else cmdtree._capture([name, "--help"])
        if cap is not None and cap.prog != top.prog:
            out.append((name, cap))
    return out


def help_problems(verbs):
    """-> [(verb, problem)] for every parser whose help text cannot be printed."""
    bad = []
    for name, p in verbs:
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                p.print_help()
        except Exception as e:  # noqa: BLE001  any crash while formatting help is the finding
            bad.append((name, repr(e)))
    return bad


def test_every_verb_help_prints():
    verbs = _verbs()
    assert len(verbs) > 50
    assert help_problems(verbs) == []


def test_a_broken_help_text_is_caught():
    """The check can fail: an unknown %(name)s in a help string crashes argparse's formatter."""
    p = argparse.ArgumentParser(prog="broken")
    p.add_argument("--x", help="%(nope)s sure")
    assert [b[0] for b in help_problems([("broken", p)])] == ["broken"]
