"""fieldkit aiclean: map and clean the files of 83 AI tools (the clean-slate harness).

    aiclean map [--preview]    where every known AI tool keeps its files (--preview: the catalog, nothing scanned)
    aiclean menu               the cleaner menu: shows what each choice frees, asks YES
    aiclean slate              a clean slate for every AI tool (--only ID: one tool alone)
    aiclean compare ORIG COPY  two CLEAN-PREVIEW files, tool by tool, reads only (--only ID)
    aiclean tidy               caches and logs only
    aiclean leftovers          what uninstalled AI tools left behind
    aiclean uninstall          uninstall AI tools you pick, every trace
    aiclean order              the order of a clean start: map, harvest, clean, record (`order done harvest`)
                               orders only the slate of EVERY tool before a lesson; one tool alone is never refused

Every cleaning verb takes --preview (show, move nothing), --only ID[,ID] and the options of the cleaner
(`fieldkit aiclean slate --help`). One tool alone: `fieldkit aiclean slate --only cursor --preview`.

Proof that a clean took what its preview named (reads only): `fieldkit aiclean proof record` before the clean,
`fieldkit aiclean proof check` after it.
"""
import sys

VERBS = {"menu": [], "slate": ["--do", "slate"], "tidy": ["--do", "tidy"], "leftovers": ["--do", "leftovers"],
         "uninstall": ["--do", "uninstall"]}


def _map(rest):
    from . import mapper
    if "--preview" in rest:                       # the catalog only: reads no folder, writes nothing
        return mapper.main(["--list"] + [x for x in rest if x != "--preview"])
    from . import order
    code = mapper.main(rest)
    if not code and not {"-h", "--help", "--list"} & set(rest):
        order.mark("map")
    return code


FREE = ("--only", "--preview", "-h", "--help")    # with one of these a slate is not the ordered one


def _whole(verb, rest):
    """Only the clean slate of EVERY tool is ordered. One tool alone, tidy, leftovers, uninstall and the menu
    are a person's everyday cleaning: never refused (owner 2026-12-26: a person can clean one tool alone)."""
    return verb == "slate" and not any(x.split("=")[0] in FREE for x in rest)


def _clean(verb, rest):
    from . import cleaner, order
    whole = _whole(verb, rest)
    if whole and order.check("clean"):
        return 3
    code = cleaner.main(VERBS[verb] + rest)
    if whole and not code:
        order.mark("clean")
    return code


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    verb, rest = argv[0], argv[1:]
    if verb == "order":
        from . import order
        return order.cmd(rest)
    if verb == "map":
        return _map(rest)
    if verb == "proof":
        from . import proof
        return proof.cmd(rest)
    if verb == "compare":
        from . import compare
        return compare.main(rest)
    if verb not in VERBS:
        print("fieldkit aiclean: unknown verb %r; the verbs are map, order, proof, compare, %s. Nothing was changed."
              % (verb, ", ".join(VERBS)),
              file=sys.stderr)
        return 2
    return _clean(verb, rest)


if __name__ == "__main__":
    sys.exit(main())
