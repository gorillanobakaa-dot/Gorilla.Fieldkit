"""CLI for fieldkit economy."""

from __future__ import annotations

import argparse
import json
import sys

from . import core


def main(argv: list[str] | None = None, prog: str = "fieldkit economy") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="Deterministic agent economy enforcer")
    sub = parser.add_subparsers(dest="action", required=True)

    for cmd in ("check", "apply"):
        p = sub.add_parser(cmd)
        p.add_argument("agent", nargs="?", help="Agent name (e.g. antigravity, agy, codex, kiro, claude)")
        p.add_argument("--all", action="store_true", help="Run for all agents in policy.yaml")
        p.add_argument("--json", action="store_true", help="Output JSON")

    args = parser.parse_args(argv)
    policy = core.load_policy()
    agents = list((policy.get("agents") or {}).keys())

    if args.all:
        targets = agents
    elif args.agent:
        targets = [args.agent]
    else:
        parser.error("Specify an AGENT or --all")
        return 2

    if args.action == "check":
        all_results = []
        has_fail = False
        for ag in targets:
            res = core.check_agent(ag, policy=policy)
            all_results.extend(res)
            for r in res:
                if r["status"] == "FAIL":
                    has_fail = True
        if args.json:
            print(json.dumps(all_results, indent=2))
        else:
            for r in all_results:
                fix = f"  FIX: {r['fix']}" if r.get("fix") else ""
                print(f"[{r['status']}] {r['agent']}: {r['rule']} - {r['detail']}{fix}")
        return 3 if has_fail else 0

    if args.action == "apply":
        results = [core.apply_agent(ag, policy=policy) for ag in targets]
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            for r in results:
                print(f"[{r['status']}] {r['agent']}: {r.get('detail') or r.get('path', '')}")
        return 0 if all(r.get("ok", False) for r in results) else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())
