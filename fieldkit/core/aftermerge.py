"""What hooks/post-merge does after a pull, a merge or a branch switch, as ONE program.

    python -m fieldkit.core.aftermerge

First the generated files (fieldkit/core/generated.py), then the bytecode of what changed (fieldkit/compileonce.py), so no
tool compiles at its start. 2026-12-30: the hook started six programs for this (git twice, dirname, a Python that only
tried the import, one Python for each step); on two slow cores and a 5,400 rpm disk each start is a second of its own.
It never fails the git command: a step that breaks is said in one line, and the next one still runs.
"""
import contextlib
import io
import os
import sys

LATER = "FIELDKIT_COMPILE_LATER"      # G18.107: the caller that made this work folder compiles it itself, detached


def _generate():
    from . import generated
    return generated.main(["build"])


def _compile():
    from .. import compileonce
    return compileonce.main(["build", "--root", "."])


def main(steps=None):
    steps = steps or [(_generate, "generated files not built (run: fk gen)")] + (
        [] if os.environ.get(LATER) else [(_compile, "compileonce failed (run: fieldkit compileonce build)")])
    for step, broke in steps:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                bad = step()
        except (Exception, SystemExit):  # noqa: BLE001 - said below; the git command goes on
            bad = 1
        if bad:
            print(f"post-merge: {broke}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
