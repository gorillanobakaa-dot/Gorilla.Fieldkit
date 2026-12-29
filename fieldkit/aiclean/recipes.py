# -*- coding: utf-8 -*-
"""
AI.providers.Cleaner - SURGICAL RECIPES and the SAFETY ENGINE (choice "clean slate").

Part 1 (data): for each AI tool whose files are known exactly, WHICH files inside its folders are
conversations, tool output, scratch, caches or app state, and which must never be touched.
Merged from the AI-Profile-Cleaners (Claude, Gemini, Copilot, Gorilla OpenCode, IBM Bob, Kiro,
OpenCode, Qwen), curata_antigravity2.py, curata_codex2.py and the Fieldkit capture map.
Edit the RECIPES table to teach it a new place; no programming needed.

Groups (what the user chooses):
  cache    logs, caches, crash dumps                          (always safe)
  scratch  plans, todos, pasted text, tool output, temp scripts (kept with --keep-scratch)
  history  conversations, transcripts, file history           (the clean slate)
  state    app state that can SIGN YOU OUT or reset settings   (only with --include-state)
  memory   what the agent learned about you and your projects  (only with --include-memory)

Part 2 (logic): every candidate is inspected before it is chosen. It is KEPT when it is or holds:
a link/junction/mount, a folder on another drive, another user's files, a git project (also bare
repositories and worktree .git files), hard-linked or special files, a protected name (keys, logins,
settings, node_modules ...), a credential-looking name, model files, something changed recently,
or something that could not be read. A SQLite database goes with all its -wal/-shm/-journal
companions or not at all; a conversation index goes only together with its conversations.
"""

import errno
import fnmatch
import functools
import glob
import os
import re
import stat
import time
from concurrent.futures import ThreadPoolExecutor

WIN = os.name == "nt"
# Reading folders is mostly waiting for the disk: many readers at once keep an SSD or NVMe busy.
WORKERS = max(4, min(32, (os.cpu_count() or 4) * 4))


LONG = "\\\\?\\"            # the four characters \\?\
LONG_UNC = LONG + "UNC\\"   # \\?\UNC\ for network shares


def ext(path):
    r"""Windows: the \\?\ form of a path, which has no 260-character limit (no setting, no admin needed).
    Used for every path near that limit, so a 300, 500 or 30,000-character path is read like a short one."""
    if WIN and len(path) >= 240 and not path.startswith(LONG):
        p = os.path.abspath(path)
        return LONG_UNC + p[2:] if p.startswith("\\\\") else LONG + p
    return path


def plain(path):
    """The normal spelling again, for the screen, the preview and the log."""
    if path.startswith(LONG_UNC):
        return "\\\\" + path[len(LONG_UNC):]
    return path[len(LONG):] if path.startswith(LONG) else path


class _Deep:
    """A folder entry read through an open parent folder (Linux and macOS paths longer than PATH_MAX)."""

    def __init__(self, parent, name, st):
        self.name, self.path, self._st = name, os.path.join(parent, name), st

    def stat(self, follow_symlinks=False):
        return self._st

    def is_dir(self, follow_symlinks=False):
        return stat.S_ISDIR(self._st.st_mode)

    def is_symlink(self):
        return stat.S_ISLNK(self._st.st_mode)


def _scandir_deep(path):
    """Linux/macOS: open the folders one step at a time, so no single call sees the whole long path."""
    parts = [x for x in path.split(os.sep) if x]
    fd = os.open(os.sep, os.O_RDONLY)
    try:
        for part in parts:
            nfd = os.open(part, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0), dir_fd=fd)
            os.close(fd)
            fd = nfd
        out = []
        for name in os.listdir(fd):
            out.append(_Deep(path, name, os.stat(name, dir_fd=fd, follow_symlinks=False)))
        return out
    finally:
        os.close(fd)


def lstat(path):
    """os.lstat for a path of any length."""
    try:
        return os.lstat(ext(path))
    except OSError as ex:
        if WIN or ex.errno != errno.ENAMETOOLONG:
            raise
    parent, name = os.path.split(path)
    for e in _scandir_deep(parent):
        if e.name == name:
            return e.stat()
    raise FileNotFoundError(path)

ALL = "wlm"
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
GROUPS = ("cache", "scratch", "history", "state", "memory")
DEFAULT_GROUPS = ("cache", "scratch", "history")

ELECTRON_CACHE = ("Cache/*", "Code Cache/*", "GPUCache/*", "GPUPersistentCache/*", "GrShaderCache/*",
                  "DawnGraphiteCache/*", "DawnWebGPUCache/*", "ShaderCache/*", "CachedData/*",
                  "CachedExtensionVSIXs/*", "Crashpad/*", "logs/*", "Shared Dictionary/*", "blob_storage/*",
                  "Service Worker/CacheStorage/*", "Service Worker/ScriptCache/*", "VideoDecodeStats/*")
VSCODE_HISTORY = ("User/workspaceStorage/*", "User/History/*", "Backups/*")
VSCODE_STATE = ("Local Storage", "Session Storage", "User/globalStorage/state.vscdb")
VSCODE_KEEP = ("User/settings.json", "User/keybindings.json", "User/snippets", "User/globalStorage",
               "Local State", "Network", "Preferences", "Partitions", "DIPS", "IndexedDB",
               "credential-user-scope", "app_storage.json", "window_state.json", "extensions")


def desktop(*names):
    """Electron/VS Code style app folder on each system."""
    out = []
    for n in names:
        out += [("w", "{APPDATA}/" + n), ("l", "{XCFG}/" + n), ("m", "{LIB}/Application Support/" + n)]
    return out


def T(*pairs):
    """Temp folders: the user's temp, %LOCALAPPDATA%\\Temp, plus extra env-named ones."""
    return [(ALL, "{TEMP}"), ("w", "{LOCAL}/Temp")] + list(pairs)


def rule(root, group, what, *patterns, leaf=None, together=None, whole=False):
    return dict(root=root, group=group, what=what, patterns=patterns, leaf=leaf, together=together, whole=whole)


def gemini_family(app, label):
    """Antigravity IDE / CLI folders under ~/.gemini (curata_antigravity2 GEMINI_TARGETS)."""
    tag = "conversations-" + label
    return [
        rule(label, "history", "conversations, agent brain and annotations", "conversations/*", "brain/*",
             "annotations/*", "chapter_titles/*", "voice_chats/*", "history.jsonl", together=tag),
        rule(label, "history", "conversation index (goes only together with the conversations)",
             "conversation_summaries.db", "*_summaries_proto.pb", together=tag),
        rule(label, "scratch", "files and projects the agent made in its scratch folder", "scratch/*"),
        rule(label, "scratch", "implicit context and saved terminals", "implicit/*", "persistent_terminals/*"),
        rule(label, "cache", "session caches and marketplaces (first-run files kept)", "cache/*",
             leaf=r"(?!onboarding\.json$|default_project_id\.txt$).+"),
        rule(label, "cache", "logs and crash reports", "log/*", "cli.log", "crashes/*", "*.log"),
        rule(label, "state", "app state (may remember your last session)", "antigravity_state.pbtxt",
             "jetski_state.pbtxt", "orchestrator_state/*"),
        rule(label, "memory", "knowledge items the agent learned", "knowledge/*"),
    ]


def electron_rules(label, history=VSCODE_HISTORY):
    return [rule(label, "cache", "app caches and logs", *ELECTRON_CACHE),
            rule(label, "history", "editor workspace state, local file history and unsaved backups", *history),
            rule(label, "state", "browser-style app storage (can SIGN YOU OUT)", *VSCODE_STATE)]


# --------------------------------------------------------------------------------------------- RECIPES
# roots:  label -> list of (os_mask, template). Tokens as in ai_providers_catalog.py; MOVED_HOMES applies.
# rules:  patterns are relative to the root ("*" = one level; never follows links). leaf = regex on the name.
# keep:   relative paths (globs) never taken, and never taken as part of a bigger folder.
RECIPES = {
    "claude-code": dict(
        roots={"native": [(ALL, "{HOME}/.claude")], "xdg-cache": [(ALL, "{XCACHE}/claude")],
               "temp": T(), "desktop": desktop("Claude", "Claude-3p", "com.anthropic.claudefordesktop")
               + [("w", "{LOCAL}/Claude-Data/claude_*"), ("w", "{LOCAL}/Packages/Claude_*/LocalCache/Roaming/Claude"),
                  ("w", "{LOCAL}/Packages/Claude_*/LocalCache/Local/Claude"),
                  ("w", "{LOCAL}/Packages/Claude_*/LocalCache/LocalLow/Claude")],
               "package": [("w", "{LOCAL}/Packages/Claude_*")], "cli-cache": [("w", "{LOCAL}/claude-cli-nodejs")],
               "desktop-logs": [("w", "{LOCAL}/Claude")]},
        rules=[
            rule("native", "history", "Claude Code conversations and tool history", "projects/*/*.jsonl",
                 "history.jsonl", "file-history/*", "session-env/*", "sessions/*", "shell-snapshots/*", "todos/*", "tasks/*"),
            rule("native", "history", "tool results, subagents, titles and workflows inside each session",
                 "projects/*/*/tool-results/*", "projects/*/*/subagents/*.jsonl", "projects/*/*/subagents/*.meta.json",
                 "projects/*/*/custom-title.json", "projects/*/*/workflows/*"),
            rule("native", "scratch", "plans, pasted text and saved session artifacts", "plans/*", "scratch/*",
                 "scratchpad/*", "paste-cache/*", "projects/*/*/scratchpad/*", "projects/*/*/artifacts/*"),
            rule("native", "cache", "Claude Code caches and diagnostics", "cache/*", "debug/*", "logs/*",
                 "telemetry/*", "statsig/*", "stats-cache.json"),  # telemetry-ok: names another tool's local folder so the cleaner can find it; nothing is sent
            rule("native", "state", "Claude-made backups of your settings", "backups/*"),
            rule("xdg-cache", "cache", "Claude Code staging cache", "staging/*"),
            rule("temp", "scratch", "Claude Code project and session scratchpads", "claude/*/*/scratchpad/*",
                 "claude/*/scratchpad/*", "claude-*/scratchpad/*", "claude/*/*/tasks/*", "claude-*/*/*/scratchpad/*"),
            rule("temp", "scratch", "scripts, patches and working-folder markers Claude wrote to temp",
                 "claude_*.py", "claude_*.ps1", "claude_*.sh", "claude_*.js", "claude_*.patch", "claude-*-cwd"),
            rule("temp", "cache", "Claude session cache", "claude/cache-break-state-*.json"),
            rule("desktop", "cache", "Claude Desktop caches and logs", *ELECTRON_CACHE),
            rule("desktop", "history", "Claude Desktop local coding sessions", "claude-code-sessions/*/*/local_*",
                 "local-agent-mode-sessions/*/*/local_*", "side-session-notes/local_*", leaf=r"local_" + UUID + r"(\.json)?"),
            rule("desktop", "state", "Claude Desktop archived-session index", "claude-code-sessions/*/*/archived-sessions.idx"),
            rule("desktop", "scratch", "Claude Desktop artifacts and preview scratch", "artifacts/*",
                 "git-shadow/scratch/*", "downloads-under-way/*", "Partitions/cowork-file-preview/blob_storage/*",
                 "Partitions/launch-preview-*/blob_storage/*"),
            rule("desktop", "cache", "Claude Desktop preview browser caches",
                 *(["Partitions/cowork-file-preview/" + p for p in ELECTRON_CACHE]
                   + ["Partitions/launch-preview-*/" + p for p in ELECTRON_CACHE])),
            rule("desktop", "cache", "diagnostic queue and performance database", "sentry/queue/*",
                 "declarative_performance_observer.db"),
            rule("package", "cache", "Windows package temporary files", "TempState/*", "AC/Temp/*",
                 "LocalCache/Local/claude-cli-nodejs/Cache/*"),
            rule("cli-cache", "cache", "Claude CLI runtime cache", "Cache/*"),
            rule("desktop-logs", "cache", "Claude Desktop local logs", "logs/*"),
        ],
        keep=[("native", "projects/*/memory", "your project memory"), ("native", "plugins", "installed skills"),
              ("native", "skills", "your skills"), ("native", "agents", "your agents"), ("native", "worktrees", "git worktrees"),
              ("native", "settings*.json", "settings"), ("native", ".credentials.json", "login"),
              ("native", "CLAUDE.md", "your instructions"), ("temp", "claude/bundled-skills", "bundled skills"),
              ("desktop", "IndexedDB", "web app database"), ("desktop", "Local Storage", "login"),
              ("desktop", "local-agent-mode-sessions/skills-plugin", "bundled skills"),
              ("desktop", "local-agent-mode-sessions/*/*/scheduled-tasks.json", "scheduled tasks"),
              ("desktop", "claude-code-sessions/*/*/deleted_*", "sync markers"),
              ("desktop", "claude-code-sessions/*/*/backlog", "queued tasks"), ("desktop", "claude-code", "runtime"),
              ("desktop", "rpm", "managed manifest"), ("desktop", "claude_desktop_config.json", "settings"),
              ("package", "AC/INetCookies", "login cookies")],
    ),
    "openai-codex": dict(
        roots={"native": [(ALL, "{HOME}/.codex")], "db": [(ALL, "{HOME}/.codex")], "temp": T()},
        rules=[
            rule("native", "history", "Codex conversations (rollouts), archive and prompt history",
                 "sessions/*", "archived_sessions/*", "history.jsonl", "session_index.jsonl", "session_index.jsonl.lock",
                 "transcription-history.jsonl", "dictation-history/*", "browser/sessions/*", together="codex-threads"),
            rule("db", "history", "Codex thread databases (go together with the conversations)",
                 "thread_history_*.sqlite", "state_*.sqlite", "codex.db", together="codex-threads"),
            rule("native", "scratch", "attachments, plans, pets, shell snapshots, artifacts", "attachments/*",
                 "plans/*", "pets/*", "shell_snapshots/*", "codex-artifact-session*"),
            rule("temp", "scratch", "Codex artifact folders in temp", "codex-artifact-session*"),
            rule("native", "cache", "logs, caches, launcher runtime and plugin staging (made again on start)",
                 "log/*", "cache/*", "sqlite/*", "models_cache.json", "tmp/arg0/*", ".tmp/plugins/*"),
            rule("db", "cache", "Codex log databases", "logs_*.sqlite"),
            rule("native", "state", "Codex app state (window, queue, goals)", ".codex-global-state.json",
                 ".codex-global-state.json.bak"),
            rule("db", "state", "Codex app state databases", ".codex-global-state.sqlite", "queue_*.sqlite", "goals_*.sqlite"),
            rule("native", "memory", "Codex memories", "memories/*", "memories_v2/*"),
            rule("db", "memory", "Codex memory database", "memories_*.sqlite"),
        ],
        keep=[("native", "auth.json", "login"), ("native", "config.toml", "settings"), ("native", "AGENTS.md", "instructions"),
              ("native", "skills", "skills"), ("native", "plugins", "plugins"), ("native", "prompts", "prompts"),
              ("native", "rules", "rules"), ("native", "worktrees", "git worktrees"), ("native", ".sandbox*", "sandbox")],
    ),
    "google-antigravity": dict(
        roots={"ide": [(ALL, "{HOME}/.gemini/antigravity")], "ide2": [(ALL, "{HOME}/.gemini/antigravity-ide")],
               "backup": [(ALL, "{HOME}/.gemini/antigravity-backup")], "app": desktop("Antigravity", "Antigravity IDE")},
        rules=gemini_family("antigravity", "ide") + gemini_family("antigravity-ide", "ide2") + [
            rule("backup", "history", "old Antigravity backup copies", "*")] + electron_rules("app"),
        keep=[(r, k, "program, settings or login") for r in ("ide", "ide2") for k in (
            "bin", "builtin", "lib", "mcp", "plugin_data", "presence", "daemon", "sidecar_data", "updater",
            "installation_id", "last_check.timestamp", "settings.json", "keybindings.json", "mcp_config.json", "plugins")]
        + [("app", k, "settings or login") for k in VSCODE_KEEP],
    ),
    "antigravity-cli": dict(
        roots={"cli": [(ALL, "{HOME}/.gemini/antigravity-cli")]},
        rules=gemini_family("antigravity-cli", "cli"),
        keep=[("cli", k, "program, settings or login") for k in (
            "bin", "builtin", "lib", "mcp", "plugin_data", "presence", "daemon", "sidecar_data", "updater",
            "installation_id", "last_check.timestamp", "settings.json", "keybindings.json", "mcp_config.json", "plugins")],
    ),
    "gemini-cli": dict(
        roots={"native": [(ALL, "{HOME}/.gemini")]},
        rules=[
            rule("native", "history", "Gemini CLI chats, checkpoints and shell history", "tmp/*/chats/*",
                 "tmp/*/checkpoints/*", "tmp/*/logs.json", "tmp/*/shell_history", "tmp/*/checkpoint-*.json"),
            rule("native", "scratch", "Gemini CLI scratch, attachments, artifacts, tool output, plans, todos",
                 "tmp/*/scratch/*", "tmp/*/attachments/*", "tmp/*/artifacts/*", "tmp/*/tool-output/*",
                 "tmp/*/plans/*", "tmp/*/todos/*", "scratch/*"),
            rule("native", "cache", "Gemini CLI logs and caches", "logs/*", "cache/*"),
        ],
        keep=[("native", k, "settings, login or another tool") for k in (
            "antigravity", "antigravity-cli", "antigravity-ide", "antigravity-backup", "antigravity-backups", "sandbox",
            "history", "settings.json", "oauth_creds.json", "google_accounts.json", "GEMINI.md", "extensions",
            "commands", "skills", "config", "installation_id")],
    ),
    "github-copilot": dict(
        roots={"native": [(ALL, "{HOME}/.copilot")], "legacy": [(ALL, "{HOME}/.github-copilot-cli")],
               "local": [("w", "{LOCAL}/copilot")], "temp": T(), "app": desktop("GitHub Copilot", "Copilot")},
        rules=[
            rule("native", "history", "Copilot CLI/Desktop sessions and chats", "session-state/*", "chats/*",
                 "command-history-state/*", leaf=r"(?!\.session-operation-locks$).+"),
            rule("native", "history", "Copilot history search and checkpoint index", "session-store.db"),
            rule("native", "scratch", "attachments and generated scratch", "attachments/*", "scratch/*", "tmp/*"),
            rule("native", "cache", "logs, crash reports and media cache", "logs/*", "crash-reports/*", "media-cache/*", "cache/*"),
            rule("native", "state", "app cache database and projections", "platform-cache.db",
                 "platform-cache.db.authority-incarnation", "platform-cache.db.projection-writer-epoch", "repo-metadata-cache.db"),
            rule("legacy", "cache", "old Copilot CLI cache and logs", "cache/*", "logs/*"),
            rule("legacy", "history", "old Copilot CLI sessions", "sessions/*"),
            rule("local", "cache", "Windows Copilot logs and cache", "logs/*", "cache/*"),
            rule("temp", "cache", "Copilot installer leftovers", "GitHub Copilot-*-updater-*",
                 leaf=r"GitHub Copilot-[0-9][0-9.]*-updater-[a-z0-9]+"),
            rule("app", "history", "Copilot Desktop chats and sessions", "chats/*", "sessions/*", "session-state/*"),
            rule("app", "cache", "Copilot Desktop caches and logs", *ELECTRON_CACHE),
        ],
        keep=[("native", "data.db", "mixed account database"), ("native", "updater", "updater"),
              ("native", "config.json", "settings"), ("local", "managed-settings", "policy")],
    ),
    "gorilla-opencode": dict(
        roots={"data": [(ALL, "{XDATA}/gorilla-opencode")], "legacy": [(ALL, "{HOME}/.gorilla-opencode")],
               "xdg-cache": [(ALL, "{XCACHE}/gorilla-opencode")], "xdg-state": [(ALL, "{XSTATE}/gorilla-opencode")],
               "local-work": [("w", "{LOCAL}/gorilla-opencode")], "temp": T()},
        rules=[
            rule("data", "history", "old database copies and stored session files", "gorilla-opencode.db*.bak-*",
                 "storage/session/*", "storage/message/*", "storage/part/*"),
            rule("data", "state", "the live database (sessions, tool calls, cost ledger)", "gorilla-opencode.db"),
            rule("legacy", "history", "old database copies and stored session files", "gorilla-opencode.db*.bak-*",
                 "storage/session/*", "storage/message/*", "storage/part/*"),
            rule("legacy", "state", "the live database (sessions, tool calls, cost ledger)", "gorilla-opencode.db"),
            rule("data", "cache", "logs and caches", "log/*", "logs/*", "cache/*"),
            rule("legacy", "cache", "logs and caches", "log/*", "logs/*", "cache/*"),
            rule("data", "scratch", "temporary files and generated work", "tmp/*", "scratch/*"),
            rule("legacy", "scratch", "temporary files and generated work", "tmp/*", "scratch/*"),
            rule("xdg-cache", "cache", "runtime cache", "*"),
            rule("xdg-state", "cache", "state logs", "logs/*", "log/*"),
            rule("xdg-state", "scratch", "tool output", "tool-output/*"),
            rule("local-work", "scratch", "Windows temporary files", "tmp/*", "scratch/*"),
            rule("local-work", "cache", "Windows logs", "logs/*", "cache/*"),
            rule("temp", "scratch", "Go test folders left in temp", "opencode-tools-test*", leaf=r"opencode-tools-test[0-9]+"),
        ],
        keep=[("data", "worktree", "project checkouts"), ("data", "code-review-toolkit", "installed toolkit"),
              ("legacy", "state", "harness and peer state"), ("legacy", "config.json", "settings")],
    ),
    "ibm-bob": dict(
        roots={"native": [(ALL, "{HOME}/.bob")], "app": desktop("IBM Bob", "BobIDE", "IBM Bob IDE")},
        rules=[
            rule("native", "cache", "IBM Bob logs and cache", "logs/*", "cache/*", "debug/*"),
            rule("native", "history", "IBM Bob sessions and tasks", "sessions/*", "tasks/*", "history/*"),
            rule("native", "scratch", "IBM Bob scratch and artifacts", "scratch/*", "tmp/*", "artifacts/*"),
            rule("native", "state", "IBM Bob task database", "db/bob.db"),
            rule("app", "history", "IBM Bob IDE task transcripts", "User/globalStorage/ibm.bob-code/tasks/*",
                 "User/globalStorage/ibm.bob-code/cross-window-task-open/*", "User/globalStorage/ibm.bob-code/sessions/*"),
        ] + electron_rules("app"),
        keep=[("app", k, "settings or login") for k in VSCODE_KEEP],
    ),
    "kiro": dict(
        roots={"native": [(ALL, "{HOME}/.kiro")], "temp": T(), "app": desktop("Kiro", "kirocrew-desktop", "Kiro Crew")},
        rules=[
            rule("native", "history", "Kiro CLI sessions and search indexes", "sessions/*/sess_*", "sessions/cli/*",
                 "session-index/*", "session-relationships/*"),
            rule("native", "cache", "Kiro CLI logs and cache", "logs/*", "cache/*"),
            rule("native", "scratch", "Kiro CLI scratch", "scratch/*", "tmp/*"),
            rule("native", "history", "Kiro Crew conversations and command records", "crew/sessions/*", "crew/cron-history/*"),
            rule("native", "scratch", "Kiro Crew scratch and artifacts", "crew/scratch/*", "crew/artifacts/*"),
            rule("native", "cache", "Kiro Crew diagnostics", "crew/cache/*", "crew/logs/*", "crew/diag/*", "crew/crew-log/*"),
            rule("temp", "cache", "Kiro CLI runtime logs", "kiro-log/*"),
            rule("app", "history", "Kiro IDE agent conversations and tasks", "User/globalStorage/kiro.kiroagent/*/sessions/*",
                 "User/globalStorage/kiro.kiroagent/*/chats/*", "User/globalStorage/kiro.kiroagent/*/tasks/*"),
        ] + electron_rules("app"),
        keep=[("native", "workspace-roots", "workspace trust"), ("native", "session-leases", "live locks"),
              ("native", "crew/memory_stores", "Crew memory"), ("native", "settings", "settings"),
              ("native", "steering", "your steering files"), ("native", "extensions", "extensions"),
              ("native", "sessions/*/sess_*/lock", "live lock")] + [("app", k, "settings or login") for k in VSCODE_KEEP],
    ),
    "opencode": dict(
        roots={"data": [(ALL, "{XDATA}/opencode")], "cache": [(ALL, "{XCACHE}/opencode")],
               "state": [(ALL, "{XSTATE}/opencode")], "temp": [("w", "{TEMP}/opencode")],
               "app": desktop("ai.opencode.desktop", "ai.opencode.desktop.beta", "OpenCode")},
        rules=[
            rule("data", "history", "OpenCode file-based sessions and tool messages", "storage/session/*",
                 "storage/session_diff/*", "storage/message/*", "storage/part/*"),
            rule("data", "scratch", "temporary output and tool artifacts", "tmp/*", "tool-output/*", "snapshot/*"),
            rule("data", "cache", "runtime logs", "log/*", "logs/*"),
            rule("cache", "cache", "runtime cache", "*"),
            rule("state", "cache", "service diagnostics", "log/*", "logs/*"),
            rule("temp", "scratch", "OpenCode temp files", "*"),
            rule("app", "history", "OpenCode Desktop conversations", "opencode/storage/session/*"),
            rule("app", "cache", "OpenCode Desktop caches and logs", *ELECTRON_CACHE),
        ],
        keep=[("data", "opencode.db", "database also holds logins: use OpenCode's own session controls"),
              ("data", "auth.json", "login"), ("data", "worktree", "project checkouts"), ("app", "drafts.sqlite", "drafts")],
    ),
    "qwen-code": dict(
        roots={"native": [(ALL, "{HOME}/.qwen")], "app": desktop("Qwen Code", "qwen-code-desktop", "Qwen Code Desktop")},
        rules=[
            rule("native", "history", "Qwen chats, todos and transcripts", "projects/*/chats/*", "tmp/*/chats/*",
                 "tmp/projects/*/chats/*", "sessions/*", "history.jsonl", "todos/*"),
            rule("native", "scratch", "Qwen scratch, checkpoints and attachments", "tmp/*/scratch/*",
                 "tmp/*/attachments/*", "tmp/*/checkpoints/*", "scratch/*", "artifacts/*"),
            rule("native", "cache", "Qwen logs and caches", "logs/*", "debug/*", "cache/*"),
            rule("app", "history", "Qwen Desktop chats", "chats/*", "sessions/*", "session-state/*"),
            rule("app", "cache", "Qwen Desktop caches and logs", *ELECTRON_CACHE),
        ],
        keep=[("native", "skills", "your skills"), ("native", "settings.json", "settings"),
              ("native", "oauth_creds.json", "login"), ("native", "QWEN.md", "instructions")],
    ),
    # Not an AI tool's own folder: the scratch folders where agents (through Fieldkit) leave scripts,
    # logs and downloads. Git worktrees inside are always kept.
    "fieldkit-scratch": dict(
        roots={"win": [("w", "C:/fk-scratch")], "cache": [(ALL, "{XCACHE}/fieldkit-scratch")]},
        rules=[rule("win", "scratch", "scripts, logs and downloads agents left in the Fieldkit scratch folder", "*"),
               rule("cache", "scratch", "scripts, logs and downloads agents left in the Fieldkit scratch folder", "*")],
        keep=[],
    ),
    # Holding ("quarantine") folders left by earlier cleaners: the data was already cleaned once.
    "old-holding-folders": dict(
        roots={"home": [(ALL, "{HOME}")], "temp": T(), "claude": [(ALL, "{HOME}/.claude")],
               "gemini": [(ALL, "{HOME}/.gemini")], "codex": [(ALL, "{HOME}/.codex")], "kiro": [(ALL, "{HOME}/.kiro")],
               "copilot": [(ALL, "{HOME}/.copilot")], "qwen": [(ALL, "{HOME}/.qwen")], "bob": [(ALL, "{HOME}/.bob")],
               "gorilla": [(ALL, "{XDATA}/gorilla-opencode")], "opencode": [(ALL, "{XDATA}/opencode")]},
        rules=[rule("home", "history", "holding folders of curata_antigravity / curata_codex",
                    ".antigravity-cleanup-quarantine-*", ".codex-cleanup-quarantine-*", whole=True),
               rule("temp", "history", "holding folders of curata_codex", ".codex-cleanup-quarantine-*", whole=True)]
        + [rule(r, "history", "holding folders of the AI-Profile-Cleaners", ".ai-cleaner-*", whole=True)
           for r in ("claude", "gemini", "codex", "kiro", "copilot", "qwen", "bob", "gorilla", "opencode", "temp")],
        keep=[],
    ),
}
# Which catalog tool a recipe belongs to (for "is it running?"); recipes not listed here are general.
RECIPE_OWNER = {k: k for k in RECIPES if k not in ("fieldkit-scratch", "old-holding-folders")}

# ------------------------------------------------------------------------------------- the safety engine
PROTECTED = frozenset({
    ".git", ".svn", ".hg", ".ssh", ".gnupg", ".aws", ".env", "node_modules", "credentials", "keychains", "auth",
    "auth.json", "settings.json", "config.json", "mcp.json", "local state", "login data", "cookies", "preferences",
    "workspace-trust.json", "settings.local.json", "mcp-secrets", "mcp-oauth-config", ".npmrc", ".netrc",
    ".git-credentials", "id_rsa", "id_ed25519", ".pypirc", "oauth_creds.json", ".credentials.json",
    ".cargo", ".rustup", ".nvm", ".venv",
})
PROTECTED_PREFIX = (".env.", "config.json.", "settings.json.")
CREDENTIAL_NAME = re.compile(
    r"(?:^|[._-])(?:api[_-]?key|access[_-]?token|refresh[_-]?token|credential[s]?|oauth|secrets?|password[s]?|keychain)"
    r"(?:[._-]|$)|\.(?:pem|pfx|p12|key)$", re.I)
MODEL_FILES = (".gguf", ".safetensors", ".ggml", ".llamafile")
SQLITE = re.compile(r"\.(db|sqlite3?|vscdb)$", re.I)
COMPANIONS = ("-wal", "-shm", "-journal")
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
GLOBCH = re.compile(r"[*?\[]")


def protected_name(name):
    n = name.lower()
    return n in PROTECTED or n.startswith(PROTECTED_PREFIX) or bool(CREDENTIAL_NAME.search(n))


def is_link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def parse_age(text):
    """'30s' '10m' '24h' '7d' '4w' '12mo' '1y' or a plain number of days -> seconds."""
    if text in (None, "", 0, "0"):
        return 0
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-z]*)\s*", str(text).lower())
    if not m:
        raise ValueError("age like 30s, 10m, 24h, 7d, 4w, 12mo or 1y")
    n, u = float(m.group(1)), m.group(2)
    units = {"": 86400, "s": 1, "sec": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "minute": 60, "minutes": 60,
             "h": 3600, "hour": 3600, "hours": 3600, "d": 86400, "day": 86400, "days": 86400, "w": 604800,
             "week": 604800, "weeks": 604800, "mo": 2629800, "month": 2629800, "months": 2629800,
             "y": 31557600, "year": 31557600, "years": 31557600}
    if u not in units:
        raise ValueError("unknown age unit: " + u)
    return n * units[u]


def _scandir(path):
    try:
        with os.scandir(ext(path)) as it:
            return list(it), None
    except OSError as ex:
        if not WIN and ex.errno == errno.ENAMETOOLONG:
            try:
                return _scandir_deep(path), None
            except OSError as ex2:
                return [], ex2
        return [], ex


def match(root, pattern, leaf=None):
    """Paths under ROOT matching PATTERN ('/'-separated, glob per part). Never goes through a link."""
    current = [root]
    parts = pattern.split("/")
    for n, part in enumerate(parts):
        nxt = []
        for base in current:
            if GLOBCH.search(part):
                entries, _err = _scandir(base)
                for e in entries:
                    if fnmatch.fnmatch(e.name, part):
                        nxt.append(e.path)
            else:
                p = os.path.join(base, part)
                if os.path.lexists(ext(p)):
                    nxt.append(p)
        last = n == len(parts) - 1
        current = []
        for p in nxt:
            try:
                st = lstat(p)
            except OSError:
                continue
            if is_link(st) and not last:
                continue                       # never walk through a link or junction
            if not last and not stat.S_ISDIR(st.st_mode):
                continue
            current.append(p)
    if leaf:
        rx = re.compile(leaf, re.I)
        current = [p for p in current if rx.fullmatch(os.path.basename(p))]
    return current


def chain_ok(root, path):
    """No link, junction or mount point between the root and the item (the root itself included)."""
    cur = root
    try:
        if not _hop_ok(root, False):
            return False
        rel = os.path.relpath(os.path.dirname(path), root)
    except ValueError:
        return False
    if rel == ".":
        return True
    for part in rel.split(os.sep):
        cur = os.path.join(cur, part)
        if not _hop_ok(cur, True):
            return False
    return True


@functools.lru_cache(maxsize=1 << 16)
def _hop_ok(path, mount_check):
    """One folder on the way: not a link, junction or mount. Asked once per folder per run (thousands of
    items share the same parents; asking Windows again each time cost 17 of 41 seconds)."""
    try:
        if is_link(lstat(path)):
            return False
        return not (mount_check and os.path.ismount(ext(path)))
    except OSError:
        return False


def inspect(path, device, cutoff, uid=None):
    """-> (reason to keep or None, bytes, files, newest mtime). Walks the item once."""
    try:
        st = lstat(path)
    except OSError as ex:
        return "could not be read (%s)" % ex.__class__.__name__, 0, 0, 0
    name = os.path.basename(path)
    if is_link(st):
        return "is a link or junction", 0, 0, 0
    if device is not None and st.st_dev != device:
        return "is on another drive", 0, 0, 0
    if uid is not None and getattr(st, "st_uid", uid) != uid:
        return "belongs to another user", 0, 0, 0
    if protected_name(name):
        return "protected name (keys, logins, settings): " + name, 0, 0, 0
    if not stat.S_ISDIR(st.st_mode):
        if not stat.S_ISREG(st.st_mode):
            return "special file", 0, 0, 0
        if st.st_nlink > 1:
            return "hard-linked file (also used from another place)", 0, 0, 0
        if name.lower().endswith(MODEL_FILES):
            return "model file", 0, 0, 0
        if cutoff and st.st_mtime > cutoff:
            return "changed recently", st.st_size, 1, st.st_mtime
        return None, st.st_size, 1, st.st_mtime
    total, files, newest, deepest = 0, 0, st.st_mtime, 0
    stack = [path]
    while stack:
        d = stack.pop()
        entries, err = _scandir(d)
        if err is not None:
            return "could not read everything inside", total, files, newest
        names = {e.name.lower() for e in entries}
        if {"head", "objects", "refs"} <= names:
            return "holds a bare git repository", total, files, newest
        for e in entries:
            try:
                es = e.stat(follow_symlinks=False)
                if WIN and not e.is_dir(follow_symlinks=False):
                    es = os.lstat(ext(e.path))  # Windows scandir leaves drive id and link count at 0
            except OSError:
                return "could not read everything inside", total, files, newest
            if is_link(es):
                return "holds a link or junction: " + e.name, total, files, newest
            if e.name.lower() in (".git", ".hg", ".svn"):
                return "holds a git project", total, files, newest
            if protected_name(e.name):
                return "holds protected data: " + e.name, total, files, newest
            if device is not None and es.st_dev and es.st_dev != device:
                return "reaches onto another drive", total, files, newest
            if uid is not None and getattr(es, "st_uid", uid) != uid:
                return "holds another user's files", total, files, newest
            newest = max(newest, es.st_mtime)
            deepest = max(deepest, len(plain(e.path)))
            if stat.S_ISDIR(es.st_mode):
                stack.append(e.path)
                continue
            if not stat.S_ISREG(es.st_mode):
                return "holds a special file", total, files, newest
            if es.st_nlink > 1:
                return "holds a hard-linked file", total, files, newest
            if e.name.lower().endswith(MODEL_FILES):
                return "holds model files", total, files, newest
            total += es.st_size
            files += 1
    if cutoff and newest > cutoff:
        return "something inside changed recently", total, files, newest
    DEEPEST[os.path.normcase(path)] = deepest - len(os.path.dirname(path))
    return None, total, files, newest


# How long the longest path inside each walked place is, counted from the place's parent folder: in the
# Recycle Bin that part follows a ~60-character prefix, and Explorer cannot empty or restore past 259.
DEEPEST = {}
BIN_PREFIX = 64


def _family(path):
    """A SQLite database and its companions: all of them, or none."""
    base = path
    for c in COMPANIONS:
        if path.lower().endswith(c):
            base = path[:-len(c)]
    if not SQLITE.search(base):
        return [path]
    return [p for p in [base] + [base + c for c in COMPANIONS] if os.path.lexists(p)]


def expand_root(D, specs):
    out = []
    for osm, tpl in specs:
        if D.OSK not in osm:
            continue
        miss = []
        s = D.TOKEN_RX.sub(lambda m: D.TOK.get(m.group(1)) or miss.append(1) or "", tpl)
        if miss:
            continue
        s = D.moved_home(os.path.normpath(s))
        for p in (glob.glob(s) if GLOBCH.search(s) else [s]):
            if os.path.isdir(p) and os.path.normcase(p) not in [os.path.normcase(x) for x in out]:
                out.append(p)
    return out


# A running tool is never skipped as a whole: it is mapped and measured like any other. Only what it touched
# within BUSY_AGE stays where it is, listed in INUSE (path -> (tool, portable path, bytes)) so the person sees it.
BUSY_AGE = 86400
INUSE = {}


def note_inuse(pid, path, portable, size):
    INUSE[os.path.normcase(path)] = (pid, path, size)       # the real path: it can be pasted anywhere


def open_claude_sessions(D):
    """Proof, not time: every session the Claude desktop app still lists (not archived) -> its ids.
    Its transcript, tool results and record stay however old they are: an idle session is not a dead one."""
    import json
    ids = set()
    roots = []
    for spec in RECIPES["claude-code"]["roots"]["desktop"]:
        roots.extend(expand_root(D, [spec]))
    for root in roots:
        base = os.path.join(root, "claude-code-sessions")
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                if not (f.startswith("local_") and f.endswith(".json")):
                    continue
                try:
                    with open(os.path.join(dirpath, f), encoding="utf-8") as fh:
                        rec = json.load(fh)
                except (OSError, ValueError):
                    ids.add(f[:-5].lower())            # unreadable record: treat the session as open
                    continue
                if rec.get("isArchived") is not True:
                    for k in ("sessionId", "cliSessionId"):
                        if rec.get(k):
                            ids.add(str(rec[k]).lower())
    return ids


def _open_hit(path, ids):
    parts = [x.lower() for x in re.split(r"[\\/]", path)]
    for x in parts:
        stem = x[:-6] if x.endswith(".jsonl") else (x[:-5] if x.endswith(".json") else x)
        if stem in ids:
            return True
    return False


def recipe_plan(D, groups, only, cutoff, running, protected, browser_roots=(), say=None):
    """-> (items, kept): the surgical clean of every recipe, each candidate inspected."""
    groups = set(groups)
    uid = os.getuid() if hasattr(os, "getuid") and D.OSK != "w" else None
    items, kept, seen, tags_kept = [], [], set(), set()
    pending = []
    for rid, rec in RECIPES.items():
        owner = RECIPE_OWNER.get(rid)
        if only and rid not in only and (owner or rid) not in only:
            continue
        busy = bool(owner and owner in running)
        roots = {label: expand_root(D, spec) for label, spec in rec["roots"].items()}
        keep_paths = []
        for label, rel, _why in rec.get("keep", []):
            for r in roots.get(label, []):
                keep_paths.extend(match(r, rel))
        keep_n = [os.path.normcase(k) for k in keep_paths]
        for ru in rec["rules"]:
            if ru["group"] not in groups:
                continue
            for r in roots.get(ru["root"], []):
                try:
                    device = os.lstat(r).st_dev
                except OSError:
                    continue
                for pat in ru["patterns"]:
                    for hit in match(r, pat, ru["leaf"]):
                        for p in _family(hit):
                            n = os.path.normcase(p)
                            if n in seen:
                                continue
                            seen.add(n)
                            pending.append((rid, ru, r, device, p, n, keep_n, busy))
    busy_cut = time.time() - BUSY_AGE
    open_ids = open_claude_sessions(D) if any(x[0] == "claude-code" for x in pending) else set()
    # pass 1, quick: the rules that need no walking
    first = []
    for rid, ru, r, device, p, n, keep_n, busy in pending:
        why = None
        if any(n == k or n.startswith(k + os.sep) or k.startswith(n + os.sep) for k in keep_n):
            why = "kept on purpose (settings, login, memory, skills or program)"
        elif any(D._under(p, x) or n == os.path.normcase(x) for x in protected):
            why = "protected folder (Documents/Desktop/Downloads/projects)"
        elif any(D._under(p, x) for x in browser_roots):
            why = "its browser is open"
        elif not chain_ok(r, p):
            why = "reached through a link, junction or mount"
        elif rid == "claude-code" and open_ids and _open_hit(p, open_ids):
            why = "a session still open in the Claude app (not archived)"
        first.append(why)
    # pass 2: every remaining place is walked, many at once (the live line shows each one)
    status = getattr(getattr(D, "SC", None), "STATUS", None)
    if status is not None:
        status.tick(done=0, total=len(pending))

    def look(k):
        rid, ru, r, device, p, n, keep_n, busy = pending[k]
        if status is not None:
            status.tick(where=p)
        if first[k]:
            return first[k], 0, 0, 0
        return inspect(p, device, min(cutoff, busy_cut) if busy and cutoff else (busy_cut if busy else cutoff), uid)

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(look, range(len(pending))))
    for (rid, ru, r, device, p, n, keep_n, busy), (why, size, files, _newest) in zip(pending, results):
        port = p                        # real path, it can be pasted anywhere
        if busy and why and "changed recently" in why:
            note_inuse(rid, p, port, size)
            why = "in use now by the running tool"
        if why:
            kept.append((rid, why + ": " + port))
            if ru["together"]:
                tags_kept.add(ru["together"])
            continue
        items.append({"pid": rid, "path": p, "portable": port, "role": ru["group"], "bytes": size, "files": files,
                      "what": ru["what"], "together": ru["together"], "status": "recipe"})
    if tags_kept:      # a conversation stayed: its index and databases stay with it
        for i in [i for i in items if i["together"] in tags_kept]:
            items.remove(i)
            kept.append((i["pid"], "goes only together with conversations that stay: " + i["portable"]))
    # SQLite families: one member kept -> keep them all
    by_base = {}
    for i in items:
        by_base.setdefault(os.path.normcase(_family(i["path"])[0]), []).append(i)
    for base, members in by_base.items():
        fam = _family(members[0]["path"])
        if len(members) != len(fam):
            for i in members:
                items.remove(i)
                kept.append((i["pid"], "part of a database whose other files must stay: " + i["portable"]))
    return outermost(items), kept


def outermost(items):
    """Parents first: an item inside another chosen item is dropped (one lookup per item, not one per pair)."""
    items = sorted(items, key=lambda i: len(i["path"]))
    out, seen = [], set()
    for i in items:
        n = os.path.normcase(os.path.normpath(i["path"]))
        up, inside = os.path.dirname(n), False
        while up and up != n:
            if up in seen:
                inside = True
                break
            n, up = up, os.path.dirname(up)
        if not inside:
            out.append(i)
            seen.add(os.path.normcase(os.path.normpath(i["path"])))
    return out


SOURCE_EXT = (".py", ".ps1", ".psm1", ".sh", ".bash", ".zsh", ".rs", ".cs", ".cpp", ".c", ".h", ".go", ".js", ".mjs",
              ".cjs", ".ts", ".cmd", ".bat", ".patch", ".diff", ".sql", ".yaml", ".yml", ".toml", ".md", ".rb", ".pl",
              ".lua", ".java", ".kt", ".swift", ".nix", ".reg", ".vbs", ".ahk")


def save_scripts(items, zip_path, limit_each=5 * 1024 * 1024, say=None):
    """Before anything moves: copy every script, patch and note found in ITEMS into one zip, so no
    procedure is lost even after the Recycle Bin is emptied (feed it to `fieldkit harvest`)."""
    import zipfile
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for i in items:
            top = i["path"]
            walk = [(os.path.dirname(top), [], [os.path.basename(top)])] if os.path.isfile(top) else os.walk(top)
            for d, dirs, files in walk:
                dirs[:] = [x for x in dirs if x.lower() not in ("node_modules", ".venv", "site-packages", "__pycache__")]
                for f in files:
                    if not f.lower().endswith(SOURCE_EXT) or protected_name(f):
                        continue
                    p = os.path.join(d, f)
                    try:
                        if os.path.islink(p) or os.path.getsize(p) > limit_each:
                            continue
                        arc = re.sub(r"^[A-Za-z]:", lambda m: m.group(0)[0], p).lstrip("\\/")
                        z.write(p, arc)
                        n += 1
                    except OSError:
                        pass
    return n
