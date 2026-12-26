"""Deduplicated, cached, abortable JSONL usage analytics with Per-AI-Provider breakdown."""

from __future__ import annotations

import csv
import json
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fieldkit.core import heldfile

from .discovery import AGENT_LABELS, ALL_AGENTS, DiscoveredItem, ProgressCallback, ScanAborted, build_agent_roots, resolve_user_home
from .pricing import REFERENCE_PRICE_SOURCES, estimate_api_value_usd, estimate_plugin_overhead_usd, load_pricing
from .timeparse import TimeWindow, build_horizon_ladder, describe_period, parse_window

# In-memory file cache keyed by str(path) -> (mtime_ns, size, parsed_events_or_turns)
_LOG_FILE_CACHE: dict[str, tuple[int, int, list[Any]]] = {}


@dataclass
class WindowStats:
    window: str
    seconds: int
    measured_calls: int = 0
    priced_calls: int = 0
    unpriced_calls: int = 0
    measured_input_tokens: int = 0
    measured_output_tokens: int = 0
    measured_cache_read_tokens: int = 0
    measured_cache_write_tokens: int = 0
    measured_cost_usd: float = 0.0
    estimated_activity_turns: int = 0
    estimated_overhead_tokens: int = 0
    estimated_overhead_cost_usd: float = 0.0
    by_agent: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_iso_ts(val: Any) -> float | None:
    if not isinstance(val, str) or not val:
        return None
    try:
        s = val.replace("Z", "+00:00")
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def _collect_log_files(sandbox: Path | None = None, user_home: Path | None = None) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Return (measured_token_logs, activity_transcript_logs) across all 6 AI applications."""
    home = sandbox.resolve() if sandbox else resolve_user_home(user_home)
    measured: list[tuple[str, Path]] = []
    activity: list[tuple[str, Path]] = []

    claude_proj = home / ".claude" / "projects"
    if claude_proj.exists():
        for p in claude_proj.rglob("*.jsonl"):
            measured.append(("claude-code", p))

    # Claude Desktop local session logs (Windows Claude-Data, AppData, macOS, Linux)
    for agent, root in build_agent_roots(user_home=user_home, sandbox=sandbox):
        if agent == "claude-desktop" and root.exists():
            sess_dir = root / "claude-code-sessions"
            if sess_dir.exists():
                for p in sess_dir.rglob("*.jsonl"):
                    measured.append(("claude-desktop", p))

    codex_sess = home / ".codex" / "sessions"
    if codex_sess.exists():
        for p in codex_sess.rglob("*.jsonl"):
            measured.append(("codex", p))

    for agent, brain_root in (
        ("antigravity-ide", home / ".gemini" / "antigravity" / "brain"),
        ("agy-cli", home / ".gemini" / "antigravity-cli" / "brain"),
    ):
        if brain_root.exists():
            for p in brain_root.glob("*/.system_generated/logs/transcript.jsonl"):
                activity.append((agent, p))

    if sandbox:
        extra = home / "usage_logs"
        if extra.exists():
            for p in extra.rglob("*.jsonl"):
                measured.append((p.stem.split("_")[0], p))
    return measured, activity


@dataclass(frozen=True)
class UsageRecord:
    key: tuple[Any, ...]
    timestamp: float
    agent: str
    model: str
    tokens: tuple[int, int, int, int]

    def preference(self) -> tuple[bool, int, int, float]:
        return bool(self.model), sum(self.tokens), self.tokens[1], -self.timestamp


def _token_count(value: Any) -> int:
    return max(0, value) if type(value) is int else 0


def _parse_single_log_file(agent: str, fpath: Path) -> list[UsageRecord]:
    """Cache parsed usage independently of the reference pricing table."""
    path = str(fpath.resolve())
    key = f"usage::{agent}::{path}"
    try:
        stat = fpath.stat()
    except OSError:
        return []
    cached = _LOG_FILE_CACHE.get(key)
    if cached and cached[:2] == (stat.st_mtime_ns, stat.st_size):
        return cached[2]

    records: list[UsageRecord] = []
    session_id = path
    model_context = ""
    try:
        with fpath.open(encoding="utf-8", errors="replace") as fh:
            for line_number, line in enumerate(fh, 1):
                if not any(marker in line for marker in ('"usage"', '"token_count"', '"session_meta"', '"turn_context"')):
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                payload = event.get("payload")
                event_type = event.get("type")
                if isinstance(payload, dict):
                    if event_type == "session_meta":
                        session_id = str(payload.get("id") or path)
                        continue
                    if event_type == "turn_context":
                        model_context = str(payload.get("model") or "")
                        continue

                timestamp = _parse_iso_ts(event.get("timestamp"))
                if timestamp is None:
                    continue
                message = event.get("message")
                if isinstance(message, dict) and isinstance(message.get("usage"), dict):
                    usage = message["usage"]
                    model = str(message.get("model") or "")
                    if model == "<synthetic>":
                        continue
                    event_id = message.get("id") or event.get("uuid") or (path, line_number)
                    token_fields = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    tokens = tuple(_token_count(usage.get(field)) for field in token_fields)
                    if any(tokens):
                        records.append(UsageRecord(("claude", str(event_id)), timestamp, agent, model, tokens))
                    continue

                if event_type != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
                    continue
                info = payload.get("info")
                if not isinstance(info, dict) or not isinstance(info.get("last_token_usage"), dict):
                    continue
                usage = info["last_token_usage"]
                total_input = _token_count(usage.get("input_tokens"))
                cached_input = min(total_input, _token_count(usage.get("cached_input_tokens")))
                cache_writes = min(total_input - cached_input, _token_count(usage.get("cache_write_input_tokens")))
                tokens = (
                    total_input - cached_input - cache_writes,
                    _token_count(usage.get("output_tokens")),
                    cached_input,
                    cache_writes,
                )
                if not any(tokens):
                    continue
                cumulative = info.get("total_token_usage")
                totals = (
                    tuple(sorted((field, count) for field, count in cumulative.items() if type(count) is int))
                    if isinstance(cumulative, dict) else ()
                )
                if totals and any(count > 0 for _, count in totals):
                    record_key = ("codex", session_id, totals)
                else:
                    record_key = ("codex", session_id, event.get("timestamp"), tokens)
                model = str(payload.get("model") or info.get("model") or model_context)
                records.append(UsageRecord(record_key, timestamp, agent, model, tokens))
    except OSError:
        return []

    _LOG_FILE_CACHE[key] = (stat.st_mtime_ns, stat.st_size, records)
    return records


def compute_analytics(
    items: list[DiscoveredItem],
    window_spec: str = "24h",
    sandbox: Path | None = None,
    user_home: Path | None = None,
    include_ladder: bool = False,
    progress: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Compute deduplicated MEASURED API value + Per-Provider breakdown across all 6 AI apps."""
    t0 = time.monotonic()
    now_ts = time.time()
    pricing = load_pricing()
    primary = parse_window(window_spec)
    windows: list[TimeWindow] = [primary]
    if include_ladder:
        seen = {primary.seconds}
        for w in build_horizon_ladder():
            if w.seconds not in seen:
                windows.append(w)
                seen.add(w.seconds)

    max_sec = max(w.seconds for w in windows)
    min_cutoff = now_ts - max_sec

    dedup_events: dict[tuple[Any, ...], UsageRecord] = {}
    activity_turns_ts: list[tuple[float, str]] = []
    log_files, transcript_files = _collect_log_files(sandbox=sandbox, user_home=user_home)
    total_files = max(1, len(log_files) + len(transcript_files))

    for idx, (agent, fpath) in enumerate(log_files, start=1):
        label = AGENT_LABELS.get(agent, agent)
        if progress and (idx == 1 or idx % 15 == 0 or idx == len(log_files)):
            cont = progress(label, f"Reading {label} usage history ({idx}/{len(log_files)})", time.monotonic() - t0, idx, total_files)
            if cont is False:
                raise ScanAborted()
        try:
            if fpath.stat().st_mtime < min_cutoff:
                continue
        except Exception:
            continue

        for record in _parse_single_log_file(agent, fpath):
            if record.timestamp > now_ts:
                continue
            previous = dedup_events.get(record.key)
            if previous is None or record.preference() > previous.preference():
                timestamp = min(previous.timestamp, record.timestamp) if previous else record.timestamp
                owner = previous.agent if previous else record.agent
                dedup_events[record.key] = UsageRecord(record.key, timestamp, owner, record.model, record.tokens)
            elif record.timestamp < previous.timestamp:
                dedup_events[record.key] = UsageRecord(
                    previous.key, record.timestamp, previous.agent, previous.model, previous.tokens
                )

    base_idx = len(log_files)
    for j, (agent, tpath) in enumerate(transcript_files, start=1):
        label = AGENT_LABELS.get(agent, agent)
        if progress and (j == 1 or j % 10 == 0 or j == len(transcript_files)):
            cont = progress(label, f"Checking {label} conversations ({j}/{len(transcript_files)})", time.monotonic() - t0, base_idx + j, total_files)
            if cont is False:
                raise ScanAborted()
        try:
            st_stat = tpath.stat()
            if st_stat.st_mtime < min_cutoff:
                continue
            ckey = f"tr::{tpath}"
            cached_tr = _LOG_FILE_CACHE.get(ckey)
            if cached_tr and cached_tr[0] == st_stat.st_mtime_ns and cached_tr[1] == st_stat.st_size:
                model_turns = cached_tr[2][0]
            else:
                model_turns = 0
                with tpath.open(encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        if '"model"' in line or '"assistant"' in line:
                            model_turns += 1
                model_turns = max(1, model_turns)
                _LOG_FILE_CACHE[ckey] = (st_stat.st_mtime_ns, st_stat.st_size, [model_turns])
            for _ in range(model_turns):
                activity_turns_ts.append((st_stat.st_mtime, agent))
        except Exception:
            continue

    events = [(record, estimate_api_value_usd(record.model, record.tokens)) for record in dedup_events.values() if record.timestamp >= min_cutoff]
    enabled_items = [i for i in items if i.status == "enabled"]
    est_tokens_per_turn = sum(i.est_context_tokens for i in enabled_items)
    est_monthly_normal_usd = estimate_plugin_overhead_usd(est_tokens_per_turn, 3000, pricing=pricing)

    # Pre-build per-provider inventory summary (always lists all 6 AI applications!)
    providers_summary: dict[str, dict[str, Any]] = {}
    roots_map: dict[str, bool] = {ag: False for ag in ALL_AGENTS}
    for ag, rpath in build_agent_roots(user_home=user_home, sandbox=sandbox):
        if rpath.exists():
            roots_map[ag] = True

    for ag in ALL_AGENTS:
        ag_items = [i for i in items if i.agent == ag]
        ag_on_plugins = [i for i in ag_items if i.kind == "plugin" and i.status == "enabled"]
        ag_on_skills = [i for i in ag_items if i.kind == "skill" and i.status == "enabled"]
        ag_tok = sum(i.est_context_tokens for i in ag_items if i.status == "enabled")
        providers_summary[ag] = {
            "agent": ag,
            "label": AGENT_LABELS[ag],
            "detected": roots_map[ag] or len(ag_items) > 0,
            "plugins_enabled": len(ag_on_plugins),
            "plugins_total": sum(1 for i in ag_items if i.kind == "plugin"),
            "skills_enabled": len(ag_on_skills),
            "skills_total": sum(1 for i in ag_items if i.kind == "skill"),
            "startup_tokens_per_msg": ag_tok,
            "plugin_monthly_usd": estimate_plugin_overhead_usd(ag_tok, 3000, pricing=pricing),
        }

    results: list[dict[str, Any]] = []
    for w in windows:
        cutoff = now_ts - w.seconds
        st = WindowStats(window=w.label, seconds=w.seconds)
        # Initialize all 6 providers in by_agent so every table shows the full per-provider breakdown!
        for ag in ALL_AGENTS:
            st.by_agent[ag] = {
                "label": AGENT_LABELS[ag],
                "calls": 0,
                "priced_calls": 0,
                "unpriced_calls": 0,
                "activity_turns": 0,
                "tokens": 0,
                "cost_usd": 0.0,
                "plugin_overhead_usd": 0.0,
                "source": "MEASURED" if ag in ("claude-code", "codex") else "IDE/DESKTOP",
            }

        for record, usd in events:
            if record.timestamp < cutoff:
                continue
            inp, out, cr, cw = record.tokens
            ag_row = st.by_agent.get(record.agent)
            if ag_row is None:
                continue
            st.measured_calls += 1
            st.measured_input_tokens += inp
            st.measured_output_tokens += out
            st.measured_cache_read_tokens += cr
            st.measured_cache_write_tokens += cw
            ag_row["calls"] += 1
            ag_row["activity_turns"] += 1
            ag_row["tokens"] += sum(record.tokens)
            ag_row["source"] = "MEASURED"
            if usd is None:
                st.unpriced_calls += 1
                ag_row["unpriced_calls"] += 1
            else:
                st.priced_calls += 1
                ag_row["priced_calls"] += 1
                ag_row["cost_usd"] += usd

        extra_turns = 0
        for ts, ag in activity_turns_ts:
            if cutoff <= ts <= now_ts:
                extra_turns += 1
                if ag in st.by_agent:
                    st.by_agent[ag]["activity_turns"] += 1

        st.estimated_activity_turns = st.measured_calls + extra_turns
        total_ov = 0.0
        for ag in ALL_AGENTS:
            ag_tok = providers_summary[ag]["startup_tokens_per_msg"]
            ag_turns = st.by_agent[ag]["activity_turns"]
            st.estimated_overhead_tokens += ag_tok * ag_turns
            ag_ov = estimate_plugin_overhead_usd(ag_tok, ag_turns, pricing=pricing)
            st.by_agent[ag]["plugin_overhead_usd"] = ag_ov
            total_ov += ag_ov
        st.estimated_overhead_cost_usd = round(total_ov, 4)
        st.measured_cost_usd = round(sum(row["cost_usd"] for row in st.by_agent.values()), 8)
        for row in st.by_agent.values():
            row["cost_usd"] = round(row["cost_usd"], 8)
        results.append(st.to_dict())

    # Populate primary-window spend into providers_summary for the Main Menu dashboard
    prim_by_agent = results[0]["by_agent"] if results else {}
    for ag in ALL_AGENTS:
        providers_summary[ag]["window_calls"] = prim_by_agent.get(ag, {}).get("calls", 0)
        providers_summary[ag]["window_priced_calls"] = prim_by_agent.get(ag, {}).get("priced_calls", 0)
        providers_summary[ag]["window_unpriced_calls"] = prim_by_agent.get(ag, {}).get("unpriced_calls", 0)
        providers_summary[ag]["window_turns"] = prim_by_agent.get(ag, {}).get("activity_turns", 0)
        providers_summary[ag]["window_cost_usd"] = prim_by_agent.get(ag, {}).get("cost_usd", 0.0)
        providers_summary[ag]["window_plugin_overhead_usd"] = prim_by_agent.get(ag, {}).get("plugin_overhead_usd", 0.0)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "primary_window": primary.label,
        "billing": {"actual_paid_usd": None, "source": None},
        "api_estimate": {
            "currency": "USD",
            "basis": "Published standard text token rates; Claude cache writes modeled at 5 minutes.",
            "rates_checked": "2026-12-16",
            "sources": REFERENCE_PRICE_SOURCES,
        },
        "plugin_overhead": {"basis": "Inventory scenario, 95% cache reads and 5% writes. Do not add to API value."},
        "summary": {
            "total_items": len(items),
            "enabled_plugins": sum(1 for i in items if i.kind == "plugin" and i.status == "enabled"),
            "enabled_skills": sum(1 for i in items if i.kind == "skill" and i.status == "enabled"),
            "disabled_or_paused": sum(1 for i in items if i.status in ("disabled", "paused")),
            "builtin_skills": sum(1 for i in items if i.status == "builtin"),
            "est_context_tokens_per_turn": est_tokens_per_turn,
            "est_plugin_monthly_normal_usd": est_monthly_normal_usd,
        },
        "providers": providers_summary,
        "windows": results,
        "items": [i.to_dict() for i in items],
    }


def format_api_estimate(value: float, priced_calls: int) -> str:
    if not priced_calls:
        return "Unavailable"
    if 0 < value < .01:
        return "< $0.01"
    return f"${value:,.2f}"


REPORT_FORMATS = {
    "md": "Markdown (.md) - formatted report",
    "txt": "Plain text (.txt) - open in any text editor",
    "csv": "Spreadsheet (.csv) - open in Excel or similar",
    "json": "Structured data (.json) - complete data for tools",
}


def summarize_report(report: dict[str, Any]) -> dict[str, Any]:
    """Project a report to the small, provider-independent contract for automation."""
    windows = []
    for window in report.get("windows", []):
        apps = {}
        for app, row in window.get("by_agent", {}).items():
            apps[app] = {
                "records": row["calls"],
                "priced_records": row["priced_calls"],
                "api_value_usd": row["cost_usd"] if row["priced_calls"] else None,
            }
        windows.append({
            "period": window["window"],
            "seconds": window["seconds"],
            "records": window["measured_calls"],
            "priced_records": window["priced_calls"],
            "api_value_usd": window["measured_cost_usd"] if window["priced_calls"] else None,
            "by_app": apps,
        })
    return {
        "scope": "usage_summary",
        "generated_at": report.get("generated_at"),
        "primary_period": report.get("primary_window"),
        "actual_paid_usd": report.get("billing", {}).get("actual_paid_usd"),
        "currency": report.get("api_estimate", {}).get("currency", "USD"),
        "rates_checked": report.get("api_estimate", {}).get("rates_checked"),
        "windows": windows,
    }


def _csv_value(value: Any) -> Any:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _write_csv_report(report: dict[str, Any], stream: Any) -> None:
    """Write typed rows for totals, usage by app, inventory, and price references."""
    writer = csv.DictWriter(stream, fieldnames=[
        "window", "measured_calls", "api_value_usd", "est_plugin_overhead_tokens",
        "est_plugin_overhead_usd", "priced_calls", "unpriced_calls", "actual_paid_usd",
        "record_type", "selected_window", "generated_at", "app", "activity_turns",
        "tokens", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
        "kind", "name", "status", "monthly_scenario_usd", "price_source", "pricing_basis",
    ])
    writer.writeheader()
    common = {"selected_window": report.get("primary_window"), "generated_at": report.get("generated_at")}

    def write(record_type: str, **values: Any) -> None:
        writer.writerow({**common, "record_type": record_type, **{key: _csv_value(value) for key, value in values.items()}})

    for window in report.get("windows", []):
        write(
            "window_total", window=window["window"], measured_calls=window["measured_calls"],
            api_value_usd=window["measured_cost_usd"] if window.get("priced_calls") else None,
            est_plugin_overhead_tokens=window["estimated_overhead_tokens"],
            est_plugin_overhead_usd=window["estimated_overhead_cost_usd"],
            priced_calls=window.get("priced_calls", 0), unpriced_calls=window.get("unpriced_calls", 0),
            activity_turns=window.get("estimated_activity_turns"),
            input_tokens=window.get("measured_input_tokens"), output_tokens=window.get("measured_output_tokens"),
            cache_read_tokens=window.get("measured_cache_read_tokens"),
            cache_write_tokens=window.get("measured_cache_write_tokens"),
        )
        for app, row in window.get("by_agent", {}).items():
            write(
                "app_usage", window=window["window"], app=row.get("label", app),
                measured_calls=row["calls"], priced_calls=row.get("priced_calls", 0),
                unpriced_calls=row.get("unpriced_calls", 0),
                api_value_usd=row["cost_usd"] if row.get("priced_calls") else None,
                est_plugin_overhead_usd=row["plugin_overhead_usd"],
                activity_turns=row["activity_turns"], tokens=row["tokens"],
            )
    for item in report.get("items", []):
        write(
            "inventory_item", app=item.get("agent_label", item["agent"]), kind=item["kind"],
            name=item["name"], status=item["status"], tokens=item["est_context_tokens"],
            monthly_scenario_usd=item.get("est_usd_per_month"),
        )
    pricing = report.get("api_estimate", {})
    for name, url in pricing.get("sources", REFERENCE_PRICE_SOURCES).items():
        write("price_reference", name=name, price_source=url, pricing_basis=pricing.get("basis"))


def _report_table(headers: tuple[str, ...], rows: list[tuple[str, ...]], markdown: bool) -> list[str]:
    if markdown:
        def row_line(row: tuple[str, ...]) -> str:
            return "| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in row) + " |"
        return [row_line(headers), row_line(tuple("---" for _ in headers)), *(row_line(row) for row in rows)]
    result = [headers, *rows]
    widths = [max(len(cell) for cell in column) for column in zip(*result)]
    return ["  ".join(cell.replace("\n", " ").ljust(width) for cell, width in zip(row, widths)).rstrip() for row in result]


def _report_text(report: dict[str, Any], markdown: bool) -> str:
    windows = report.get("windows", [])
    primary = windows[0] if windows else {}
    priced = primary.get("priced_calls", 0)
    amount = format_api_estimate(primary.get("measured_cost_usd", 0), priced)
    period = describe_period(report.get("primary_window", "24h"))
    def section(text: str) -> str:
        return f"## {text}" if markdown else text

    def field(label: str, value: str) -> str:
        if markdown:
            return f"**{label}** — {value}"
        return f"{label} — {value}"

    lines = [
        ("# " if markdown else "") + "🦍 Gorilla PSUA — Usage report",
        "",
        field("Period", f"Last {period}"),
        "",
        field("Actual amount paid", "Unavailable (billing data needed)"),
        "",
        field("Estimated API value", f"{amount} USD" if priced else "Unavailable"),
        "",
        field("Records with an estimate", f"{priced:,} of {primary.get('measured_calls', 0):,}"),
        "",
        f"Generated {report.get('generated_at', '')}. PSUA uses published standard text rates "
        "for recorded tokens that it can price. Claude cache writes use the 5-minute reference rate. "
        "See your provider's billing history for amounts paid.",
        "",
        section("Usage by AI app"),
        "",
    ]
    usage_rows = []
    for agent in ALL_AGENTS:
        row = primary.get("by_agent", {}).get(agent, {})
        priced_count = row.get("priced_calls", 0)
        value = format_api_estimate(row.get("cost_usd", 0), priced_count)
        usage_rows.append((AGENT_LABELS[agent], f"{row.get('calls', 0):,}", f"{priced_count:,}", value))
    lines.extend(_report_table(("AI app", "Records", "Records priced", "API estimate (USD)"), usage_rows, markdown))
    if len(windows) > 1:
        lines += ["", section("Compare periods"), "", "These periods overlap. Read each row on its own.", ""]
        period_rows = []
        for row in sorted(windows, key=lambda window: window["seconds"]):
            priced_count = row.get("priced_calls", 0)
            value = format_api_estimate(row["measured_cost_usd"], priced_count)
            period_rows.append((f"Last {describe_period(row['window'])}", f"{row['measured_calls']:,}", f"{priced_count:,}", value))
        lines.extend(_report_table(("Period", "Records", "Records priced", "API estimate (USD)"), period_rows, markdown))
    lines += ["", section("Reference rates"), ""]
    for name, url in report.get("api_estimate", {}).get("sources", REFERENCE_PRICE_SOURCES).items():
        lines.append(f"- [{name}]({url})" if markdown else f"{name} — {url}")
    lines += [
        "",
        section("Plugin and skill inventory"),
        "",
        "The monthly scenario assumes 100 messages per day, 95% cache reads and 5% cache writes. "
        "It uses the current inventory. Keep scenario values separate from the API estimate and from billing.",
        "",
    ]
    inventory_rows = [
        (
            item.get("agent_label", item["agent"]), item["kind"], item["name"], item["status"],
            f"${item.get('est_usd_per_month', 0.0):.3f}/mo", str(item["est_context_tokens"]),
        )
        for item in report.get("items", [])
    ]
    lines.extend(_report_table(
        ("AI app", "Kind", "Name", "Status", "Monthly scenario (USD)", "Startup tokens"), inventory_rows, markdown
    ))
    return "\n".join(lines) + "\n"


def save_report(report: dict[str, Any], out_dir: Path, fmt: str = "md") -> Path:
    """Export a single snapshot in the requested format."""
    fmt = fmt.strip().lower().lstrip(".")
    if fmt not in REPORT_FORMATS:
        raise ValueError(f"Unknown report format '{fmt}'. Choose md, txt, csv, or json.")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    target = out_dir / f"psua_analytics_{stamp}.{fmt}"
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8-sig" if fmt == "csv" else "utf-8", newline="",
            dir=out_dir, prefix=".psua-export-", suffix=".tmp", delete=False,
        ) as stream:
            temporary = Path(stream.name)
            if fmt == "csv":
                _write_csv_report(report, stream)
            elif fmt == "json":
                json.dump(report, stream, ensure_ascii=False, separators=(",", ":"))
                stream.write("\n")
            else:
                stream.write(_report_text(report, markdown=fmt == "md"))
        heldfile.replace(temporary, target)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink(missing_ok=True)
    return target
