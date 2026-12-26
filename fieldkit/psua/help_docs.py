"""Color-coded, bite-sized visual guide for ADD/ADHD/Autism/Dyslexia users + AI-agent spec."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

GORILLA = "\U0001f98d"

# Slash commands for Live Suggestions & TAB Autocompletion inside the TUI
SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/menu", "Return to 0. Main Menu (Home dashboard)"),
    ("/back", "Go back to your previous screen"),
    ("/theme", "Choose and save a color theme"),
    ("/list plugins", "Open 1. Plugins (all 6 AI apps + dollar cost)"),
    ("/list skills", "Open 2. Skills (all 6 AI apps + dollar cost)"),
    ("/filter codex", "Show ONLY Codex / ChatGPT plugins & skills"),
    ("/filter claude", "Show ONLY Claude Code plugins & skills"),
    ("/filter antigravity", "Show ONLY Antigravity IDE plugins & skills"),
    ("/filter all", "Show items from ALL 6 AI applications"),
    ("/analytics 10m", "Open 3. Dollar Costs for the last 10 minutes"),
    ("/analytics 30m", "Open 3. Dollar Costs for the last 30 minutes"),
    ("/analytics 1h", "Open 3. Dollar Costs for the last 1 hour"),
    ("/analytics 24h", "Open 3. Dollar Costs for the last 24 hours"),
    ("/analytics 7d", "Open 3. Dollar Costs for the last 7 days"),
    ("/analytics 1mo", "Open 3. Dollar Costs for the last 1 month"),
    ("/analytics 1y", "Open 3. Dollar Costs for the last 1 year"),
    ("/analytics 10y", "Open 3. Dollar Costs across the last 10 years"),
    ("/ladder", "Open 3. Dollar Costs and compare periods"),
    ("/export report", "Choose a file format and destination for the current report"),
    ("/save report", "Open the report export"),
    ("/undo", "Undo your last change and restore items"),
    ("/help", "Open 5. Guide (4 short colored cards)"),
    ("/quit", "Close Gorilla PSUA"),
]

HELP_CARDS: list[dict[str, Any]] = [
    {
        "title": "Find and open things",
        "subtitle": "The highlighted row and its marker show where your keyboard is working.",
        "rows": [
            ("Left / Right", "Switch sections, such as Plugins or Skills."),
            ("Tab / Shift+Tab", "Switch columns when two providers are shown."),
            ("Up / Down or Enter", "Move the highlight or open details for that row."),
            ("Esc or 0", "Go back or return to the Main Menu."),
            ("Ctrl + / Ctrl -", "Make text bigger or smaller, including while saving."),
            ("T", "Choose a theme, then press Enter to apply and save it."),
        ],
    },
    {
        "title": "Mark plugins and skills",
        "subtitle": "Use the checkboxes to choose what to change.",
        "rows": [
            ("Space", "Mark or unmark the highlighted item. [x] means marked."),
            ("A or Ctrl+A", "Mark all changeable items in this column, across pages."),
            ("N", "Clear marks in this section."),
            ("F / Tab", "Choose another provider pair or switch to the other column."),
            ("R", "Review the items to remove. Enter or Esc cancels the review."),
        ],
    },
    {
        "title": "Copy text from the screen",
        "subtitle": "Copy text for a note or message. Your plugin marks stay the same.",
        "rows": [
            ("F2", "Open Copy text. The screen text is selected to start."),
            ("Up / Down", "Choose a single line. A selects all displayed lines again."),
            ("Enter", "Copy the selected text. Paste it into another app with Ctrl+V."),
            ("Ctrl+Shift+A / C", "Select the screen text, then copy it. F2 also works."),
        ],
    },
    {
        "title": "Restore something you changed",
        "subtitle": "Undo can restore local changes. Provider uninstalls require reinstalling.",
        "rows": [
            ("U or Ctrl+Z", "Open Undo from another section."),
            ("Up / Down", "Choose an earlier change. Longer lists scroll as you move."),
            ("Space / A / N", "Mark one change, mark all changes, or clear marks."),
            ("Enter", "Restore the marked changes, or the highlighted change."),
        ],
    },
    {
        "title": "Read costs and save a report",
        "subtitle": "The figures estimate usage. Check your provider for what you were charged.",
        "rows": [
            ("Left / Right", "Open Dollar Costs for the totals by provider and time window."),
            ("P", "Choose a period with Up and Down, then press Enter."),
            ("B / W", "Choose a shorter or longer period, one step at a time."),
            ("L", "Switch between usage by app and a comparison of overlapping periods."),
            ("E or Enter", "Open Export report when it is highlighted. Tab changes the highlighted action."),
            ("Export format", "Choose Markdown, TXT, CSV, JSON, or a compact AI summary."),
            ("B / D / P", "In Plugins or Skills, back up, disable, or pause supported items."),
            ("/ then Tab", "Open the command list and complete the highlighted command."),
        ],
    },
]


def _color_ok() -> bool:
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _c(text: str, code: str, on: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if on else text


def _configure_utf8() -> None:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def format_colored_help(full_manual: bool = False) -> str:
    """Render spaced, color-coded terminal help with the real Unicode Gorilla emoji."""
    _configure_utf8()
    on = _color_ok()
    lines = [
        "",
        _c(f"  {GORILLA}  GORILLA PSUA  -  EASY VISUAL GUIDE  (Antigravity, Gemini, Claude, Codex/ChatGPT)  ", "97;44", on),
        "",
        _c("  1. CLICK TO START (NO TERMINAL NEEDED):", "1;93", on),
        f"     Windows : Double-click {_c('PSUA - Gorilla Plugin Manager', '1;92', on)} on Desktop (shows Gorilla icon in Taskbar!)",
        f"     Mac     : Double-click {_c('PSUA.app', '1;92', on)}",
        f"     Linux   : Double-click {_c('PSUA.desktop', '1;92', on)}",
        "",
        _c("  2. SHORT COMMANDS (Inside app press / + TAB to autocomplete):", "1;93", on),
        f"     {_c('psua /list plugins', '1;96', on)}            -> Plugins across all 6 AI apps + $/month",
        f"     {_c('psua /list skills', '1;96', on)}             -> Skills across all 6 AI apps + $/month",
        f"     {_c('psua /analytics 10m', '1;96', on)}           -> Per-app dollar usage (last 10 minutes)",
        f"     {_c('psua /analytics 24h', '1;96', on)}           -> Per-app dollar usage (last 24 hours)",
        f"     {_c('psua /analytics 10y', '1;96', on)}           -> Per-app dollar usage (last 10 years)",
        f"     {_c('psua export report', '1;96', on)}             -> Export a report with --format md, txt, csv, or json",
        f"     {_c('psua /undo', '1;96', on)}                    -> Restore your last change",
        "",
    ]
    if full_manual:
        for card in HELP_CARDS:
            lines.append(_c(f"  {card['title']}  ", "30;103", on))
            lines.append(_c(f"  {card['subtitle']}", "96", on))
            for k, desc in card["rows"]:
                lines.append(f"    {_c(f'{k:<24}', '1;92', on)}  {desc}")
            lines.append("")
    else:
        lines.append(f"  Tip: Double-click the Desktop Gorilla icon (or type {_c('psua', '1;92', on)}) to open the interactive menu!")
        lines.append("")
    return "\n".join(lines)


def get_agent_spec() -> dict[str, Any]:
    """Return deterministic JSON contract for AI coding agents."""
    return {
        "tool": "psua",
        "version": "1.3.0",
        "portable": True,
        "platforms": ["win32", "darwin", "linux"],
        "supported_agents": [
            "antigravity-ide",
            "agy-cli",
            "gemini-cli",
            "claude-code",
            "claude-desktop",
            "codex",
        ],
        "desktop_launchers": {
            "windows": ["Gorilla PSUA.exe", "PSUA - Gorilla Plugin Manager.lnk", "Start PSUA.bat"],
            "macos": ["PSUA.app", "Start PSUA.command"],
            "linux": ["PSUA.desktop", "Start_PSUA.sh"],
        },
        "headless_flags": [
            "--json",
            "--headless",
            "--yes",
            "--ladder",
            "--summary",
            "--user-home DIR",
            "--sandbox DIR",
            "--out DIR",
            "--format md|txt|csv|json",
        ],
        "report_exports": {
            "formats": ["md", "txt", "csv", "json"],
            "summary": "Use --summary for compact JSON totals by app. Omit --ladder for one period.",
            "stdout": "Use show analytics --json --summary for data, or export report --json --out DIR for the saved path.",
        },
        "exit_codes": {"0": "success", "1": "error", "2": "bad_usage", "3": "findings_or_partial"},
        "commands": [
            "install-icon",
            "list plugins",
            "list skills",
            "check plugins",
            "check skills",
            "show analytics [last <N> <unit>]",
            "export report [period]",
            "save report [period]",
            "backup <id_or_name...>",
            "disable <id_or_name...>",
            "pause <id_or_name...>",
            "remove <id_or_name...>",
            "keep-only <id_or_name...>",
            "undo [op_id]",
            "self-check",
            "practice-setup",
        ],
    }


def print_help() -> None:
    print(format_colored_help(full_manual=False))


def print_man() -> None:
    print(format_colored_help(full_manual=True))


def print_agent_spec() -> None:
    print(json.dumps(get_agent_spec(), indent=2))
