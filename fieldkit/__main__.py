import os
import sys


def plain_crash(error):
    """A program fault a person meets through `fk`: four plain lines, and the technical text kept in a file. A program
    or a developer (no FIELDKIT_PLAIN_USAGE) still gets the whole traceback, unchanged."""
    import traceback

    from .core.liveness import state_dir
    from .ui.message import say
    text = "".join(traceback.format_exception(error))
    kept = "It could not be written to a file"
    try:
        path = state_dir() / "last-crash.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        kept = f"The technical text is in {path}"
    except OSError:
        print(text, file=sys.stderr)
    stays = "What it had already done stays done"
    if "not a git repository" in text + str(getattr(error, "stderr", "")):
        return say("This command works inside a project folder", "The folder you are in is not a project kept with git",
                   stays, "Type  cd  and the project's folder, then the same command again")
    if isinstance(error, EOFError):
        return say("The command asked a question and got no answer", "There was no keyboard to answer from", stays,
                   "Type the same command in a terminal window")
    return say("The command stopped because of a fault in Fieldkit", f"This is not your mistake. {kept}", stays,
               "Type  fk bug.report  to report it")


def start():
    from . import standing
    code = standing.run(sys.argv[1:])                  # a program that stands all day loads its own module only
    if code is not None:
        return code
    from .cli import main
    return main()


def run():
    if not os.environ.get("FIELDKIT_PLAIN_USAGE") and sys.stderr is not None:      # no output (a timer): keep the fault
        return start()
    try:
        return start()
    except Exception as e:  # noqa: BLE001 - every fault is told in plain words and kept in full in the file
        print(plain_crash(e), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(run())
