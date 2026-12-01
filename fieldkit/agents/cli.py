"""CLI for fieldkit agents (two-way agent bridge, B1-B4)."""

from __future__ import annotations

import argparse
import json
import sys

from . import bridge


def main(argv: list[str] | None = None, prog: str = "fieldkit agents") -> int:
    parser = argparse.ArgumentParser(prog=prog, description="Two-way agent bridge in Economy mode")
    sub = parser.add_subparsers(dest="action", required=True)

    p_ask = sub.add_parser("ask", help="Start a visible Economy-mode session of another agent")
    p_ask.add_argument("--to", required=True, choices=bridge.SUPPORTED_AGENTS, help="Target agent")
    p_ask.add_argument("--where", default="here", help="here, vaio, l15, or host alias")
    p_ask.add_argument("--via", default="auto", choices=("auto", "cable", "ssh"), help="Transport")
    p_ask.add_argument("--host", help="SSH host alias in fieldkit.local.json")
    p_ask.add_argument("--name", help="Session name for zero checkin")
    p_ask.add_argument("--cwd", help="Working directory for the session")
    p_ask.add_argument("--model", help="Override Economy model")
    p_ask.add_argument("--dry-run", action="store_true", help="Print launch plan without spawning")
    p_ask.add_argument("--json", action="store_true", help="Output JSON")
    p_ask.add_argument("brief", nargs="+", help="Task brief for the target agent")

    p_doc = sub.add_parser("doctor", help="Check installed agents and SSH server readiness")
    p_doc.add_argument("--json", action="store_true", help="Output JSON")

    args = parser.parse_args(argv)

    if args.action == "doctor":
        res = bridge.doctor()
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            for ag, p in res["agents"].items():
                print(f"agent {ag:<16} {'OK ' + p if p else 'MISSING'}")
            s = res["ssh"]
            print(f"ssh client: {'OK ' + s['ssh_path'] if s['ssh_present'] else 'MISSING'}")
            print(f"sshd server: {'OK ' + s['sshd_path'] if s['sshd_present'] else 'MISSING'}")
            if s["install_sshd"]:
                print(f"install sshd: {s['install_sshd']}")
        return 0

    if args.action == "ask":
        brief_text = " ".join(args.brief)
        try:
            res = bridge.ask(
                args.to,
                brief_text,
                where=args.where,
                via=args.via,
                host=args.host,
                name=args.name,
                cwd=args.cwd,
                model=args.model,
                dry_run=args.dry_run,
            )
        except Exception as exc:  # noqa: BLE001
            if args.json:
                print(json.dumps({"ok": False, "error": str(exc)}))
            else:
                print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(res, indent=2, default=str))
        else:
            print(f"STARTED {res.get('id')} via {res.get('via')} (where={res.get('where')})")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
