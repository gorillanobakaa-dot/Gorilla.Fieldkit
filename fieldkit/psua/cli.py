"""Unified CLI supporting click-to-start TUI, short slash commands, icon setup, and headless AI-agent JSON mode."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from .actions import _app_root, apply_action, undo_operation
from .analytics import REPORT_FORMATS, compute_analytics, format_api_estimate, save_report, summarize_report
from .desktop_launcher import install_desktop_icon, resolve_desktop_dir, write_portable_launchers
from .discovery import AGENT_LABELS, ALL_AGENTS, DiscoveredItem, build_agent_roots, discover_all
from .help_docs import GORILLA, print_agent_spec, print_help, print_man
from .practice import setup_practice_sandbox
from .timeparse import build_horizon_ladder, parse_window
from .ui import ask_report_dir_interactive, filter_slash_suggestions, load_preferred_report_dir, run_tui


def _extract_flags(argv: list[str]) -> tuple[list[str], dict[str, Any]]:
    flags: dict[str, Any] = {
        "json": False,
        "headless": False,
        "yes": False,
        "ladder": False,
        "sandbox": None,
        "user_home": None,
        "out": None,
        "format": None,
        "summary": False,
    }
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            flags["json"] = True
            flags["headless"] = True
        elif a in ("--headless", "--non-interactive", "--plain"):
            flags["headless"] = True
        elif a in ("--yes", "-y"):
            flags["yes"] = True
        elif a == "--summary":
            flags["summary"] = True
        elif a == "--ladder":
            flags["ladder"] = True
        elif a == "--sandbox" and i + 1 < len(argv):
            flags["sandbox"] = Path(argv[i + 1])
            i += 1
        elif a == "--user-home" and i + 1 < len(argv):
            flags["user_home"] = Path(argv[i + 1])
            i += 1
        elif a == "--out" and i + 1 < len(argv):
            flags["out"] = Path(argv[i + 1])
            i += 1
        elif a == "--format" and i + 1 < len(argv):
            flags["format"] = argv[i + 1]
            i += 1
        else:
            pos.append(a)
        i += 1
    return pos, flags


def _match_items(items: list[DiscoveredItem], targets: list[str]) -> list[DiscoveredItem]:
    if not targets:
        return []
    low_targets = [t.lower() for t in targets]
    if "all" in low_targets:
        return [i for i in items if i.removable and i.item_type != "native_plugin"]
    return [it for it in items if it.id.lower() in low_targets or it.name.lower() in low_targets]


def _run_self_check() -> dict[str, Any]:
    """Deterministic cross-platform & E2E verification (Windows, macOS, Linux paths + actions + ladder)."""
    checks: dict[str, Any] = {}

    # 1. Verify multi-OS root resolution (Windows, macOS, Linux) with arbitrary fake user homes
    with tempfile.TemporaryDirectory() as tmp:
        fake_home = Path(tmp) / "any_user_anywhere"
        fake_home.mkdir(parents=True, exist_ok=True)
        for plat in ("win32", "darwin", "linux"):
            roots = build_agent_roots(user_home=fake_home, platform_name=plat)
            checks[f"os_roots_{plat}"] = len(roots) >= 8

        # 2. Verify time horizon ladder (10m -> 10y)
        ladder = build_horizon_ladder()
        checks["horizon_ladder_count"] = len(ladder)
        checks["horizon_bounds"] = (
            ladder[0].label == "10m"
            and ladder[-1].label == "10y"
            and parse_window("last 20 minutes").seconds == 1200
            and parse_window("last 10 years").seconds == 10 * 365 * 86400
        )

        # 3. Verify 10 practice plugins + MCP server discovery + analytics + backup + disable + keep-only + undo
        sb = Path(tmp) / "sandbox"
        setup_practice_sandbox(sb)
        # Add an MCP config inside macOS-style Claude Desktop folder to verify cross-OS + MCP support
        mac_claude_cfg = sb / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        mac_claude_cfg.parent.mkdir(parents=True, exist_ok=True)
        mac_claude_cfg.write_text(
            json.dumps({"mcpServers": {"sqlite-local": {"command": "uvx", "env": {"API_TOKEN": "secret123"}}}}),
            encoding="utf-8",
        )

        items = discover_all(sandbox=sb)
        checks["discovered_count"] = len(items)  # 10 folder items + 1 MCP entry = 11
        rep = compute_analytics(items, window_spec="10y", sandbox=sb, include_ladder=True)
        checks["measured_calls_10y"] = rep["windows"][0]["measured_calls"]

        # Verify secret redaction in Markdown backup
        mcp_items = [i for i in items if i.item_type == "mcp_entry"]
        b_res = apply_action(mcp_items + items[:1], "backup", backup_root=Path(tmp) / "bk", state_dir=sb)
        md_text = Path(b_res["markdown_bundle"]).read_text(encoding="utf-8")
        checks["backup_redacts_secrets"] = ("secret123" not in md_text) and ("<REDACTED_FOR_SAFETY>" in md_text)

        # Verify disable + undo on both folder and MCP entry
        apply_action([items[0], mcp_items[0]], "disable", state_dir=sb)
        after_dis = {i.name: i.status for i in discover_all(sandbox=sb)}
        checks["disable_worked"] = after_dis[items[0].name] == "disabled" and after_dis[mcp_items[0].name] == "disabled"

        undo_operation(state_dir=sb)
        after_undo = {i.name: i.status for i in discover_all(sandbox=sb)}
        checks["undo_worked"] = after_undo[items[0].name] == "enabled" and after_undo[mcp_items[0].name] == "enabled"

        # 4. Verify live slash suggestions & TAB autocomplete filter + real dollar translation + 6 providers + Gorilla emoji
        ana_sugs = filter_slash_suggestions("ana")
        checks["slash_autocomplete_ana"] = len(ana_sugs) >= 3 and ana_sugs[0][0].startswith("/analytics")
        checks["items_have_real_dollars"] = any(i.est_usd_per_month > 0 for i in items if i.status == "enabled")
        checks["all_6_providers_reported"] = all(ag in rep.get("providers", {}) for ag in ALL_AGENTS)
        checks["gorilla_unicode_u1f98d"] = (ord(GORILLA) == 0x1F98D)

    all_ok = all(bool(v) for v in checks.values())
    return {"ok": all_ok, "checks": checks}


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    pos, flags = _extract_flags(raw)
    if "--help" in pos or "-h" in pos:          # help anywhere on the line runs nothing
        pos = ["help"]
    user_home: Path | None = flags["user_home"]
    sandbox: Path | None = flags["sandbox"]

    if not pos:
        if flags["headless"] or not sys.stdin.isatty() or not sys.stdout.isatty():
            print_help()
            return 0
        return run_tui(sandbox=sandbox, user_home=user_home)

    first = pos[0].lstrip("/").lower()
    rest = pos[1:]
    joined = " ".join([first] + [r.lower() for r in rest])

    if first in ("-h", "--help", "help"):
        print_help()
        return 0
    if first in ("--man", "man", "manual"):
        print_man()
        return 0
    if first in ("agent-spec", "spec"):
        print_agent_spec()
        return 0
    if first == "tui":
        if flags["headless"] or not sys.stdin.isatty() or not sys.stdout.isatty():
            result = {"ok": False, "code": "TTY_REQUIRED", "message": "Use a subcommand such as list plugins --json."}
            print(json.dumps(result) if flags["json"] else result["message"])
            return 3
        return run_tui(sandbox=sandbox, user_home=user_home)

    if first in ("install-icon", "setup-icon"):
        res = install_desktop_icon(_app_root(), user_home=user_home)
        if flags["json"]:
            print(json.dumps(res, indent=2))
        else:
            print(f"PASS: Desktop icon & cross-platform launchers installed: {res['desktop_shortcuts']}")
        return 0

    if first == "ensure-icon":
        marker = _app_root() / "assets" / "psua.ico"
        if not marker.exists():
            install_desktop_icon(_app_root(), user_home=user_home)
        else:
            write_portable_launchers(_app_root())
        return 0

    if first == "self-check":
        res = _run_self_check()
        print(json.dumps(res, indent=2) if flags["json"] else f"SELF-CHECK ok={res['ok']} {res['checks']}")
        return 0 if res["ok"] else 1

    if first == "practice-setup":
        sb = sandbox or (_app_root() / "practice_sandbox")
        res = setup_practice_sandbox(sb)
        print(json.dumps(res, indent=2) if flags["json"] else f"Created {res['count']} practice plugins in {res['sandbox']}")
        return 0

    if joined in ("list plugins", "check plugins", "plugins"):
        items = [i for i in discover_all(sandbox=sandbox, user_home=user_home) if i.kind == "plugin"]
        if flags["json"]:
            print(json.dumps([i.to_dict() for i in items], indent=2))
        else:
            for it in items:
                cost_s = f"~${it.est_usd_per_month:.2f}/mo (~{it.est_context_tokens} tok)" if it.est_context_tokens else "$0.00/mo (OFF)"
                print(f"[{it.status.upper():<8}] {it.name:<32} ({it.agent:<15})  {cost_s}")
        return 0

    if joined in ("list skills", "check skills", "skills"):
        items = [i for i in discover_all(sandbox=sandbox, user_home=user_home) if i.kind == "skill"]
        if flags["json"]:
            print(json.dumps([i.to_dict() for i in items], indent=2))
        else:
            for it in items:
                cost_s = f"~${it.est_usd_per_month:.2f}/mo (~{it.est_context_tokens} tok)" if it.est_context_tokens else "$0.00/mo (OFF)"
                print(f"[{it.status.upper():<8}] {it.name:<32} ({it.agent:<15})  {cost_s}")
        return 0

    if first in ("show", "analytics") or joined.startswith("show analytics"):
        tokens = [r for r in rest if r.lower() != "analytics"]
        win_spec = " ".join(tokens) if tokens else "24h"
        items = discover_all(sandbox=sandbox, user_home=user_home)
        rep = compute_analytics(
            items, window_spec=win_spec, sandbox=sandbox, user_home=user_home, include_ladder=flags["ladder"]
        )
        if flags["summary"]:
            print(json.dumps(summarize_report(rep), ensure_ascii=False, separators=(",", ":")))
        elif flags["json"]:
            print(json.dumps(rep, indent=2))
        else:
            try:
                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
            print("Actual amount paid — Unavailable (billing data needed)")
            print("Estimated API values use published rates for recorded tokens.")
            if len(rep["windows"]) > 1:
                print("Periods overlap. Read each row on its own.")
            for row in rep["windows"]:
                value = format_api_estimate(row["measured_cost_usd"], row["priced_calls"])
                print(f"  Last {row['window']}  |  {row['priced_calls']:,} of {row['measured_calls']:,} records priced  |  API estimate {value}")
            print(f"Usage by AI app for the last {rep['primary_window']}")
            for ag in ALL_AGENTS:
                p = rep["providers"][ag]
                priced = p["window_priced_calls"]
                value = format_api_estimate(p["window_cost_usd"], priced)
                print(f"  {AGENT_LABELS[ag]:<18} {priced:,} of {p['window_calls']:,} records priced  |  API estimate {value}")
        return 0

    if first in ("save", "export"):
        fmt = (flags["format"] or ("json" if flags["summary"] else "md")).strip().lower().lstrip(".")
        if fmt not in REPORT_FORMATS:
            message = "Choose a report format with --format md, txt, csv, or json."
            result = {"ok": False, "code": "INVALID_REPORT_FORMAT", "message": message}
            print(json.dumps(result) if flags["json"] else message)
            return 2
        if flags["summary"] and fmt != "json":
            message = "Use --summary with --format json for a compact usage report."
            result = {"ok": False, "code": "INVALID_REPORT_FORMAT", "message": message}
            print(json.dumps(result) if flags["json"] else message)
            return 2
        items = discover_all(sandbox=sandbox, user_home=user_home)
        period = " ".join(rest[1:] if rest and rest[0].lower() == "report" else rest)
        rep = compute_analytics(
            items, window_spec=period or "24h", sandbox=sandbox, user_home=user_home,
            include_ladder=flags["ladder"] or (not period and not flags["summary"]),
        )
        out_dir = flags["out"]
        if out_dir is None:
            if flags["headless"] or not sys.stdin.isatty():
                out_dir = load_preferred_report_dir() or resolve_desktop_dir(user_home)
            else:
                out_dir = ask_report_dir_interactive(user_home=user_home)
        if out_dir is None:
            result = {"ok": False, "code": "EXPORT_CANCELLED", "message": "Export cancelled."}
            print(json.dumps(result) if flags["json"] else result["message"])
            return 1
        try:
            saved = save_report(summarize_report(rep) if flags["summary"] else rep, out_dir, fmt=fmt)
        except OSError as exc:
            message = f"Could not save the report. {exc.strerror or exc}"
            result = {"ok": False, "code": "EXPORT_FAILED", "message": message}
            print(json.dumps(result) if flags["json"] else message)
            return 1
        if flags["json"]:
            print(json.dumps({"ok": True, "saved_to": str(saved)}, indent=2))
        else:
            print(f"Report saved to: {saved}")
        return 0

    if first == "keep-only":
        if not flags["yes"]:
            result = {"ok": False, "code": "CONFIRMATION_REQUIRED", "message": "Specify --yes to disable unmarked items."}
            print(json.dumps(result) if flags["json"] else result["message"])
            return 3
        items = discover_all(sandbox=sandbox, user_home=user_home)
        keep = _match_items(items, rest)
        if not keep:
            msg = {"ok": False, "message": "Specify at least one plugin or skill name to keep."}
            print(json.dumps(msg) if flags["json"] else msg["message"])
            return 2
        keep_ids = {k.id for k in keep}
        to_disable = [i for i in items if i.id not in keep_ids and i.status == "enabled"
                      and i.removable and i.item_type != "native_plugin"]
        res = apply_action(to_disable, "disable", state_dir=sandbox, user_home=user_home) if to_disable else {"ok": True, "results": []}
        changed = sum(record["ok"] for record in res["results"])
        if flags["json"]:
            print(json.dumps(res, indent=2))
        else:
            print(f"Kept {len(keep)} items. Disabled {changed} of {len(to_disable)} others.")
        return 0 if res["ok"] else 1

    if first in ("backup", "disable", "pause", "remove"):
        if first == "remove" and not flags["yes"]:
            result = {"ok": False, "code": "CONFIRMATION_REQUIRED", "message": "Specify --yes to remove the named items."}
            print(json.dumps(result) if flags["json"] else result["message"])
            return 3
        items = discover_all(sandbox=sandbox, user_home=user_home)
        if first == "remove":
            for target in rest:
                matches = _match_items(items, [target])
                if len(matches) > 1 and any(item.item_type == "native_plugin" for item in matches):
                    result = {"ok": False, "code": "AMBIGUOUS_TARGET",
                              "message": "Use the exact provider-qualified item ID for an ambiguous name."}
                    print(json.dumps(result) if flags["json"] else result["message"])
                    return 2
        chosen = _match_items(items, rest)
        if not chosen:
            msg = {"ok": False, "message": f"No matching items found for: {rest}"}
            print(json.dumps(msg) if flags["json"] else msg["message"])
            return 2
        res = apply_action(chosen, first, backup_root=flags["out"], state_dir=sandbox, user_home=user_home)
        if flags["json"]:
            print(json.dumps(res, indent=2))
        else:
            print(f"Action '{first}' complete. ok={res.get('ok')}")
        return 0 if res.get("ok") else 1

    if first == "undo":
        op_id = rest[0] if rest else None
        res = undo_operation(op_id=op_id, state_dir=sandbox)
        if flags["json"]:
            print(json.dumps(res, indent=2))
        else:
            print(f"Undo: {res}")
        return 0 if res.get("ok") else 1

    print(f"Unknown command: {' '.join(pos)}. Run 'psua --help' for clear examples.")
    return 2
