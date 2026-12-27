"""fieldkit aiclean: map and clean the files of 83 AI tools (the clean-slate harness).

    aiclean map [--preview]    where every known AI tool keeps its files (--preview: the catalog, nothing scanned)
    aiclean menu               the cleaner menu: shows what each choice frees, asks YES
    aiclean slate              a clean slate for every AI tool (--only ID: one tool alone)
    aiclean tidy               caches and logs only
    aiclean leftovers          what uninstalled AI tools left behind
    aiclean uninstall          uninstall AI tools you pick, every trace
    aiclean order              the order of a clean start: map, harvest, clean, record (`order done harvest`)

Every cleaning verb takes --preview (show, move nothing), --only ID[,ID] and the options of the cleaner
(`fieldkit aiclean slate --help`). One tool alone: `fieldkit aiclean slate --only cursor --preview`.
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


def _clean(verb, rest):
    from . import cleaner, order
    real = verb != "menu" and not {"--preview", "-h", "--help"} & set(rest)
    if real and order.check("clean"):
        return 3
    code = cleaner.main(VERBS[verb] + rest)
    if real and verb == "slate" and not code:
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
    if verb not in VERBS:
        print("fieldkit aiclean: unknown verb %r; the verbs are map, %s. Nothing was changed." % (verb, ", ".join(VERBS)),
              file=sys.stderr)
        return 2
    return _clean(verb, rest)


if __name__ == "__main__":
    sys.exit(main())
