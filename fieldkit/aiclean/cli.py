"""fieldkit aiclean: map and clean the files of 83 AI tools (the clean-slate harness).

    aiclean map [--preview]    where every known AI tool keeps its files (--preview: the catalog, nothing scanned)
    aiclean menu               the cleaner menu: shows what each choice frees, asks YES
    aiclean slate              a clean slate for every AI tool (--only ID: one tool alone)
    aiclean tidy               caches and logs only
    aiclean leftovers          what uninstalled AI tools left behind
    aiclean uninstall          uninstall AI tools you pick, every trace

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
    return mapper.main(rest)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    verb, rest = argv[0], argv[1:]
    if verb == "map":
        return _map(rest)
    if verb == "proof":
        from . import proof
        return proof.cmd(rest)
    if verb not in VERBS:
        print("fieldkit aiclean: unknown verb %r; the verbs are map, %s. Nothing was changed." % (verb, ", ".join(VERBS)),
              file=sys.stderr)
        return 2
    from . import cleaner
    return cleaner.main(VERBS[verb] + rest)


if __name__ == "__main__":
    sys.exit(main())
