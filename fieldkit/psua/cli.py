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


_SWITCHES = {
    "--json": ("json", "headless"), "--headless": ("headless",), "--non-interactive": ("headless",), "--plain": ("headless",),
    "--yes": ("yes",), "-y": ("yes",), "--summary": ("summary",), "--ladder": ("ladder",),
}
_VALUED = {"--sandbox": ("sandbox", Path), "--user-home": ("user_home", Path), "--out": ("out", Path), "--format": ("format", str)}


def _extract_flags(argv: list[str]) -> tuple[list[str], dict[str, Any]]:
    flags: dict[str, Any] = {
        "json": False, "headless": False, "yes": False, "ladder": False,
        "sandbox": None, "user_home": None, "out": None, "format": None, "summary": False,
    }
    pos: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in _SWITCHES:
            flags.update({key: True for key in _SWITCHES[a]})
        elif a in _VALUED and i + 1 < len(argv):
            key, convert = _VALUED[a]
            flags[key] = convert(argv[i + 1])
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


def _check_roots(tmp: str) -> dict[str, Any]:
    """Multi-OS root resolution (Windows, macOS, Linux) with an arbitrary fake user home."""
    fake_home = Path(tmp) / "any_user_anywhere"
    fake_home.mkdir(parents=True, exist_ok=True)
    return {f"os_roots_{plat}": len(build_agent_roots(user_home=fake_home, platform_name=plat)) >= 8
            for plat in ("win32", "darwin", "linux")}


def _check_ladder() -> dict[str, Any]:
    """The time horizon ladder (10m -> 10y)."""
    ladder = build_horizon_ladder()
    return {
        "horizon_ladder_count": len(ladder),
        "horizon_bounds": (
            ladder[0].label == "10m"
            and ladder[-1].label == "10y"
            and parse_window("last 20 minutes").seconds == 1200
            and parse_window("last 10 years").seconds == 10 * 365 * 86400
        ),
    }


def _add_mcp_config(sb: Path) -> None:
    """An MCP config inside a macOS-style Claude Desktop folder checks cross-OS and MCP support."""
    cfg = sb / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        json.dumps({"mcpServers": {"sqlite-local": {"command": "uvx", "env": {"API_TOKEN": "secret123"}}}}),
        encoding="utf-8",
    )


def _check_actions(tmp: str, sb: Path, items: list[DiscoveredItem]) -> dict[str, Any]:
    """Backup with redaction, then disable and undo on both a folder item and an MCP entry."""
    checks: dict[str, Any] = {}
    mcp_items = [i for i in items if i.item_type == "mcp_entry"]
    b_res = apply_action(mcp_items + items[:1], "backup", backup_root=Path(tmp) / "bk", state_dir=sb)
    md_text = Path(b_res["markdown_bundle"]).read_text(encoding="utf-8")
    checks["backup_redacts_secrets"] = ("secret123" not in md_text) and ("<REDACTED_FOR_SAFETY>" in md_text)
    apply_action([items[0], mcp_items[0]], "disable", state_dir=sb)
    after_dis = {i.name: i.status for i in discover_all(sandbox=sb)}
    checks["disable_worked"] = after_dis[items[0].name] == "disabled" and after_dis[mcp_items[0].name] == "disabled"
    undo_operation(state_dir=sb)
    after_undo = {i.name: i.status for i in discover_all(sandbox=sb)}
    checks["undo_worked"] = after_undo[items[0].name] == "enabled" and after_undo[mcp_items[0].name] == "enabled"
    return checks


def _check_screens(items: list[DiscoveredItem], rep: dict[str, Any]) -> dict[str, Any]:
    """Slash suggestions, real dollars, all 6 providers and the gorilla emoji."""
    ana_sugs = filter_slash_suggestions("ana")
    return {
        "slash_autocomplete_ana": len(ana_sugs) >= 3 and ana_sugs[0][0].startswith("/analytics"),
        "items_have_real_dollars": any(i.est_usd_per_month > 0 for i in items if i.status == "enabled"),
        "all_6_providers_reported": all(ag in rep.get("providers", {}) for ag in ALL_AGENTS),
        "gorilla_unicode_u1f98d": ord(GORILLA) == 0x1F98D,
    }


def _run_self_check() -> dict[str, Any]:
    """Deterministic cross-platform & E2E verification (Windows, macOS, Linux paths + actions + ladder)."""
    checks: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmp:
        checks.update(_check_roots(tmp))
        checks.update(_check_ladder())
        sb = Path(tmp) / "sandbox"
        setup_practice_sandbox(sb)
        _add_mcp_config(sb)
        items = discover_all(sandbox=sb)
        checks["discovered_count"] = len(items)  # 10 folder items + 1 MCP entry = 11
        rep = compute_analytics(items, window_spec="10y", sandbox=sb, include_ladder=True)
        checks["measured_calls_10y"] = rep["windows"][0]["measured_calls"]
        checks.update(_check_actions(tmp, sb, items))
        checks.update(_check_screens(items, rep))
    return {"ok": all(bool(v) for v in checks.values()), "checks": checks}


def _fail(flags: dict[str, Any], message: str, rc: int, code: str | None = None) -> int:
    """Print a refusal (JSON with --json) and return its exit code."""
    result = {"ok": False, **({"code": code} if code else {}), "message": message}
    print(json.dumps(result) if flags["json"] else message)
    return rc


def _no_tty(flags: dict[str, Any]) -> bool:
    return bool(flags["headless"] or not sys.stdin.isatty() or not sys.stdout.isatty())


def _show_json(res: Any, flags: dict[str, Any], text: str) -> None:
    print(json.dumps(res, indent=2) if flags["json"] else text)


def _help(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    print_help()
    return 0


def _man(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    print_man()
    return 0


def _spec(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    print_agent_spec()
    return 0


def _tui(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    if _no_tty(flags):
        return _fail(flags, "Use a subcommand such as list plugins --json.", 3, "TTY_REQUIRED")
    return run_tui(sandbox=flags["sandbox"], user_home=flags["user_home"])


def _install_icon(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    res = install_desktop_icon(_app_root(), user_home=flags["user_home"])
    _show_json(res, flags, f"PASS: Desktop icon & cross-platform launchers installed: {res['desktop_shortcuts']}")
    return 0


def _ensure_icon(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    if (_app_root() / "assets" / "psua.ico").exists():
        write_portable_launchers(_app_root())
    else:
        install_desktop_icon(_app_root(), user_home=flags["user_home"])
    return 0


def _self_check(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    res = _run_self_check()
    print(json.dumps(res, indent=2) if flags["json"] else f"SELF-CHECK ok={res['ok']} {res['checks']}")
    return 0 if res["ok"] else 1


def _practice(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    res = setup_practice_sandbox(flags["sandbox"] or (_app_root() / "practice_sandbox"))
    print(json.dumps(res, indent=2) if flags["json"] else f"Created {res['count']} practice plugins in {res['sandbox']}")
    return 0


def _list_kind(kind: str, flags: dict[str, Any]) -> int:
    items = [i for i in discover_all(sandbox=flags["sandbox"], user_home=flags["user_home"]) if i.kind == kind]
    if flags["json"]:
        print(json.dumps([i.to_dict() for i in items], indent=2))
        return 0
    for it in items:
        cost_s = f"~${it.est_usd_per_month:.2f}/mo (~{it.est_context_tokens} tok)" if it.est_context_tokens else "$0.00/mo (OFF)"
        print(f"[{it.status.upper():<8}] {it.name:<32} ({it.agent:<15})  {cost_s}")
    return 0


def _list_plugins(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    return _list_kind("plugin", flags)


def _list_skills(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    return _list_kind("skill", flags)


def _print_usage(rep: dict[str, Any]) -> None:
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


def _show(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    tokens = [r for r in rest if r.lower() != "analytics"]
    items = discover_all(sandbox=flags["sandbox"], user_home=flags["user_home"])
    rep = compute_analytics(
        items, window_spec=" ".join(tokens) if tokens else "24h", sandbox=flags["sandbox"],
        user_home=flags["user_home"], include_ladder=flags["ladder"],
    )
    if flags["summary"]:
        print(json.dumps(summarize_report(rep), ensure_ascii=False, separators=(",", ":")))
    elif flags["json"]:
        print(json.dumps(rep, indent=2))
    else:
        _print_usage(rep)
    return 0


def _format_problem(fmt: str, flags: dict[str, Any]) -> str | None:
    if fmt not in REPORT_FORMATS:
        return "Choose a report format with --format md, txt, csv, or json."
    if flags["summary"] and fmt != "json":
        return "Use --summary with --format json for a compact usage report."
    return None


def _report_dir(flags: dict[str, Any]) -> Path | None:
    if flags["out"] is not None:
        return flags["out"]
    if flags["headless"] or not sys.stdin.isatty():
        return load_preferred_report_dir() or resolve_desktop_dir(flags["user_home"])
    return ask_report_dir_interactive(user_home=flags["user_home"])


def _report_for(rest: list[str], flags: dict[str, Any]) -> dict[str, Any]:
    items = discover_all(sandbox=flags["sandbox"], user_home=flags["user_home"])
    period = " ".join(rest[1:] if rest and rest[0].lower() == "report" else rest)
    return compute_analytics(
        items, window_spec=period or "24h", sandbox=flags["sandbox"], user_home=flags["user_home"],
        include_ladder=flags["ladder"] or (not period and not flags["summary"]),
    )


def _save(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    fmt = (flags["format"] or ("json" if flags["summary"] else "md")).strip().lower().lstrip(".")
    problem = _format_problem(fmt, flags)
    if problem:
        return _fail(flags, problem, 2, "INVALID_REPORT_FORMAT")
    rep = _report_for(rest, flags)
    out_dir = _report_dir(flags)
    if out_dir is None:
        return _fail(flags, "Export cancelled.", 1, "EXPORT_CANCELLED")
    try:
        saved = save_report(summarize_report(rep) if flags["summary"] else rep, out_dir, fmt=fmt)
    except OSError as exc:
        return _fail(flags, f"Could not save the report. {exc.strerror or exc}", 1, "EXPORT_FAILED")
    _show_json({"ok": True, "saved_to": str(saved)}, flags, f"Report saved to: {saved}")
    return 0


def _can_disable(item: DiscoveredItem) -> bool:
    return item.status == "enabled" and item.removable and item.item_type != "native_plugin"


def _keep_only(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    if not flags["yes"]:
        return _fail(flags, "Specify --yes to disable unmarked items.", 3, "CONFIRMATION_REQUIRED")
    items = discover_all(sandbox=flags["sandbox"], user_home=flags["user_home"])
    keep = _match_items(items, rest)
    if not keep:
        return _fail(flags, "Specify at least one plugin or skill name to keep.", 2)
    keep_ids = {k.id for k in keep}
    to_disable = [i for i in items if i.id not in keep_ids and _can_disable(i)]
    res = (apply_action(to_disable, "disable", state_dir=flags["sandbox"], user_home=flags["user_home"])
           if to_disable else {"ok": True, "results": []})
    changed = sum(record["ok"] for record in res["results"])
    _show_json(res, flags, f"Kept {len(keep)} items. Disabled {changed} of {len(to_disable)} others.")
    return 0 if res["ok"] else 1


def _ambiguous(items: list[DiscoveredItem], names: list[str]) -> bool:
    """True when a name to remove matches several items and one is a provider-native plugin."""
    for target in names:
        matches = _match_items(items, [target])
        if len(matches) > 1 and any(item.item_type == "native_plugin" for item in matches):
            return True
    return False


def _act(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    if first == "remove" and not flags["yes"]:
        return _fail(flags, "Specify --yes to remove the named items.", 3, "CONFIRMATION_REQUIRED")
    items = discover_all(sandbox=flags["sandbox"], user_home=flags["user_home"])
    if first == "remove" and _ambiguous(items, rest):
        return _fail(flags, "Use the exact provider-qualified item ID for an ambiguous name.", 2, "AMBIGUOUS_TARGET")
    chosen = _match_items(items, rest)
    if not chosen:
        return _fail(flags, f"No matching items found for: {rest}", 2)
    res = apply_action(chosen, first, backup_root=flags["out"], state_dir=flags["sandbox"], user_home=flags["user_home"])
    _show_json(res, flags, f"Action '{first}' complete. ok={res.get('ok')}")
    return 0 if res.get("ok") else 1


def _undo(first: str, rest: list[str], flags: dict[str, Any]) -> int:
    res = undo_operation(op_id=rest[0] if rest else None, state_dir=flags["sandbox"])
    _show_json(res, flags, f"Undo: {res}")
    return 0 if res.get("ok") else 1


_COMMANDS = {
    "-h": _help, "--help": _help, "help": _help,
    "--man": _man, "man": _man, "manual": _man,
    "agent-spec": _spec, "spec": _spec, "tui": _tui,
    "install-icon": _install_icon, "setup-icon": _install_icon, "ensure-icon": _ensure_icon,
    "self-check": _self_check, "practice-setup": _practice,
    "show": _show, "analytics": _show, "save": _save, "export": _save,
    "keep-only": _keep_only, "backup": _act, "disable": _act, "pause": _act, "remove": _act, "undo": _undo,
}
_PHRASES = {
    "list plugins": _list_plugins, "check plugins": _list_plugins, "plugins": _list_plugins,
    "list skills": _list_skills, "check skills": _list_skills, "skills": _list_skills,
}


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    pos, flags = _extract_flags(raw)
    if "--help" in pos or "-h" in pos:
        pos = ["help"]
    if not pos:
        if _no_tty(flags):
            print_help()
            return 0
        return run_tui(sandbox=flags["sandbox"], user_home=flags["user_home"])
    first = pos[0].lstrip("/").lower()
    rest = pos[1:]
    joined = " ".join([first] + [r.lower() for r in rest])
    handler = _COMMANDS.get(first) or _PHRASES.get(joined)
    if handler is None:
        print(f"Unknown command: {' '.join(pos)}. Run 'psua --help' for clear examples.")
        return 2
    return handler(first, rest, flags)
