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


def _add_logs(pairs: list[tuple[str, Path]], agent: str, root: Path, pattern: str = "*.jsonl") -> None:
    """Append every log below `root` that matches `pattern` (nothing when the folder is missing)."""
    if root.exists():
        pairs.extend((agent, p) for p in root.rglob(pattern))


def _collect_log_files(sandbox: Path | None = None, user_home: Path | None = None) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Return (measured_token_logs, activity_transcript_logs) across all 6 AI applications."""
    home = sandbox.resolve() if sandbox else resolve_user_home(user_home)
    measured: list[tuple[str, Path]] = []
    activity: list[tuple[str, Path]] = []
    _add_logs(measured, "claude-code", home / ".claude" / "projects")
    # Claude Desktop local session logs (Windows Claude-Data, AppData, macOS, Linux)
    for agent, root in build_agent_roots(user_home=user_home, sandbox=sandbox):
        if agent == "claude-desktop":
            _add_logs(measured, agent, root / "claude-code-sessions")
    _add_logs(measured, "codex", home / ".codex" / "sessions")
    for agent, brain_root in (
        ("antigravity-ide", home / ".gemini" / "antigravity" / "brain"),
        ("agy-cli", home / ".gemini" / "antigravity-cli" / "brain"),
    ):
        if brain_root.exists():
            activity.extend((agent, p) for p in brain_root.glob("*/.system_generated/logs/transcript.jsonl"))
    if sandbox:
        extra = home / "usage_logs"
        if extra.exists():
            measured.extend((p.stem.split("_")[0], p) for p in extra.rglob("*.jsonl"))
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


_MARKERS = ('"usage"', '"token_count"', '"session_meta"', '"turn_context"')
_TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def _usage_event(line: str) -> dict | None:
    """The JSON event of a log line that can carry usage or context, else None."""
    if not any(marker in line for marker in _MARKERS):
        return None
    try:
        event = json.loads(line)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


def _context_event(event: dict, ctx: dict[str, str]) -> bool:
    """True when the event only sets the session id or the model of what follows."""
    payload = event.get("payload")
    if not isinstance(payload, dict):
        return False
    kind = event.get("type")
    if kind == "session_meta":
        ctx["session"] = str(payload.get("id") or ctx["path"])
        return True
    if kind == "turn_context":
        ctx["model"] = str(payload.get("model") or "")
        return True
    return False


def _claude_record(event: dict, message: dict, agent: str, path: str, line_number: int, timestamp: float) -> UsageRecord | None:
    model = str(message.get("model") or "")
    if model == "<synthetic>":
        return None
    event_id = message.get("id") or event.get("uuid") or (path, line_number)
    tokens = tuple(_token_count(message["usage"].get(field)) for field in _TOKEN_FIELDS)
    return UsageRecord(("claude", str(event_id)), timestamp, agent, model, tokens) if any(tokens) else None


def _codex_tokens(usage: dict) -> tuple[int, int, int, int]:
    total_input = _token_count(usage.get("input_tokens"))
    cached_input = min(total_input, _token_count(usage.get("cached_input_tokens")))
    cache_writes = min(total_input - cached_input, _token_count(usage.get("cache_write_input_tokens")))
    return (total_input - cached_input - cache_writes, _token_count(usage.get("output_tokens")), cached_input, cache_writes)


def _codex_key(info: dict, event: dict, session_id: str, tokens: tuple) -> tuple:
    cumulative = info.get("total_token_usage")
    totals = tuple(sorted((f, c) for f, c in cumulative.items() if type(c) is int)) if isinstance(cumulative, dict) else ()
    if totals and any(count > 0 for _, count in totals):
        return ("codex", session_id, totals)
    return ("codex", session_id, event.get("timestamp"), tokens)


def _codex_record(event: dict, agent: str, ctx: dict[str, str], timestamp: float) -> UsageRecord | None:
    payload = event.get("payload")
    if event.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
        return None
    info = payload.get("info")
    if not isinstance(info, dict) or not isinstance(info.get("last_token_usage"), dict):
        return None
    tokens = _codex_tokens(info["last_token_usage"])
    if not any(tokens):
        return None
    model = str(payload.get("model") or info.get("model") or ctx["model"])
    return UsageRecord(_codex_key(info, event, ctx["session"], tokens), timestamp, agent, model, tokens)


def _record_of(event: dict, agent: str, ctx: dict[str, str], line_number: int) -> UsageRecord | None:
    timestamp = _parse_iso_ts(event.get("timestamp"))
    if timestamp is None:
        return None
    message = event.get("message")
    if isinstance(message, dict) and isinstance(message.get("usage"), dict):
        return _claude_record(event, message, agent, ctx["path"], line_number, timestamp)
    return _codex_record(event, agent, ctx, timestamp)


def _read_records(fpath: Path, agent: str, path: str) -> list[UsageRecord]:
    ctx = {"path": path, "session": path, "model": ""}
    records: list[UsageRecord] = []
    with fpath.open(encoding="utf-8", errors="replace") as fh:
        for line_number, line in enumerate(fh, 1):
            event = _usage_event(line)
            if event is None or _context_event(event, ctx):
                continue
            record = _record_of(event, agent, ctx, line_number)
            if record is not None:
                records.append(record)
    return records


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
    try:
        records = _read_records(fpath, agent, path)
    except OSError:
        return []
    _LOG_FILE_CACHE[key] = (stat.st_mtime_ns, stat.st_size, records)
    return records


def _windows_for(window_spec: str, include_ladder: bool) -> tuple[TimeWindow, list[TimeWindow]]:
    primary = parse_window(window_spec)
    windows: list[TimeWindow] = [primary]
    if include_ladder:
        seen = {primary.seconds}
        for w in build_horizon_ladder():
            if w.seconds not in seen:
                windows.append(w)
                seen.add(w.seconds)
    return primary, windows


def _tick(progress: ProgressCallback | None, label: str, text: str, idx: int, n: int, step: int, t0: float, done: int, total: int) -> None:
    """Tell the progress callback now and then; it may ask to stop."""
    if progress and (idx == 1 or idx % step == 0 or idx == n):
        if progress(label, f"{text} ({idx}/{n})", time.monotonic() - t0, done, total) is False:
            raise ScanAborted()


def _merge_record(dedup: dict[tuple[Any, ...], UsageRecord], record: UsageRecord) -> None:
    previous = dedup.get(record.key)
    if previous is None or record.preference() > previous.preference():
        stamp = min(previous.timestamp, record.timestamp) if previous else record.timestamp
        owner = previous.agent if previous else record.agent
        dedup[record.key] = UsageRecord(record.key, stamp, owner, record.model, record.tokens)
    elif record.timestamp < previous.timestamp:
        dedup[record.key] = UsageRecord(previous.key, record.timestamp, previous.agent, previous.model, previous.tokens)


def _fresh(fpath: Path, min_cutoff: float) -> bool:
    try:
        return fpath.stat().st_mtime >= min_cutoff
    except Exception:
        return False


def _load_events(log_files: list[tuple[str, Path]], progress: ProgressCallback | None, t0: float, total: int,
                 min_cutoff: float, now_ts: float) -> dict[tuple[Any, ...], UsageRecord]:
    dedup: dict[tuple[Any, ...], UsageRecord] = {}
    for idx, (agent, fpath) in enumerate(log_files, start=1):
        label = AGENT_LABELS.get(agent, agent)
        _tick(progress, label, f"Reading {label} usage history", idx, len(log_files), 15, t0, idx, total)
        if not _fresh(fpath, min_cutoff):
            continue
        for record in _parse_single_log_file(agent, fpath):
            if record.timestamp <= now_ts:
                _merge_record(dedup, record)
    return dedup


def _model_turns(tpath: Path, st: Any) -> int:
    ckey = f"tr::{tpath}"
    cached = _LOG_FILE_CACHE.get(ckey)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2][0]
    with tpath.open(encoding="utf-8", errors="ignore") as fh:
        turns = max(1, sum(1 for line in fh if '"model"' in line or '"assistant"' in line))
    _LOG_FILE_CACHE[ckey] = (st.st_mtime_ns, st.st_size, [turns])
    return turns


def _activity_turns(transcripts: list[tuple[str, Path]], progress: ProgressCallback | None, t0: float,
                    base_idx: int, total: int, min_cutoff: float) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for j, (agent, tpath) in enumerate(transcripts, start=1):
        label = AGENT_LABELS.get(agent, agent)
        _tick(progress, label, f"Checking {label} conversations", j, len(transcripts), 10, t0, base_idx + j, total)
        try:
            st = tpath.stat()
            if st.st_mtime >= min_cutoff:
                out.extend([(st.st_mtime, agent)] * _model_turns(tpath, st))
        except Exception:
            continue
    return out


def _roots_found(user_home: Path | None, sandbox: Path | None) -> dict[str, bool]:
    found = {ag: False for ag in ALL_AGENTS}
    for ag, rpath in build_agent_roots(user_home=user_home, sandbox=sandbox):
        if rpath.exists():
            found[ag] = True
    return found


def _provider_row(ag: str, items: list[DiscoveredItem], root_found: bool, pricing: Any) -> dict[str, Any]:
    ag_items = [i for i in items if i.agent == ag]
    on = [i for i in ag_items if i.status == "enabled"]
    tokens = sum(i.est_context_tokens for i in on)
    return {
        "agent": ag,
        "label": AGENT_LABELS[ag],
        "detected": root_found or len(ag_items) > 0,
        "plugins_enabled": sum(1 for i in on if i.kind == "plugin"),
        "plugins_total": sum(1 for i in ag_items if i.kind == "plugin"),
        "skills_enabled": sum(1 for i in on if i.kind == "skill"),
        "skills_total": sum(1 for i in ag_items if i.kind == "skill"),
        "startup_tokens_per_msg": tokens,
        "plugin_monthly_usd": estimate_plugin_overhead_usd(tokens, 3000, pricing=pricing),
    }


def _blank_agent_row(ag: str) -> dict[str, Any]:
    return {
        "label": AGENT_LABELS[ag], "calls": 0, "priced_calls": 0, "unpriced_calls": 0, "activity_turns": 0,
        "tokens": 0, "cost_usd": 0.0, "plugin_overhead_usd": 0.0,
        "source": "MEASURED" if ag in ("claude-code", "codex") else "IDE/DESKTOP",
    }


def _count_call(st: WindowStats, ag_row: dict[str, Any], record: UsageRecord, usd: float | None) -> None:
    inp, out, cr, cw = record.tokens
    st.measured_calls += 1
    st.measured_input_tokens += inp
    st.measured_output_tokens += out
    st.measured_cache_read_tokens += cr
    st.measured_cache_write_tokens += cw
    ag_row["calls"] += 1
    ag_row["activity_turns"] += 1
    ag_row["tokens"] += sum(record.tokens)
    ag_row["source"] = "MEASURED"
    priced = "priced_calls" if usd is not None else "unpriced_calls"
    ag_row[priced] += 1
    setattr(st, priced, getattr(st, priced) + 1)
    ag_row["cost_usd"] += usd or 0.0


def _apply_overhead(st: WindowStats, providers: dict[str, dict[str, Any]], pricing: Any) -> None:
    total_ov = 0.0
    for ag in ALL_AGENTS:
        ag_tok = providers[ag]["startup_tokens_per_msg"]
        ag_turns = st.by_agent[ag]["activity_turns"]
        st.estimated_overhead_tokens += ag_tok * ag_turns
        ag_ov = estimate_plugin_overhead_usd(ag_tok, ag_turns, pricing=pricing)
        st.by_agent[ag]["plugin_overhead_usd"] = ag_ov
        total_ov += ag_ov
    st.estimated_overhead_cost_usd = round(total_ov, 4)


def _window_stats(w: TimeWindow, events: list, turns: list[tuple[float, str]], now_ts: float,
                  providers: dict[str, dict[str, Any]], pricing: Any) -> dict[str, Any]:
    cutoff = now_ts - w.seconds
    st = WindowStats(window=w.label, seconds=w.seconds)
    for ag in ALL_AGENTS:  # every table shows the full per-provider breakdown
        st.by_agent[ag] = _blank_agent_row(ag)
    for record, usd in events:
        if record.timestamp >= cutoff and record.agent in st.by_agent:
            _count_call(st, st.by_agent[record.agent], record, usd)
    extra = [ag for ts, ag in turns if cutoff <= ts <= now_ts]
    for ag in extra:
        if ag in st.by_agent:
            st.by_agent[ag]["activity_turns"] += 1
    st.estimated_activity_turns = st.measured_calls + len(extra)
    _apply_overhead(st, providers, pricing)
    st.measured_cost_usd = round(sum(row["cost_usd"] for row in st.by_agent.values()), 8)
    for row in st.by_agent.values():
        row["cost_usd"] = round(row["cost_usd"], 8)
    return st.to_dict()


def _add_window_spend(providers: dict[str, dict[str, Any]], results: list[dict[str, Any]]) -> None:
    """Put primary-window spend into the provider summary for the Main Menu dashboard."""
    by_agent = results[0]["by_agent"] if results else {}
    for ag in ALL_AGENTS:
        row = by_agent.get(ag, {})
        providers[ag]["window_calls"] = row.get("calls", 0)
        providers[ag]["window_priced_calls"] = row.get("priced_calls", 0)
        providers[ag]["window_unpriced_calls"] = row.get("unpriced_calls", 0)
        providers[ag]["window_turns"] = row.get("activity_turns", 0)
        providers[ag]["window_cost_usd"] = row.get("cost_usd", 0.0)
        providers[ag]["window_plugin_overhead_usd"] = row.get("plugin_overhead_usd", 0.0)


def _items_summary(items: list[DiscoveredItem], tokens: int, monthly: float) -> dict[str, Any]:
    return {
        "total_items": len(items),
        "enabled_plugins": sum(1 for i in items if i.kind == "plugin" and i.status == "enabled"),
        "enabled_skills": sum(1 for i in items if i.kind == "skill" and i.status == "enabled"),
        "disabled_or_paused": sum(1 for i in items if i.status in ("disabled", "paused")),
        "builtin_skills": sum(1 for i in items if i.status == "builtin"),
        "est_context_tokens_per_turn": tokens,
        "est_plugin_monthly_normal_usd": monthly,
    }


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
    primary, windows = _windows_for(window_spec, include_ladder)
    min_cutoff = now_ts - max(w.seconds for w in windows)
    log_files, transcript_files = _collect_log_files(sandbox=sandbox, user_home=user_home)
    total_files = max(1, len(log_files) + len(transcript_files))
    dedup = _load_events(log_files, progress, t0, total_files, min_cutoff, now_ts)
    turns = _activity_turns(transcript_files, progress, t0, len(log_files), total_files, min_cutoff)
    events = [(r, estimate_api_value_usd(r.model, r.tokens)) for r in dedup.values() if r.timestamp >= min_cutoff]
    est_tokens_per_turn = sum(i.est_context_tokens for i in items if i.status == "enabled")
    found = _roots_found(user_home, sandbox)
    providers = {ag: _provider_row(ag, items, found[ag], pricing) for ag in ALL_AGENTS}
    results = [_window_stats(w, events, turns, now_ts, providers, pricing) for w in windows]
    _add_window_spend(providers, results)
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
        "summary": _items_summary(items, est_tokens_per_turn, estimate_plugin_overhead_usd(est_tokens_per_turn, 3000, pricing=pricing)),
        "providers": providers,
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
