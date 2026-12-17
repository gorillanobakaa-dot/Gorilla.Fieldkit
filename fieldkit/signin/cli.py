"""fieldkit signin: free-account sign-in screen for any coding agent, in the user's language (I-69).

    fieldkit signin [--lang N|CODE] [--json]        list the agents installed here
    fieldkit signin AGENT [--lang N|CODE] [--json]  the two plain steps to move AGENT to a free account

English by default; other languages by number (1 English, 2 Romanian, 3 German, 4 French, 5 Spanish).
It only reads PATH and prints steps. No network, no password, no model. Exit: 0 fine, 2 bad usage.
"""
import json
import shutil
import sys
from pathlib import Path

DATA = Path(__file__).with_name("agents.yaml")


def load():
    import yaml
    return yaml.safe_load(DATA.read_text(encoding="utf-8"))


def pick_lang(langs, want):
    for lg in langs:
        if want is not None and str(want).lower() in (str(lg["n"]), lg["code"]):
            return lg
    return langs[0]


def installed(agent, which=shutil.which):
    return any(which(e) for e in agent["exe"])


def main(args, which=shutil.which):
    data = load()
    as_json = "--json" in args
    want = None
    rest = []
    it = iter([a for a in args if a != "--json"])
    for a in it:
        if a == "--lang":
            want = next(it, None)
        else:
            rest.append(a)
    lg = pick_lang(data["languages"], want)
    agents = {a["id"]: a for a in data["agents"]}
    if rest:
        a = agents.get(rest[0].lower())
        if not a:
            print("unknown agent; known: " + ", ".join(agents))
            return 2
        out = {"agent": a["id"], "name": a["name"], "installed": installed(a, which),
               "steps": [lg["out"] + ": " + a["logout"], lg["inn"] + ": " + a["login"]]}
        if as_json:
            print(json.dumps(out))
        else:
            print(f"{a['name']} ({lg['installed'] if out['installed'] else lg['missing']})")
            print("\n".join(out["steps"]))
        return 0
    rows = [{"agent": a["id"], "name": a["name"], "installed": installed(a, which)} for a in data["agents"]]
    if as_json:
        print(json.dumps({"lang": lg["code"], "agents": rows}))
        return 0
    print(lg["title"])
    if not any(r["installed"] for r in rows):
        print(lg["none"])
    for r in rows:
        print(f"  {r['agent']:<12} {r['name']:<16} {lg['installed'] if r['installed'] else lg['missing']}")
    print("NEXT: " + lg["next"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
