"""fieldkit audit (fk audit): every audit behind one command (I-43). The old command names keep working.

    fk audit requests --days N    what the owner asked, against git, origin and pull requests (no model)
    fk audit ci                   what CI really ran (was: fieldkit ciaudit)
    fk audit claims               the public patch set's claims against the tree (was: build-harness claims)
    fk audit supervisor           the build supervisor, from its evidence (was: build-harness audit)
    fk audit slate                the scratch folders, read-only (was: capture audit)
    fk audit tokens               what a session's tokens went on (was: token-audit)
    fk audit loss TASK            how many lines of the owner's old patches are in a ported tree (was: build-harness loss-audit)
    fk audit relapse FILE         which failures came back after a promise to repair them (short: fk relapse)
    fk audit git|read|verdict|remote|convert|sessions|...   gorilla-audit, the Rust engine (fk audit --help)
"""
import sys

#: subcommand -> the fieldkit command it runs. DATA: a new audit is one line here.
ROUTES = {
    "ci": ["ci", "audit"],
    "claims": ["build-harness", "claims"],
    "supervisor": ["build-harness", "audit"],
    "slate": ["capture", "audit"],
    "tokens": ["cost", "audit"],
    "loss": ["build-harness", "loss-audit"],
}


def main(args):
    args = list(args)
    if args[:1] == ["requests"]:
        from .audit_requests import main as requests
        return requests(args[1:])
    if args and args[0] in ROUTES:
        from .cli import main as fieldkit
        return fieldkit(ROUTES[args[0]] + args[1:])
    from .desk import audit
    if args[:1] in ([], ["-h"], ["--help"], ["help"]):
        print(__doc__.rstrip(), flush=True)
        print(flush=True)
        audit.main(args)                       # gorilla-audit's own list, when it is built here
        return 0
    return audit.main(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
