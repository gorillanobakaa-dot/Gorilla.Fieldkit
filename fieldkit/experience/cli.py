"""fieldkit fit: what kind of developer machine this is, and which Fieldkit cards apply (G11.36, fk fit).

    fieldkit fit [--json] [--all] [--root DIR ...] [--agent NAME]   this machine looks like X; N cards apply
    fieldkit fit setup NAME [--run] [--json]                        the steps for pattern NAME (fk setup NAME)
    fieldkit fit list [--json]                                      every pattern Fieldkit knows

Offline: it reads files, PATH, the operating system, the computer's maker and Windows registry values, nothing
else. The patterns and the cards they map to are data (fieldkit/experience/patterns.yaml). `--agent NAME` prints
the block for that agent's rules file (fieldkit/experience/agents.yaml); it never writes the file.
`setup --run` runs only the steps marked read-only (run: true); every other step is printed, never run.
Exit codes: 0 fine (a match, or none), 1 error, 2 bad usage.
"""
import argparse
import json
import shlex
import sys
from pathlib import Path

from . import detect


def _cards_known():
    try:
        from fieldkit.desk import rationalecheck
        return {c.get("id") for c in rationalecheck.published()}
    except Exception:  # noqa: BLE001 - the card list is a nicety here, never a reason to fail
        return None


def agent_block(rows, agent, adapters):
    a = adapters.get(agent) or adapters.get("any") or {"rules_file": "your agent's rules file", "style": "plain"}
    hits = [r for r in rows if r["match"]]
    lines = []
    if a.get("style") == "markdown":
        lines.append("## Fieldkit on this machine (from `fieldkit fit`)")
    for r in hits:
        b = "- " if a.get("style") == "markdown" else ""
        lines.append(f"{b}This machine has {r['title']}. Cards that apply: {', '.join(r['cards'])}. "
                     f"Set up: `fieldkit fit setup {r['name']}`.")
    if not hits:
        lines.append("No known developer setup was found; `fieldkit tools find WORDS` finds a tool by task.")
    return a.get("rules_file"), lines


def cmd_fit(a):
    data = detect.load()
    roots = [Path(r) for r in a.root] if a.root else None
    rows = detect.fit(data, roots)
    known = _cards_known()
    for r in rows:
        r["cards_missing"] = [c for c in r["cards"] if known is not None and c not in known]
    hits = [r for r in rows if r["match"]]
    nxt = f"fieldkit fit setup {hits[0]['name']}" if hits else "fieldkit tools find WORDS"
    if a.agent:
        rules_file, lines = agent_block(rows, a.agent, detect.agents())
        if a.json:
            print(json.dumps({"agent": a.agent, "rules_file": rules_file, "lines": lines, "next": nxt}, indent=1))
        else:
            print(f"Add this to {rules_file}:\n")
            print("\n".join(lines))
            print(f"\nNEXT: {nxt}")
        return 0
    if a.json:
        print(json.dumps({"matches": [r["name"] for r in hits], "patterns": rows if a.all else hits,
                          "next": nxt}, indent=1))
        return 0
    if not hits:
        print("This machine looks like none of the setups Fieldkit knows yet "
              f"({len(rows)} checked: {', '.join(r['name'] for r in rows)}).")
    for r in hits:
        print(f"This machine looks like {r['title']}.")
        print(f"  because: {'; '.join(r['evidence'])}")
        print(f"  {len(r['cards'])} cards apply: {', '.join(r['cards'])}")
        print(f"  run: fieldkit fit setup {r['name']}   (fk setup {r['name']})")
    if a.all:
        for r in rows:
            if not r["match"]:
                print(f"  not this: {r['name']} (score {r['score']} of {r['need']})")
    print(f"NEXT: {nxt}")
    return 0


def _run_steps(todo):
    """Run the read-only steps in one console, one batch (fieldkit many), never a program per loop step."""
    from fieldkit import many
    calls = []
    for r in todo:
        argv = shlex.split(r["cmd"])
        calls.append([sys.executable, "-m", "fieldkit"] + argv[1:] if argv[:1] == ["fieldkit"] else argv)
    rep = many.run(calls, timeout=300)
    done = [json.loads(x) for x in Path(rep["results"]).read_text(encoding="utf-8").splitlines() if x.strip()]
    for r, res in zip(todo, done):
        text = Path(res["output"]).read_text(encoding="utf-8", errors="replace") if res.get("output") else ""
        r.update(ran=True, exit=0 if res.get("status") == "ok" else 1, output=text[-2000:])


def cmd_setup(a):
    data = detect.load()
    p = (data.get("patterns") or {}).get(a.name)
    if p is None:
        print(f"fit setup: no pattern named {a.name!r}; known: {', '.join(data.get('patterns') or {})}",
              file=sys.stderr)
        return 2
    steps = p.get("setup") or []
    results = [{"say": s.get("say"), "cmd": s.get("cmd"), "read_only": bool(s.get("run")), "ran": False,
                "exit": None} for s in steps]
    todo = [r for r in results if a.run and r["read_only"]]
    if todo:
        _run_steps(todo)
    nxt = f"fieldkit fit setup {a.name} --run" if not a.run else f"fieldkit cards show {(p.get('cards') or [''])[0]}"
    code = 3 if any(r["exit"] for r in results) else 0
    if a.json:
        print(json.dumps({"pattern": a.name, "cards": p.get("cards") or [], "steps": results, "next": nxt}, indent=1))
        return code
    print(f"Setting up for {p.get('title', a.name)}: {len(results)} step(s), "
          f"{len(p.get('cards') or [])} cards apply.")
    for i, r in enumerate(results, 1):
        tag = "read-only" if r["read_only"] else "asks first"
        print(f"  {i}. {r['say']}  [{tag}]\n     {r['cmd']}")
        if r["ran"]:
            print(f"     ran: exit {r['exit']}")
    print(f"NEXT: {nxt}")
    return code


def cmd_list(a):
    data = detect.load()
    rows = [{"name": n, "title": p.get("title"), "cards": len(p.get("cards") or [])}
            for n, p in (data.get("patterns") or {}).items()]
    if a.json:
        print(json.dumps({"patterns": rows, "next": "fieldkit fit"}, indent=1))
        return 0
    for r in rows:
        print(f"  {r['name']:<18} {r['title']} ({r['cards']} cards)")
    print("NEXT: fieldkit fit")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv[:1] == ["setup"]:
        ap = argparse.ArgumentParser(prog="fieldkit fit setup")
        ap.add_argument("name")
        ap.add_argument("--run", action="store_true", help="run the read-only steps")
        ap.add_argument("--json", action="store_true")
        return cmd_setup(ap.parse_args(argv[1:]))
    if argv[:1] == ["list"]:
        ap = argparse.ArgumentParser(prog="fieldkit fit list")
        ap.add_argument("--json", action="store_true")
        return cmd_list(ap.parse_args(argv[1:]))
    ap = argparse.ArgumentParser(prog="fieldkit fit", description="what kind of developer machine this is")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--all", action="store_true", help="also the patterns that did not match")
    ap.add_argument("--root", action="append", default=[], help="search this folder for markers (repeatable)")
    ap.add_argument("--agent", help="print the block for this agent's rules file (agents.yaml)")
    return cmd_fit(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
