"""fieldkit flow VERB: run a workflow (data) with checkpoints and resume; fit the plan to this machine; prove the speed.

  fieldkit flow list                          the workflows
  fieldkit flow run NAME [--out DIR] [--project DIR] [--again] [--set k=v]
  fieldkit flow plan                          readers, block size, RAM ceiling for this machine
  fieldkit flow bench [--mb 50,100,200]       synthetic-log scaling curve (time, MB/s, RAM peak)
  fieldkit flow report --out DIR              CSV, Markdown and JSON of a run
Exit codes: 0 fine, 1 error, 2 bad usage, 3 a step failed. The last line is NEXT:.
"""
import json
import sys
from fieldkit.readable import err as _readable_err
from pathlib import Path


def _flag(args, name, default=None):
    if name in args:
        i = args.index(name)
        v = args[i + 1] if i + 1 < len(args) else default
        del args[i:i + 2]
        return v
    return default


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help") or "-h" in args or "--help" in args:
        print(__doc__.strip())
        print("NEXT: fk flow list")
        return 0
    verb, args = args[0], args[1:]
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    from . import runner
    if verb == "list":
        for n in runner.workflow_names():
            print(f"  {n:<14} {runner.load_workflow(n).get('title', '')}")
        print("NEXT: fk flow run audit-week")
        return 0
    if verb == "plan":
        from . import plan
        p = plan.fit()
        print(json.dumps(p) if as_json else "\n".join(f"  {k}: {v}" for k, v in p.items()))
        print("NEXT: fk flow bench")
        return 0
    if verb == "bench":
        from . import bench
        sizes = [int(x) for x in (_flag(args, "--mb", "50,100,200")).split(",")]
        folder = _flag(args, "--dir")
        fit, room = bench.largest_that_fits(Path(folder or "."), max(sizes))
        if fit < max(sizes):
            sizes = [s for s in sizes if s <= fit] or [fit]
            print(f"free disk {room} MB: the largest size that fits is {fit} MB; running {sizes}")
        rows = bench.curve(sizes, folder)
        for r in rows:
            print(f"  {r['mb']:>7} MB  {r['seconds']:>8} s  {r['mbs']:>6} MB/s  RAM peak {r['peak_mb']} MB")
        ok = bench.is_flat_and_linear(rows) if len(rows) > 1 else True
        print(f"linear and flat RAM: {ok}")
        print("NEXT: fk flow plan")
        return 0 if ok else 3
    if verb == "report":
        from . import report
        out = _flag(args, "--out")
        if not out:
            print("fieldkit flow report: --out DIR is needed", file=sys.stderr)
            return 2
        for p in report.write(out):
            print(p)
        print(f"NEXT: read {Path(out) / 'report.md'}")
        return 0
    if verb == "run":
        out, project = _flag(args, "--out"), _flag(args, "--project", ".")
        again = "--again" in args
        args = [a for a in args if a != "--again"]
        sets = {}
        while "--set" in args:
            k, _, v = (_flag(args, "--set") or "").partition("=")
            sets[k] = v
        if not args:
            print("fieldkit flow run: name a workflow (fk flow list)", file=sys.stderr)
            return 2
        try:
            wf = runner.load_workflow(args[0])
        except (FileNotFoundError, ValueError) as e:
            print(f"fieldkit flow: {e}", file=sys.stderr)
            return 1
        out = out or str(Path(project).resolve() / "state" / "flow" / wf["name"])
        rc, nxt = runner.Run(wf, out, project, sets, again).run()
        print(nxt)
        return rc
    _readable_err(f"fieldkit flow: unknown verb {verb!r}\nNEXT: fk flow")
    return 2


if __name__ == "__main__":
    sys.exit(main())
