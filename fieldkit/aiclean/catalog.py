# -*- coding: utf-8 -*-
"""
AI.providers.Mapping.Discovery - the CATALOG (data only, no logic).

Every AI coding agent, chat app, model family and local model runner we know,
with the places it keeps its program, sessions, databases, settings, secrets,
logs, caches and models on Windows, Linux and macOS.

Edit THIS file to teach the tool a new place. No programming needed: copy a
line, change the path, save. The scanner (AI.providers.Mapping.Discovery.py)
reads it.

Path tokens (expanded per operating system by the scanner):
  {HOME}      C:\\Users\\<you>            /home/<you>                  /Users/<you>
  {APPDATA}   %APPDATA% (Roaming)        -                            -
  {LOCAL}     %LOCALAPPDATA%             -                            -
  {CFG}       %APPDATA%                  ~/.config (XDG_CONFIG_HOME)  ~/Library/Application Support
  {DATA}      %LOCALAPPDATA%             ~/.local/share (XDG_DATA)    ~/Library/Application Support
  {CACHE}     %LOCALAPPDATA%             ~/.cache (XDG_CACHE_HOME)    ~/Library/Caches
  {XCFG} {XDATA} {XCACHE} {XSTATE}   literal XDG folders (~/.config ...) on every OS;
              many cross-platform CLIs use them even on Windows and macOS.
  {LIB}       -                          -                            ~/Library
  {PF} {PF86} {PD}   Program Files, Program Files (x86), ProgramData (Windows)
  {TEMP}      the temp folder of the user running the scan
  {DOCS}      the user's Documents folder
  {DL}        the user's Downloads folder
Glob characters (* and ?) are allowed.

Roles (one letter, shown in every map):
  B program/binaries   S sessions/conversations/transcripts   D database (sqlite, leveldb, vscdb, pb)
  C config/settings    K secrets (NAME ONLY - the scanner never opens them)   L logs/crash dumps
  X cache/temp         M model weights   E extension/plugin   W web/browser storage

Status words written in the maps:
  PRESENT   the program is installed now (program folder, command on PATH, uninstall entry, package)
  LEFTOVER  data was found but the program itself is gone (uninstalled, traces left behind)
  NOT FOUND nothing on this computer; the map lists where it WOULD be
"""
import re

# ---------------------------------------------------------------------------
# Helpers that expand to the usual triples, so the table below stays short.
# Each path is (os_mask, role, template). os_mask is any of "w" "l" "m".
# ---------------------------------------------------------------------------

ALL = "wlm"


def home(role, rel, os_mask=ALL):
    return (os_mask, role, "{HOME}/" + rel)


def at(name, entries):
    """Give a place a name. The cleaners ask for it as PROVIDER/NAME (see place), so the folder is written only here."""
    return [(*e[:3], name) for e in (entries if isinstance(entries, list) else [entries])]


def electron(name, role="S"):
    """Electron / VS Code style app data folder: %APPDATA%\\Name, ~/.config/Name, ~/Library/Application Support/Name."""
    return [("w", role, "{APPDATA}/" + name), ("l", role, "{XCFG}/" + name), ("m", role, "{LIB}/Application Support/" + name)]


def xdg(name, cfg=True, data=True, cache=True, state=False):
    out = []
    if cfg:
        out += at("config", (ALL, "C", "{XCFG}/" + name))
    if data:
        out += at("data", (ALL, "S", "{XDATA}/" + name))
    if cache:
        out += at("cache", (ALL, "X", "{XCACHE}/" + name))
    if state:
        out += at("state", (ALL, "L", "{XSTATE}/" + name))
    return out


def win_program(name):
    return [("w", "B", "{LOCAL}/Programs/" + name), ("w", "B", "{PF}/" + name), ("w", "B", "{LOCAL}/" + name + "-updater")]


def mac_app(name):
    return [("m", "B", "/Applications/" + name + ".app"), ("m", "B", "{HOME}/Applications/" + name + ".app")]


def linux_app(name):
    return [("l", "B", "/opt/" + name), ("l", "B", "/usr/share/" + name), ("l", "B", "{HOME}/Applications/" + name + "*.AppImage")]


def msix(pattern):
    """Microsoft Store / MSIX package data folder."""
    return [("w", "S", "{LOCAL}/Packages/" + pattern)]


# VS Code and its forks: where extensions keep per-extension data.
# (config folder name under {CFG}, dot folder under {HOME} that holds extensions)
VSCODE_HOSTS = [
    ("Code", ".vscode"), ("Code - Insiders", ".vscode-insiders"), ("VSCodium", ".vscode-oss"),
    ("Cursor", ".cursor"), ("Windsurf", ".windsurf"), ("Kiro", ".kiro"), ("Trae", ".trae"),
    ("Trae CN", ".trae-cn"), ("Antigravity", ".antigravity"), ("Void", ".void-editor"),
    ("Positron", ".positron"), ("Lingma", ".lingma-ide"), ("Comate", ".comate-ide"),
]

# Chromium and Firefox profile roots (for traces of web-only AI products).
CHROMIUM_ROOTS = [
    ("w", "{LOCAL}/Google/Chrome/User Data"), ("w", "{LOCAL}/Microsoft/Edge/User Data"),
    ("w", "{LOCAL}/BraveSoftware/Brave-Browser/User Data"), ("w", "{LOCAL}/Vivaldi/User Data"),
    ("w", "{LOCAL}/Chromium/User Data"), ("w", "{APPDATA}/Opera Software/Opera Stable"),
    ("w", "{LOCAL}/Perplexity/Comet/User Data"), ("w", "{LOCAL}/Thorium/User Data"),
    ("l", "{XCFG}/google-chrome"), ("l", "{XCFG}/chromium"), ("l", "{XCFG}/BraveSoftware/Brave-Browser"),
    ("l", "{XCFG}/microsoft-edge"), ("l", "{XCFG}/vivaldi"), ("l", "{XCFG}/opera"),
    ("l", "{HOME}/snap/chromium/common/chromium"), ("l", "{HOME}/.var/app/com.google.Chrome/config/google-chrome"),
    ("m", "{LIB}/Application Support/Google/Chrome"), ("m", "{LIB}/Application Support/Microsoft Edge"),
    ("m", "{LIB}/Application Support/BraveSoftware/Brave-Browser"), ("m", "{LIB}/Application Support/Arc/User Data"),
    ("m", "{LIB}/Application Support/Vivaldi"), ("m", "{LIB}/Application Support/Chromium"),
]
FIREFOX_ROOTS = [
    ("w", "{APPDATA}/Mozilla/Firefox/Profiles"), ("w", "{APPDATA}/librewolf/Profiles"), ("w", "{APPDATA}/Waterfox/Profiles"),
    ("w", "{APPDATA}/Floorp/Profiles"), ("w", "{APPDATA}/zen/Profiles"),
    ("l", "{HOME}/.mozilla/firefox"), ("l", "{HOME}/snap/firefox/common/.mozilla/firefox"),
    ("l", "{HOME}/.var/app/org.mozilla.firefox/.mozilla/firefox"), ("l", "{HOME}/.librewolf"),
    ("m", "{LIB}/Application Support/Firefox/Profiles"), ("m", "{LIB}/Application Support/librewolf/Profiles"),
]

# Where local model weights live (searched for model-family names).
MODEL_STORES = [
    (ALL, "{HOME}/.ollama/models/manifests"), ("l", "/usr/share/ollama/.ollama/models/manifests"),
    ("l", "/var/lib/ollama/.ollama/models/manifests"), (ALL, "{HOME}/.lmstudio/models"),
    (ALL, "{HOME}/.cache/lm-studio/models"), (ALL, "{HOME}/.cache/huggingface/hub"),
    ("w", "{APPDATA}/Jan/data/models"), (ALL, "{HOME}/jan/models"), ("l", "{XCFG}/Jan/data/models"),
    ("m", "{LIB}/Application Support/Jan/data/models"), ("w", "{LOCAL}/nomic.ai/GPT4All"),
    ("l", "{XDATA}/nomic.ai/GPT4All"), ("m", "{LIB}/Application Support/nomic.ai/GPT4All"),
    (ALL, "{HOME}/.tabby/models"), (ALL, "{HOME}/models"), (ALL, "{DL}"), (ALL, "{XCACHE}/llama.cpp"),
    ("w", "{LOCAL}/llama.cpp"), (ALL, "{HOME}/.cache/vllm"), (ALL, "{HOME}/.cache/koboldcpp"),
]
MODEL_FILE_EXT = (".gguf", ".safetensors", ".ggml", ".mlx", ".pt", ".onnx", ".llamafile")

# Package-manager and program folders swept by name for every provider.
# (os_mask, template, depth)
SWEEP_ROOTS = [
    (ALL, "{HOME}", 1), ("w", "{APPDATA}", 2), ("w", "{LOCAL}", 2), ("w", "{HOME}/AppData/LocalLow", 1),
    ("w", "{LOCAL}/Programs", 1), ("w", "{PF}", 1), ("w", "{PF}/WindowsApps", 1), ("w", "C:/Windows/System32/Tasks", 2), ("w", "{PF86}", 1), ("w", "{PD}", 1),
    ("w", "{LOCAL}/Packages", 1), ("w", "{LOCAL}/Microsoft/WinGet/Packages", 1), ("w", "{LOCAL}/Microsoft/WinGet/Links", 1),
    ("w", "{APPDATA}/npm/node_modules", 2), ("w", "{APPDATA}/npm", 1), ("w", "{HOME}/scoop/apps", 1),
    ("w", "{HOME}/scoop/persist", 1), ("w", "{PD}/chocolatey/lib", 1), ("w", "{APPDATA}/uv/tools", 1),
    ("w", "{HOME}/pipx/venvs", 1), ("w", "{LOCAL}/pipx/pipx/venvs", 1),
    ("w", "{APPDATA}/Microsoft/Windows/Start Menu/Programs", 2), ("w", "{PD}/Microsoft/Windows/Start Menu/Programs", 2),
    ("w", "{LOCAL}/CrashDumps", 1), ("w", "{TEMP}", 1), ("w", "C:/Windows/Prefetch", 1),
    ("w", "{HOME}/Desktop", 1), ("w", "{DL}", 1),
    (ALL, "{XCFG}", 2), (ALL, "{XDATA}", 2), (ALL, "{XCACHE}", 1), (ALL, "{XSTATE}", 2),
    ("lm", "{HOME}/.local/bin", 1), ("lm", "/usr/local/bin", 1), ("lm", "/usr/local/lib/node_modules", 2),
    ("l", "/usr/lib/node_modules", 2), (ALL, "{HOME}/.npm-global/lib/node_modules", 2),
    (ALL, "{HOME}/.bun/install/global/node_modules", 2), (ALL, "{HOME}/.local/share/pnpm/global/5/node_modules", 2),
    (ALL, "{HOME}/.nvm/versions/node/*/lib/node_modules", 2), ("w", "{APPDATA}/nvm/*/node_modules", 2),
    ("lm", "{HOME}/.local/pipx/venvs", 1), ("lm", "{XDATA}/uv/tools", 1), (ALL, "{HOME}/.cargo/bin", 1),
    ("l", "/opt", 1), ("l", "/snap", 1), ("l", "{HOME}/snap", 1), ("l", "/var/lib/flatpak/app", 1),
    ("l", "{HOME}/.var/app", 1), ("l", "{XDATA}/flatpak/app", 1), ("l", "{XDATA}/applications", 1), ("l", "/usr/share/applications", 1),
    ("l", "{XCFG}/autostart", 1), ("l", "{XCFG}/systemd/user", 1), ("l", "/etc/systemd/system", 1),
    ("l", "{HOME}/Applications", 1), ("l", "/tmp", 1),
    ("m", "/Applications", 1), ("m", "{HOME}/Applications", 1), ("m", "{LIB}/Application Support", 1),
    ("m", "{LIB}/Caches", 1), ("m", "{LIB}/Preferences", 1), ("m", "{LIB}/Logs", 1),
    ("m", "{LIB}/Saved Application State", 1), ("m", "{LIB}/LaunchAgents", 1), ("m", "/Library/LaunchDaemons", 1),
    ("m", "{LIB}/Containers", 1), ("m", "{LIB}/Group Containers", 1), ("m", "{LIB}/HTTPStorages", 1),
    ("m", "{LIB}/WebKit", 1), ("m", "/opt/homebrew/Cellar", 1), ("m", "/opt/homebrew/Caskroom", 1),
    ("m", "/usr/local/Cellar", 1), ("m", "/usr/local/Caskroom", 1), ("m", "/opt/homebrew/bin", 1),
]

# A tool's home folder can be moved with an environment variable. When it is set, every place below the
# default folder is looked for in the moved one instead. (default folder, variable, part added to its value)
MOVED_HOMES = [
    ("{HOME}/.claude", "CLAUDE_CONFIG_DIR", ""), ("{HOME}/.codex", "CODEX_HOME", ""),
    ("{HOME}/.gemini", "GEMINI_CLI_HOME", ".gemini"), ("{HOME}/.kiro", "KIRO_HOME", ""),
    ("{HOME}/.copilot", "COPILOT_HOME", ""), ("{HOME}/.qwen", "QWEN_HOME", ""),
    ("{XDATA}/gorilla-opencode", "FIELDKIT_OPENCODE_DATA_DIR", ""),
]

# Per-project marker files and folders agents drop inside code projects.
PROJECT_MARKERS = {
    ".claude": "claude-code", "CLAUDE.md": "claude-code", ".mcp.json": "claude-code",
    ".codex": "codex", "AGENTS.md": "codex",
    ".cursor": "cursor", ".cursorrules": "cursor", ".cursorignore": "cursor",
    ".windsurf": "windsurf", ".windsurfrules": "windsurf", ".codeiumignore": "windsurf",
    ".kiro": "kiro", ".clinerules": "cline", ".clineignore": "cline", ".roo": "roo-code", ".roomodes": "roo-code",
    ".kilocode": "kilo-code", ".continue": "continue", ".continuerc.json": "continue",
    ".gemini": "gemini-cli", "GEMINI.md": "gemini-cli", ".qwen": "qwen-code", "QWEN.md": "qwen-code",
    ".opencode": "opencode", "opencode.json": "opencode", "opencode.jsonc": "opencode",
    ".aider.chat.history.md": "aider", ".aider.input.history": "aider", ".aider.conf.yml": "aider",
    ".goosehints": "goose", ".trae": "trae", ".github/copilot-instructions.md": "github-copilot",
    ".junie": "jetbrains-ai", ".aiassistant": "jetbrains-ai", ".amp": "amp", "AGENT.md": "amp",
    ".openhands": "openhands", ".lingma": "tongyi-lingma", ".comate": "baidu-comate",
    ".tabby": "tabby", ".pi": "pi", ".hermes": "hermes-agent", ".agent": "google-antigravity",
    ".bolt": "bolt-new", ".replit": "replit-agent", "replit.nix": "replit-agent", ".lovable": "lovable",
    ".grok": "grok-build", ".devin": "devin", ".kimi": "kimi",
}
PROJECT_ROOTS = ["{HOME}/Documents", "{HOME}/Desktop", "{HOME}/src", "{HOME}/source", "{HOME}/projects",
                 "{HOME}/Projects", "{HOME}/code", "{HOME}/Code", "{HOME}/dev", "{HOME}/repos", "{HOME}/git",
                 "{HOME}/work", "{HOME}/workspace", "{HOME}/Developer", "{HOME}/github"]

# ---------------------------------------------------------------------------
# THE PROVIDERS
# kind: agent (coding agent / harness), ide (AI editor), ext (editor extension),
#       app (desktop chat app), web (web-only product), model (model family),
#       runner (local model runner)
# words: regular expressions matched against FILE/FOLDER NAMES (lower case).
#        "<w>" means a whole word: not glued to other letters or digits.
# ---------------------------------------------------------------------------


def P(pid, name, kind, words, paths=(), exe=(), ext=(), origins=(), env=(), npm=(), pip=(), note="", speculative=False):
    flat = list(_flat(paths))
    return dict(id=pid, name=name, kind=kind, words=list(words), paths=[p[:3] for p in flat],
                places=[(p[3], p[0], p[2]) for p in flat if len(p) > 3], exe=list(exe),
                ext=list(ext), origins=list(origins), env=list(env), npm=list(npm), pip=list(pip), note=note,
                speculative=speculative)


def _flat(items):
    for it in items:
        if isinstance(it, list):
            for sub in it:
                yield sub
        else:
            yield it


PLACE_RX = re.compile(r"\{[A-Z]+\}(?:/(?!\.{1,2}(?:/|$))[^/*?{}]+)+")


def place(ref, osk):
    """The one template named PROVIDER/NAME on system osk (w, l or m). The cleaners select files below it, so an unknown,
    doubled, wildcard or too wide place is an error, never a guess."""
    pid, _, name = ref.partition("/")
    hits = [tpl for p in PROVIDERS if p["id"] == pid for n, mask, tpl in p["places"] if n == name and osk in mask]
    if len(hits) != 1:
        raise ValueError(f"AI catalog: {ref!r} names {len(hits)} places on system {osk!r}, exactly 1 is needed "
                         "(fieldkit/aiclean/catalog.py)")
    if not PLACE_RX.fullmatch(hits[0]):
        raise ValueError(f"AI catalog: {ref!r} is {hits[0]!r}, not one folder below a known place; nothing is selected")
    return hits[0]


PROVIDERS = [
    # ------------------------------------------------------------ Anthropic
    P("claude-code", "Claude Code (CLI, desktop Code tab, IDE extension)", "agent",
      ["claude", "anthropic", "<claude-code>"],
      [at("home", home("S", ".claude")), home("C", ".claude.json"), home("C", ".claude.json.backup*"),
       home("S", ".claude/projects"), home("S", ".claude/sessions"), home("S", ".claude/todos"),
       home("S", ".claude/file-history"), home("S", ".claude/plans"), at("shell-snapshots", home("S", ".claude/shell-snapshots")),
       home("S", ".claude/history.jsonl"), home("C", ".claude/settings.json"), home("K", ".claude/.credentials.json"),
       home("X", ".claude/statsig"), home("E", ".claude/plugins"), home("C", ".claude/agents"), home("C", ".claude/skills"),  # telemetry-ok: names another tool's local folder so the cleaner can find it; nothing is sent
       home("X", ".claude/ide"), home("B", ".claude/local"), home("B", ".local/bin/claude*"), home("B", ".local/share/claude"),
       at("cache", (ALL, "X", "{XCACHE}/claude")), (ALL, "X", "{XCACHE}/claude-cli-nodejs"), at("cli-cache", ("w", "X", "{LOCAL}/claude-cli-nodejs")),
       (ALL, "X", "{TEMP}/claude"), (ALL, "X", "{TEMP}/claude-*"),
       at("desktop", electron("Claude")), ("w", "S", "{APPDATA}/Claude/claude-code-sessions"), ("w", "S", "{APPDATA}/Claude/local-agent-mode-sessions"),
       ("w", "C", "{APPDATA}/Claude/claude_desktop_config.json"), ("w", "L", "{APPDATA}/Claude/logs"),
       ("w", "W", "{APPDATA}/Claude/IndexedDB"), ("w", "B", "{LOCAL}/AnthropicClaude"), ("w", "B", "{LOCAL}/Programs/Claude"),
       at("desktop-logs", ("w", "X", "{LOCAL}/Claude")), at("desktop-data", ("w", "S", "{LOCAL}/Claude-Data")), at("desktop-3p", electron("Claude-3p")), at("desktop-id", electron("com.anthropic.claudefordesktop")), ("w", "X", "{LOCAL}/claude-updater"), ("w", "B", "{PF}/WindowsApps/Claude_*"), ("w", "B", "{LOCAL}/Microsoft/WindowsApps/claude-desktop.exe"), ("w", "C", "{LOCAL}/Claude-Data/claude_*/rpm"), msix("Claude_*"), msix("*Anthropic*"),
       ("m", "L", "{LIB}/Logs/Claude"), ("m", "X", "{LIB}/Caches/com.anthropic.claudefordesktop"),
       ("m", "C", "{LIB}/Preferences/com.anthropic.claudefordesktop.plist"), mac_app("Claude"),
       ("l", "S", "{XCFG}/Claude"), ("l", "B", "/usr/lib/claude-desktop"), (ALL, "S", "{XCFG}/claude")],
      exe=["claude", "claude-code"], ext=["anthropic.claude-code"], origins=["claude.ai", "claude.com", "console.anthropic.com"],
      env=["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_TMPDIR"],
      npm=["@anthropic-ai/claude-code"],
      note="Transcripts: ~/.claude/projects/<project>/<session>.jsonl. Desktop Code-tab sessions: Claude/claude-code-sessions/<acct>/<org>/local_<uuid>.json."),
    P("claude-models", "Claude models (Opus 5.5 / Sonnet 5.5 / Haiku 5.5 / Fable 5.2 / Mythos 5.2)", "model",
      ["<claude-(opus|sonnet|haiku|fable|mythos)>", "anthropic"],
      [(ALL, "C", "{XCFG}/anthropic"), home("C", ".anthropic")],
      origins=["claude.ai", "console.anthropic.com", "platform.claude.com"], env=["ANTHROPIC_API_KEY"], pip=["anthropic"],
      note="Closed weights: no model files exist locally. Local traces are the apps (see claude-code), browser storage and API keys."),

    # ------------------------------------------------------------ OpenAI
    P("openai-codex", "OpenAI Codex (CLI, IDE extension, desktop app)", "agent",
      ["<codex", "openai\\.codex", "openai\\.chatgpt", "^openai$"],
      [at("home", home("S", ".codex")), home("S", ".codex/sessions"), home("S", ".codex/archived_sessions"),
       home("S", ".codex/history.jsonl"), home("K", ".codex/auth.json"), home("C", ".codex/config.toml"),
       home("D", ".codex/state_*.sqlite"), home("D", ".codex/sqlite"), home("L", ".codex/log"),
       home("C", ".codex/AGENTS.md"), home("C", ".codex/prompts"), home("E", ".codex/skills"), at("plugin-staging", home("X", ".codex/.tmp")),
       at("launcher-tmp", home("X", ".codex/tmp")), home("S", ".codex/attachments"), home("X", ".codex/cache"), home("S", ".codex/session_index.jsonl"),
       home("D", ".codex/thread_history_*.sqlite"), home("L", ".codex/logs_*.sqlite"), home("D", ".codex/.codex-global-state.sqlite"),
       home("S", ".codex/memories"), home("S", ".codex/memories_v2"), home("E", ".codex/plugins"), home("C", ".codex/rules"),
       home("S", ".codex/dictation-history"), home("S", ".codex/browser/sessions"), home("E", ".codex/worktrees"),
       msix("OpenAI.Codex*"), ("w", "B", "{LOCAL}/Programs/Codex"), ("w", "S", "{LOCAL}/OpenAI"), ("w", "S", "{LOCAL}/OpenAI/Codex"), electron("Codex"), mac_app("Codex"),
       ("m", "S", "{LIB}/Application Support/com.openai.codex")],
      exe=["codex"], ext=["openai.chatgpt"], env=["OPENAI_API_KEY", "CODEX_HOME"], npm=["@openai/codex"],
      note="Rollouts: ~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl. CODEX_HOME moves everything."),
    P("chatgpt-desktop", "ChatGPT desktop app", "app", ["chatgpt", "com\\.openai\\.chat"],
      [msix("OpenAI.ChatGPT*"), ("w", "B", "{LOCAL}/Programs/ChatGPT"), electron("ChatGPT"), mac_app("ChatGPT"),
       ("m", "S", "{LIB}/Application Support/com.openai.chat"), ("m", "X", "{LIB}/Caches/com.openai.chat"),
       ("m", "C", "{LIB}/Preferences/com.openai.chat.plist")],
      origins=["chatgpt.com", "chat.openai.com"]),
    P("openai-models", "OpenAI GPT (GPT-6.2 Astra / Sol / Luna / GPT-5.6, gpt-oss)", "model",
      ["<gpt-oss>", "<gpt-?[456](\\.[0-9])?>"],
      [(ALL, "C", "{XCFG}/openai"), home("C", ".openai")],
      origins=["chatgpt.com", "platform.openai.com", "chat.openai.com"], env=["OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_ORG_ID"],
      pip=["openai"], note="Only gpt-oss has open weights (look in model stores). The rest are cloud-only."),

    # ------------------------------------------------------------ Google
    P("google-antigravity", "Google Antigravity (IDE)", "ide", ["antigravity"],
      [at("home", home("S", ".gemini/antigravity")), home("S", ".gemini/antigravity/conversations"), home("S", ".gemini/antigravity/brain"),
       home("D", ".gemini/antigravity/conversation_summaries.db"), home("C", ".gemini/antigravity/antigravity_state.pbtxt"),
       home("S", ".gemini/antigravity/knowledge"), home("S", ".gemini/antigravity/annotations"),
       home("S", ".gemini/antigravity/voice_chats"), at("ide-home", home("S", ".gemini/antigravity-ide")), at("backup", home("S", ".gemini/antigravity-backup")),
       home("C", ".gemini/antigravity-backups"), at("desktop-ide", electron("Antigravity IDE")), ("w", "X", "{LOCAL}/antigravity/staging"), at("scratch", home("X", ".gemini/antigravity/scratch")), home("L", ".gemini/antigravity/crashes"),
       home("E", ".antigravity"), home("E", ".antigravity/extensions"),
       at("desktop", electron("Antigravity")), ("w", "X", "{LOCAL}/antigravity"), ("w", "B", "{LOCAL}/antigravity-updater"),
       ("w", "B", "{LOCAL}/Programs/Antigravity"), mac_app("Antigravity"), linux_app("antigravity"),
       ("m", "X", "{LIB}/Caches/com.google.antigravity*")],
      exe=["antigravity"], origins=["antigravity.google"]),
    P("antigravity-cli", "Antigravity CLI (agy)", "agent", ["antigravity-cli", "<agy>", "jetski"],
      [at("home", home("S", ".gemini/antigravity-cli")), home("S", ".gemini/antigravity-cli/conversations"),
       home("S", ".gemini/antigravity-cli/history.jsonl"), home("D", ".gemini/antigravity-cli/conversation_summaries.db"),
       home("C", ".gemini/antigravity-cli/settings.json"), home("L", ".gemini/antigravity-cli/cli.log"),
       home("L", ".gemini/antigravity-cli/log"), home("S", ".gemini/antigravity-cli/persistent_terminals"),
       home("B", ".gemini/antigravity-cli/bin"), home("B", ".gemini/antigravity-cli/updater"),
       home("X", ".gemini/antigravity-cli/scratch"), home("X", ".gemini/antigravity-cli/cache"), home("S", ".gemini/antigravity-cli/brain")],
      exe=["agy"]),
    P("gemini-cli", "Gemini CLI / Gemini Code Assist", "agent", ["gemini", "geminicodeassist", "cloudcode"],
      [at("home", home("S", ".gemini")), at("tmp", home("S", ".gemini/tmp")), home("S", ".gemini/history"), home("C", ".gemini/settings.json"),
       home("K", ".gemini/oauth_creds.json"), home("K", ".gemini/google_accounts.json"), home("C", ".gemini/GEMINI.md"),
       home("E", ".gemini/extensions"), home("C", ".gemini/commands"), home("L", ".gemini/logs.json"),
       home("C", ".gemini/installation_id"), (ALL, "C", "{XCFG}/gemini")],
      exe=["gemini"], ext=["google.geminicodeassist", "googlecloudtools.cloudcode"], env=["GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT"],
      npm=["@google/gemini-cli"], note="Chats: ~/.gemini/tmp/<project-hash>/chats/session-*.json."),
    P("gemini-models", "Google Gemini models (Gemini 4 Argon / Carbon / Hydrogen / Gemini 3.8, Gemma)", "model",
      ["<gemma>", "<gemini-?[0-9]"],
      [(ALL, "C", "{XCFG}/gcloud")], origins=["gemini.google.com", "aistudio.google.com", "bard.google.com"],
      env=["GEMINI_API_KEY", "GOOGLE_API_KEY"], pip=["google-genai", "google-generativeai"],
      note="Gemini is cloud-only; Gemma has open weights (look in model stores)."),

    # ------------------------------------------------------------ Editors / IDEs
    P("cursor", "Cursor (IDE and cursor-agent CLI)", "ide", ["<cursor(-agent|-updater|-ai)?>", "anysphere"],
      [electron("Cursor"), home("E", ".cursor"), home("E", ".cursor/extensions"), home("C", ".cursor/mcp.json"),
       home("S", ".cursor/chats"), home("S", ".cursor/projects"), home("C", ".cursor/cli-config.json"),
       ("w", "D", "{APPDATA}/Cursor/User/globalStorage/state.vscdb"), ("w", "S", "{APPDATA}/Cursor/User/workspaceStorage"),
       ("w", "S", "{APPDATA}/Cursor/User/History"), ("w", "L", "{APPDATA}/Cursor/logs"),
       win_program("cursor"), (ALL, "S", "{XDATA}/cursor-agent"), home("B", ".local/bin/cursor-agent"),
       mac_app("Cursor"), linux_app("cursor"), ("m", "X", "{LIB}/Caches/com.todesktop.*"),
       ("m", "C", "{LIB}/Preferences/com.todesktop.230313mzl4w4u92.plist")],
      exe=["cursor", "cursor-agent"], origins=["cursor.com", "cursor.sh"],
      note="All chats live in SQLite: User/globalStorage/state.vscdb (key cursorDiskKV) plus workspaceStorage/*/state.vscdb."),
    P("windsurf", "Windsurf / Codeium (Cascade)", "ide", ["windsurf", "codeium", "exafunction"],
      [electron("Windsurf"), home("E", ".windsurf"), home("E", ".windsurf/extensions"), home("S", ".codeium"),
       home("S", ".codeium/windsurf"), home("S", ".codeium/windsurf/cascade"), home("S", ".codeium/windsurf/memories"),
       home("C", ".codeium/windsurf/mcp_config.json"), win_program("Windsurf"), mac_app("Windsurf"), linux_app("windsurf")],
      exe=["windsurf"], ext=["codeium.codeium", "codeium.windsurf"], origins=["windsurf.com", "codeium.com"],
      note="Cascade conversations: ~/.codeium/windsurf/cascade/*.pb (protobuf)."),
    P("kiro", "Kiro (IDE and kiro-cli, incl. Kiro crews / Amazon Q Developer)", "ide", ["kiro", "kiro.?crews?", "amazonq", "amazon-q"],
      [at("desktop", electron("Kiro")), ("w", "S", "{APPDATA}/Kiro/User/globalStorage/kiro.kiroagent"), at("home", home("E", ".kiro")),
       home("E", ".kiro/extensions"), at("crew", home("S", ".kiro/crew")), at("desktop-crew", electron("Kiro Crew")), at("desktop-crew-id", electron("kirocrew-desktop")), home("C", ".kiro/settings"), home("C", ".kiro/steering"),
       win_program("Kiro"), (ALL, "S", "{XDATA}/kiro-cli"), ("w", "S", "{LOCAL}/kiro-cli"), (ALL, "S", "{XDATA}/amazon-q"),
       home("S", ".aws/amazonq"), mac_app("Kiro"), linux_app("kiro"), home("D", ".kiro-shared"), at("crew-scratch", home("X", ".kiro/crew/scratch")), home("S", ".kiro/sessions"),
       home("S", ".kiro/session-index"), at("temp-logs", (ALL, "L", "{TEMP}/kiro-log"))],
      exe=["kiro", "kiro-cli", "q"], ext=["amazonwebservices.amazon-q-vscode", "kiro.kiroagent"], origins=["kiro.dev", "app.kiro.dev"]),
    P("trae", "Trae (ByteDance IDE, Trae CN)", "ide", ["<trae>", "trae.?cn", "bytedance"],
      [electron("Trae"), electron("Trae CN"), home("E", ".trae"), home("E", ".trae-cn"), win_program("Trae"),
       win_program("Trae CN"), mac_app("Trae"), mac_app("Trae CN")],
      exe=["trae"], origins=["trae.ai", "trae.cn"]),
    P("marscode", "MarsCode (ByteDance extension)", "ext", ["marscode"],
      [home("S", ".marscode"), (ALL, "S", "{XCFG}/marscode")], ext=["marscode.marscode-extension"], origins=["marscode.com", "marscode.cn"]),
    P("jetbrains-ai", "JetBrains AI Assistant and Junie", "ext", ["junie", "aiassistant", "ai-assistant", "jetbrains.?ai"],
      [("w", "C", "{APPDATA}/JetBrains/*/options/AIAssistant*.xml"), ("l", "C", "{XCFG}/JetBrains/*/options/AIAssistant*.xml"),
       ("m", "C", "{LIB}/Application Support/JetBrains/*/options/AIAssistant*.xml"),
       ("w", "E", "{APPDATA}/JetBrains/*/plugins/ml-llm*"), ("l", "E", "{XDATA}/JetBrains/*/ml-llm*"),
       ("w", "S", "{LOCAL}/JetBrains/*/aia"), ("w", "S", "{LOCAL}/JetBrains/*/aiAssistant"),
       ("l", "S", "{XCACHE}/JetBrains/*/aia"), home("S", ".junie"), (ALL, "C", "{XCFG}/JetBrains/*/options/llm*.xml")],
      exe=["junie"], origins=["jetbrains.com"]),
    P("sweep", "Sweep (JetBrains AI plugin)", "ext", ["<sweep>", "sweepai", "sweep-ai"],
      [("w", "E", "{APPDATA}/JetBrains/*/plugins/sweep*"), ("l", "E", "{XDATA}/JetBrains/*/sweep*"),
       ("m", "E", "{LIB}/Application Support/JetBrains/*/plugins/sweep*"), home("S", ".sweep")], origins=["sweep.dev"]),

    # ------------------------------------------------------------ VS Code extensions
    P("github-copilot", "GitHub Copilot (Copilot Fusion, Copilot CLI, chat, Visual Studio, JetBrains)", "ext",
      ["copilot", "github-copilot", "qwen.?copilot"],
      [at("home", home("S", ".copilot")), home("S", ".copilot/session-state"), home("C", ".copilot/config.json"),
       home("S", ".copilot/history-session-state"), at("old-home", home("S", ".github-copilot-cli")), at("local", ("w", "S", "{LOCAL}/copilot")), ("w", "C", "{LOCAL}/github-copilot"), (ALL, "C", "{XCFG}/github-copilot"),
       ("w", "S", "{APPDATA}/Code/User/workspaceStorage/*/chatSessions"), ("w", "S", "{APPDATA}/Code/User/globalStorage/emptyWindowChatSessions"),
       ("l", "S", "{XCFG}/Code/User/workspaceStorage/*/chatSessions"), ("m", "S", "{LIB}/Application Support/Code/User/workspaceStorage/*/chatSessions"),
       ("w", "S", "{LOCAL}/Microsoft/VisualStudio/*/Copilot*"), ("w", "E", "{APPDATA}/JetBrains/*/plugins/github-copilot*"),
       at("desktop", electron("GitHub Copilot")), at("desktop-short", electron("Copilot")), ("w", "B", "{LOCAL}/github-copilot-sdk"), home("D", ".copilot/session-store.db"),
       home("S", ".copilot/chats"), home("L", ".copilot/logs"), ("w", "X", "{TEMP}/GitHub Copilot-*-updater-*")],
      exe=["copilot", "github-copilot-cli"], ext=["github.copilot", "github.copilot-chat", "github.copilot-labs"],
      origins=["copilot.github.com", "githubcopilot.com"], npm=["@github/copilot", "@githubnext/github-copilot-cli"],
      note="VS Code Copilot Chat sessions: Code/User/workspaceStorage/<hash>/chatSessions/*.json and state.vscdb."),
    P("microsoft-copilot", "Microsoft Copilot app / MAI Code 2", "app", ["microsoft\\.copilot", "mai.?code", "<mai-"],
      [msix("Microsoft.Copilot_*"), msix("Microsoft.Windows.Ai.Copilot*"), ("w", "S", "{LOCAL}/Microsoft/Copilot"),
       mac_app("Microsoft Copilot")],
      origins=["copilot.microsoft.com", "copilot.cloud.microsoft"], speculative=True,
      note="MAI Code 2 has no published local layout; listed places follow Microsoft's app conventions."),
    P("ibm-bob", "IBM Bob (IDE and CLI)", "ide", ["<bob>", "bobide", "ibm.?bob"],
      [at("home", home("S", ".bob")), at("desktop", electron("IBM Bob")), at("desktop-short", electron("BobIDE")), at("desktop-ide", electron("IBM Bob IDE")), home("E", ".bobide"), home("D", ".bobide-shared"),
       home("D", ".bob/db"), win_program("IBM Bob"), win_program("IBM Bob IDE"), mac_app("IBM Bob")], exe=["bob"]),
    P("cline", "Cline", "ext", ["<cline>", "claude-dev"],
      [home("S", ".cline"), home("S", ".cline/data"), home("C", "Documents/Cline"), (ALL, "C", "{XCFG}/cline")],
      exe=["cline"], ext=["saoudrizwan.claude-dev"], npm=["cline"],
      note="Tasks: <editor>/User/globalStorage/saoudrizwan.claude-dev/tasks/<id>/api_conversation_history.json + ui_messages.json."),
    P("roo-code", "Roo Code", "ext", ["roo-?cline", "roo-?code", "rooveterinary", "<roo>"],
      [home("C", ".roo"), home("C", "Documents/Roo*")], ext=["rooveterinaryinc.roo-cline"],
      note="Tasks under <editor>/User/globalStorage/rooveterinaryinc.roo-cline/tasks/<id>/."),
    P("kilo-code", "Kilo Code (extension and kilo CLI)", "ext", ["kilo-?code", "<kilo>"],
      [home("C", ".kilocode"), (ALL, "C", "{XCFG}/kilo"), (ALL, "S", "{XDATA}/kilo"), (ALL, "X", "{XCACHE}/kilo")],
      exe=["kilo", "kilocode"], ext=["kilocode.kilo-code"], npm=["@kilocode/cli", "kilocode"]),
    P("zoo-code", "ZooCode", "ext", ["zoo-?code", "<zoo>"], [home("C", ".zoo"), home("C", ".zoocode")],
      ext=["zoocode.zoo-code", "zoo.zoocode"], speculative=True,
      note="No public layout known; follows the Cline/Roo fork pattern (globalStorage/<publisher>.<ext>)."),
    P("continue", "Continue.dev", "ext", ["<continue>", "continuedev", "continue-dev"],
      [home("S", ".continue"), home("S", ".continue/sessions"), home("D", ".continue/index"), home("C", ".continue/config.yaml"),
       home("C", ".continue/config.json"), home("L", ".continue/logs"), home("S", ".continue/dev_data")],
      exe=["cn"], ext=["continue.continue"], npm=["@continuedev/cli"], origins=["hub.continue.dev"]),
    P("tabby", "Tabby (TabbyML)", "runner", ["tabby", "tabbyml"],
      [home("S", ".tabby"), home("M", ".tabby/models"), home("D", ".tabby/ee"), home("L", ".tabby/events"),
       home("C", ".tabby-client"), home("C", ".tabby-client/agent/config.toml")],
      exe=["tabby"], ext=["tabbyml.vscode-tabby"]),
    P("tongyi-lingma", "Tongyi Lingma (Alibaba)", "ext", ["lingma", "tongyi"],
      [home("S", ".lingma"), electron("Lingma"), win_program("Lingma")],
      ext=["alibaba-cloud.tongyi-lingma"], origins=["lingma.aliyun.com", "tongyi.aliyun.com"]),
    P("baidu-comate", "Baidu Comate (Wenxin Kuaima)", "ext", ["comate", "baidu"],
      [home("S", ".comate"), electron("Comate"), win_program("Comate")], ext=["baidu.comate"], origins=["comate.baidu.com"]),
    P("codegeex", "CodeGeeX / GLM coding assistant", "ext", ["codegeex", "aminer"],
      [home("S", ".codegeex"), (ALL, "C", "{XCFG}/codegeex")], ext=["aminer.codegeex"], origins=["codegeex.cn"]),
    P("amp", "Amp (Sourcegraph)", "agent", ["<amp>", "ampcode", "sourcegraph"],
      [(ALL, "C", "{XCFG}/amp"), (ALL, "S", "{XDATA}/amp"), (ALL, "X", "{XCACHE}/amp"), home("C", ".amp"),
       ("w", "S", "{APPDATA}/amp"), ("w", "S", "{LOCAL}/amp")],
      exe=["amp"], ext=["sourcegraph.amp", "sourcegraph.cody-ai"], npm=["@sourcegraph/amp"], origins=["ampcode.com"],
      note="Threads live on ampcode.com; local copies and secrets.json under ~/.local/share/amp."),

    # ------------------------------------------------------------ Terminal agents / harnesses
    P("opencode", "OpenCode (sst/opencode)", "agent", ["<opencode>"],
      xdg("opencode") + [(ALL, "S", "{XDATA}/opencode/storage"), (ALL, "K", "{XDATA}/opencode/auth.json"),
                          (ALL, "L", "{XDATA}/opencode/log"), (ALL, "D", "{XDATA}/opencode/*.db"),
                          home("C", ".opencode"), home("B", ".opencode/bin"), at("desktop", electron("ai.opencode.desktop")), at("desktop-beta", electron("ai.opencode.desktop.beta")),
                          at("desktop-name", electron("OpenCode")), at("state", (ALL, "L", "{XSTATE}/opencode")), at("temp", ("w", "X", "{TEMP}/opencode"))],
      exe=["opencode"], npm=["opencode-ai"], origins=["opencode.ai"],
      note="Sessions: ~/.local/share/opencode/storage/session/<project>/*.json + message/ + part/ (same path on Windows)."),
    P("gorilla-opencode", "Gorilla OpenCode (owner's OpenCode fork)", "agent", ["gorilla.?opencode", "gorilla-oc"],
      xdg("gorilla-opencode", state=True) + [at("old-home", home("C", ".gorilla-opencode")), ("w", "B", "{LOCAL}/Programs/gorilla-opencode"),
                                    ("w", "B", "{LOCAL}/Programs/Gorilla OpenCode"), at("local", ("w", "S", "{LOCAL}/gorilla-opencode")),
                                    (ALL, "D", "{XDATA}/gorilla-opencode/gorilla-opencode.db"), (ALL, "B", "{XDATA}/gorilla-opencode/code-review-toolkit"),
                                    (ALL, "E", "{XDATA}/gorilla-opencode/worktree")],
      exe=["gorilla-opencode", "gopencode"], env=["FIELDKIT_OPENCODE_DATA_DIR"],
      note="Fork of OpenCode. Sessions, tool calls and stored files: ~/.local/share/gorilla-opencode/gorilla-opencode.db (+ .bak-* copies)."),
    P("aider", "Aider", "agent", ["<aider>", "aider-chat"],
      [home("X", ".aider"), home("X", ".aider/caches"), home("C", ".aider.conf.yml"), home("C", ".aider.model.settings.yml"),
       home("C", ".aider.model.metadata.json"), home("C", ".aider.env"), home("S", ".aider.chat.history.md"),
       home("S", ".aider.input.history")],
      exe=["aider"], pip=["aider-chat", "aider-install"],
      note="Chat history is written into each project: <repo>/.aider.chat.history.md and .aider.input.history."),
    P("goose", "Goose (Block)", "agent", ["<goose>", "^block$"],
      [("w", "C", "{APPDATA}/Block/goose/config"), ("w", "S", "{APPDATA}/Block/goose/data"), ("w", "S", "{APPDATA}/Block/goose/data/sessions"),
       ("w", "L", "{LOCAL}/Block/goose"), (ALL, "C", "{XCFG}/goose"), (ALL, "S", "{XDATA}/goose"),
       (ALL, "S", "{XDATA}/goose/sessions"), (ALL, "L", "{XSTATE}/goose/logs"), electron("Goose"), mac_app("Goose"),
       win_program("Goose")],
      exe=["goose"], note="Sessions: ~/.local/share/goose/sessions/*.jsonl (newer builds: sessions.db)."),
    P("openhands", "OpenHands (All Hands)", "agent", ["openhands", "all-hands", "opendevin"],
      [home("S", ".openhands"), home("S", ".openhands-state"), home("S", ".openhands/file_store"),
       home("C", ".openhands/settings.json"), home("C", ".openhands/config.toml")],
      exe=["openhands"], pip=["openhands-ai"], origins=["app.all-hands.dev"]),
    P("hermes-agent", "Hermes Agent (Nous Research)", "agent", ["<hermes>", "hermes-agent", "nousresearch"],
      [home("S", ".hermes"), home("S", ".hermes/sessions"), home("D", ".hermes/state.db"), home("C", ".hermes/config.yaml"),
       home("K", ".hermes/.env"), home("C", ".hermes/skills"), home("S", ".hermes/memories")],
      exe=["hermes"]),
    P("pi", "pi (coding agent by Mario Zechner)", "agent", ["^\\.pi$", "pi-coding-agent", "<pi-agent>"],
      [home("S", ".pi"), home("S", ".pi/agent"), home("S", ".pi/agent/sessions"), home("C", ".pi/agent/settings.json"),
       home("K", ".pi/agent/auth.json"), home("C", ".pi/agent/models.json")],
      exe=["pi"], npm=["@mariozechner/pi-coding-agent"],
      note="Short name: only exact folder names .pi / pi-coding-agent count, to avoid false hits."),
    P("omp", "omp (oh-my-pi)", "agent", ["^\\.omp$", "oh-my-pi", "<omp>"],
      [home("S", ".omp"), home("S", ".omp/agent"), home("S", ".omp/agent/sessions")], exe=["omp"], npm=["oh-my-pi", "@oh-my-pi/pi-coding-agent"],
      speculative=True),
    P("devin", "Devin (Cognition)", "web", ["<devin>", "cognition"],
      [home("C", ".devin"), (ALL, "C", "{XCFG}/devin")], exe=["devin"], origins=["devin.ai", "app.devin.ai"],
      note="Cloud agent: sessions live on app.devin.ai. Local traces are browser storage and an optional CLI."),
    P("grok-build", "Grok Build / Grok CLI (xAI)", "agent", ["<grok>", "<grok-cli>", "<xai>"],
      [home("S", ".grok"), home("C", ".grok/user-settings.json"), home("S", ".grok/sessions"), (ALL, "C", "{XCFG}/grok")],
      exe=["grok"], npm=["@vibe-kit/grok-cli", "@xai/grok-cli"], origins=["grok.com", "x.ai", "console.x.ai"],
      env=["XAI_API_KEY", "GROK_API_KEY"]),
    P("qwen-code-desktop", "Qwen Code Desktop app", "app", ["qwen-?code-?desktop"],
      [electron("qwen-code-desktop"), electron("Qwen Code Desktop"), win_program("qwen-code-desktop"),
       win_program("Qwen-Code-Desktop"), mac_app("Qwen Code Desktop")], exe=["qwen-code-desktop"]),
    P("qwen-code", "Qwen Code (CLI)", "agent", ["qwen-?code", "^\\.qwen$"],
      [at("home", home("S", ".qwen")), home("S", ".qwen/tmp"), home("S", ".qwen/projects"), home("C", ".qwen/settings.json"),
       home("K", ".qwen/oauth_creds.json"), home("C", ".qwen/QWEN.md"), home("E", ".qwen/skills"),
       at("desktop", electron("Qwen Code")), at("desktop-id", electron("qwen-code-desktop")),
       at("desktop-long", electron("Qwen Code Desktop")), ("w", "B", "{LOCAL}/qwen-code-desktop-updater"),
       win_program("Qwen Code"), (ALL, "C", "{DOCS}/Qwen Code/Conversations")],
      exe=["qwen"], npm=["@qwen-code/qwen-code"], origins=["chat.qwen.ai"], env=["DASHSCOPE_API_KEY", "QWEN_API_KEY"],
      note="Fork of Gemini CLI: chats under ~/.qwen/tmp/<project-hash>/chats/."),
    P("deepseek-harness", "DeepSeek (chat, desktop app, Harness coding agent)", "agent", ["deepseek"],
      [home("S", ".deepseek"), (ALL, "C", "{XCFG}/deepseek"), (ALL, "S", "{XDATA}/deepseek"), electron("DeepSeek"),
       win_program("DeepSeek")],
      exe=["deepseek"], env=["DEEPSEEK_API_KEY"], origins=["chat.deepseek.com", "deepseek.com"], speculative=True,
      note="No published layout yet; listed places follow the ~/.<name> pattern used by Qwen Code and Kimi CLI."),
    P("kimi", "Kimi (K3.1 Pro / K3, Kimi CLI, desktop)", "agent", ["<kimi>", "moonshot"],
      [home("S", ".kimi"), home("S", ".kimi/sessions"), home("C", ".kimi/config.toml"), electron("Kimi"), win_program("Kimi"),
       mac_app("Kimi")],
      exe=["kimi"], pip=["kimi-cli"], origins=["kimi.com", "kimi.ai", "kimi.moonshot.cn", "platform.moonshot.ai"], env=["MOONSHOT_API_KEY", "KIMI_API_KEY"]),
    P("sakana-ai-scientist", "Sakana AI (The AI Scientist, Fugu, Namazu)", "agent", ["ai.?scientist", "sakana", "<fugu>", "namazu"],
      [home("S", "AI-Scientist*"), home("S", "Documents/AI-Scientist*"), home("S", ".sakana")], origins=["sakana.ai"],
      note="Usually a cloned git repo (AI-Scientist, AI-Scientist-v2); results in <repo>/results/."),
    P("ergo", "Amazon Ergo", "agent", ["<ergo>", "amazon-ergo"], [home("C", ".ergo"), (ALL, "C", "{XCFG}/ergo")], speculative=True,
      note="No public layout known."),

    # ------------------------------------------------------------ Web-only builders
    P("lovable", "Lovable", "web", ["lovable"], [], origins=["lovable.dev", "lovable.app"]),
    P("bolt-new", "Bolt.new / bolt.diy (StackBlitz)", "web", ["<bolt[.-](new|diy)>", "stackblitz"],
      [home("S", "bolt.diy"), home("S", "Documents/bolt.diy")], origins=["bolt.new", "stackblitz.com"]),
    P("v0", "v0 by Vercel", "web", ["^v0$", "<v0-cli>", "<v0\\.(dev|app)>", "com\\.vercel"], [(ALL, "C", "{XDATA}/com.vercel.cli"), ("w", "C", "{APPDATA}/com.vercel.cli")],
      exe=["v0", "vercel"], npm=["v0", "vercel"], origins=["v0.dev", "v0.app", "vercel.com"]),
    P("replit-agent", "Replit Agent / Replit desktop", "web", ["replit"],
      [electron("Replit"), ("w", "B", "{LOCAL}/replit"), ("w", "B", "{LOCAL}/Programs/Replit"), mac_app("Replit")],
      origins=["replit.com"]),
    P("totalum", "Totalum", "web", ["totalum"], [], origins=["totalum.app", "totalum.com"]),

    # ------------------------------------------------------------ Local runners
    P("ollama", "Ollama", "runner", ["ollama"],
      [home("M", ".ollama"), home("M", ".ollama/models"), home("S", ".ollama/history"), home("K", ".ollama/id_ed25519"),
       ("w", "L", "{LOCAL}/Ollama"), ("w", "D", "{LOCAL}/Ollama/db.sqlite"), ("w", "B", "{LOCAL}/Programs/Ollama"),
       ("l", "M", "/usr/share/ollama/.ollama"), ("l", "B", "/usr/local/lib/ollama"), ("l", "B", "/usr/local/bin/ollama"),
       ("l", "C", "/etc/systemd/system/ollama.service"), ("m", "S", "{LIB}/Application Support/Ollama"), mac_app("Ollama"),
       ("m", "L", "{HOME}/.ollama/logs")],
      exe=["ollama"], env=["OLLAMA_MODELS", "OLLAMA_HOST", "OLLAMA_ORIGINS"], origins=["ollama.com"]),
    P("lm-studio", "LM Studio (and lms CLI)", "runner", ["lm.?studio", "lmstudio", "<lms>"],
      [home("M", ".lmstudio"), home("M", ".lmstudio/models"), home("S", ".lmstudio/conversations"), home("L", ".lmstudio/server-logs"),
       home("B", ".lmstudio/bin"), home("C", ".lmstudio/.internal"), home("M", ".cache/lm-studio"), home("C", ".cache/lm-studio/config-presets"),
       home("S", ".cache/lm-studio/conversations"), electron("LM Studio"), ("w", "B", "{LOCAL}/Programs/LM Studio"),
       ("w", "B", "{LOCAL}/Programs/lm-studio"), ("w", "X", "{LOCAL}/lm-studio-updater"), mac_app("LM Studio"),
       linux_app("LM-Studio")],
      exe=["lms", "lm-studio"], origins=["lmstudio.ai"]),
    P("llama-cpp", "llama.cpp (llama-server, llama-cli)", "runner", ["llama\\.?cpp", "llama-server", "llama-cli", "ggml"],
      [(ALL, "M", "{XCACHE}/llama.cpp"), ("w", "M", "{LOCAL}/llama.cpp"), ("m", "M", "{LIB}/Caches/llama.cpp"),
       home("B", "llama.cpp"), ("w", "B", "{LOCAL}/Microsoft/WinGet/Packages/ggml.llamacpp*")],
      exe=["llama-server", "llama-cli", "llama-run"], env=["LLAMA_CACHE"]),
    P("vllm", "vLLM", "runner", ["vllm"], [home("X", ".cache/vllm"), (ALL, "C", "{XCFG}/vllm")], exe=["vllm"], pip=["vllm"],
      env=["VLLM_CACHE_ROOT"]),
    P("sglang", "SGLang", "runner", ["sglang"], [home("X", ".cache/sglang")], pip=["sglang"]),
    P("mlx", "MLX / mlx-lm (Apple)", "runner", ["<mlx>", "mlx-lm", "mlx_lm"],
      [home("M", ".cache/huggingface/hub"), home("X", ".cache/mlx")], exe=["mlx_lm.generate", "mlx_lm.server"], pip=["mlx-lm", "mlx"],
      note="Apple silicon only; models download into the Hugging Face cache."),
    P("jan", "Jan", "runner", ["<jan>", "jan\\.ai", "janhq"],
      [electron("Jan"), ("w", "S", "{APPDATA}/Jan/data/threads"), ("w", "M", "{APPDATA}/Jan/data/models"),
       home("S", "jan"), home("S", "jan/threads"), home("M", "jan/models"), ("w", "B", "{LOCAL}/Programs/jan"),
       ("w", "B", "{LOCAL}/Programs/Jan"), mac_app("Jan"), ("l", "S", "{XCFG}/Jan")],
      exe=["jan"], origins=["jan.ai"]),
    P("koboldcpp", "KoboldCpp", "runner", ["kobold"],
      [home("B", "koboldcpp*"), (ALL, "B", "{DL}/koboldcpp*"), home("C", "*.kcpps"), home("X", ".cache/koboldcpp")], exe=["koboldcpp"]),
    P("gpt4all", "GPT4All (Nomic)", "runner", ["gpt4all", "nomic"],
      [("w", "M", "{LOCAL}/nomic.ai"), ("w", "C", "{APPDATA}/nomic.ai"), (ALL, "M", "{XDATA}/nomic.ai"),
       ("m", "M", "{LIB}/Application Support/nomic.ai"), home("B", "gpt4all")], exe=["gpt4all"]),
    P("huggingface", "Hugging Face cache and CLI (shared by many runners)", "runner", ["huggingface"],
      [home("M", ".cache/huggingface"), home("M", ".cache/huggingface/hub"), home("K", ".cache/huggingface/token"),
       home("K", ".huggingface/token")], exe=["huggingface-cli", "hf"], env=["HF_HOME", "HF_TOKEN", "HUGGINGFACE_HUB_CACHE"],
      origins=["huggingface.co"]),

    # ------------------------------------------------------------ Model families (weights found in model stores)
    P("qwen", "Qwen (Qwen4 / Qwen3-Coder / QwQ) - Alibaba", "model", ["qwen", "<qwq>", "dashscope"],
      [home("C", ".dashscope")], origins=["chat.qwen.ai", "qwen.ai", "tongyi.aliyun.com", "dashscope.aliyun.com"],
      env=["DASHSCOPE_API_KEY"]),
    P("deepseek", "DeepSeek (V4.1 Flash / V3 / R1 / DeepSeek-Coder)", "model", ["deepseek"],
      [], origins=["chat.deepseek.com", "platform.deepseek.com"], env=["DEEPSEEK_API_KEY"]),
    P("xai-grok", "xAI Grok models (Grok 4.7 / 4.6)", "model", ["<grok-?[0-9]"], [], origins=["grok.com", "console.x.ai"], env=["XAI_API_KEY"]),
    P("meta-llama", "Meta Llama (Llama, Code Llama)", "model", ["<(code)?llama-?[0-9]", "meta-llama", "<llama[0-9]"],
      [home("M", ".llama"), home("M", ".llama/checkpoints")], origins=["meta.ai", "llama.com"]),
    P("mistral", "Mistral (Devstral / Codestral / Mixtral / Magistral)", "model",
      ["mistral", "devstral", "codestral", "mixtral", "magistral", "ministral"],
      [(ALL, "C", "{XCFG}/vibe"), home("C", ".vibe")], exe=["vibe"], origins=["chat.mistral.ai", "console.mistral.ai"],
      env=["MISTRAL_API_KEY", "CODESTRAL_API_KEY"], note="Mistral Vibe CLI keeps sessions in ~/.vibe."),
    P("glm", "GLM / Zhipu (GLM-5.3, GLM-4, ChatGLM, CodeGeeX)", "model", ["<glm-?[0-9]", "chatglm", "zhipu", "<z\\.ai>"],
      [], origins=["chatglm.cn", "z.ai", "chat.z.ai", "open.bigmodel.cn"], env=["ZHIPUAI_API_KEY", "ZAI_API_KEY"]),
    P("ernie", "Baidu ERNIE (5.5)", "model", ["<ernie>", "wenxin", "qianfan"], [], origins=["yiyan.baidu.com", "qianfan.baidubce.com"],
      env=["QIANFAN_AK", "QIANFAN_SK"]),
    P("minimax", "MiniMax (M3.1, abab, Hailuo)", "model", ["minimax", "<abab>", "hailuo"], [],
      origins=["minimax.io", "minimaxi.com", "hailuoai.com", "chat.minimax.io"], env=["MINIMAX_API_KEY"]),
    P("stepfun", "StepFun (Step 3.7)", "model", ["stepfun", "<step-?[0-9]", "yuewen"], [], origins=["stepfun.com", "yuewen.cn"],
      env=["STEPFUN_API_KEY"]),
    P("nemotron", "NVIDIA Nemotron (3.5 / 3 Ultra)", "model", ["nemotron"], [],
      origins=["build.nvidia.com"], env=["NVIDIA_API_KEY", "NGC_API_KEY"]),
    P("hunyuan", "Tencent Hunyuan (and Yuanbao app)", "model", ["hunyuan", "yuanbao"],
      [electron("Yuanbao"), win_program("Yuanbao")], origins=["hunyuan.tencent.com", "yuanbao.tencent.com"]),
    P("yi-coder", "Yi / Yi-Coder (01.AI)", "model", ["yi-coder", "<yi-[0-9]", "01-ai"], [], origins=["01.ai", "lingyiwanwu.com"]),
    P("poolside", "Poolside (Malibu, Point)", "model", ["poolside", "<malibu>"], [home("C", ".poolside")], origins=["poolside.ai"],
      speculative=True),
    P("kwaipilot", "Kwaipilot (KAT-Coder, KwaiCoder)", "model", ["kwaipilot", "kwaicoder", "kat-coder", "<kat-dev>"],
      [home("S", ".kwaipilot")], ext=["kwaipilot.kwaipilot"], origins=["kwaipilot.ai"]),
    P("inclusionai", "InclusionAI (Ling / Ring, Ant Group)", "model", ["inclusionai", "<ling-", "<ring-"], [],
      origins=["inclusionai.github.io"]),
    P("dolphin", "Dolphin (Eric Hartford / Cognitive Computations)", "model", ["dolphin", "cognitivecomputations"], []),
    P("abliterated", "Abliterated / uncensored model variants", "model", ["abliterat", "uncensored"], []),
    P("plamo", "PLaMo (Preferred Networks)", "model", ["plamo", "pfnet"], [], origins=["plamo.preferredai.jp"]),
    P("swallow", "Swallow (Institute of Science Tokyo)", "model", ["swallow", "tokyotech-llm"], []),
    P("sarashina", "Sarashina (SB Intuitions)", "model", ["sarashina", "sbintuitions"], []),
    P("rakuten-ai", "Rakuten AI", "model", ["rakuten"], [], origins=["ai.rakuten.co.jp"]),
    P("fugaku-llm", "Fugaku-LLM", "model", ["fugaku"], []),
    P("microsoft-phi", "Microsoft Phi / MAI models", "model", ["<phi-?[0-9]", "<mai-"], [], speculative=False),
]


# ---------------------------------------------------------------------------
# SCRATCHPADS (role P): the working files agents generate while they work -
# scratch folders, plans, todos, checkpoints/snapshots, attachments, pasted text,
# tool output, artifacts and temp scripts. They grow fast and are listed in
# their own summary (SCRATCHPADS.txt). pid -> [(os_mask, template)]
# ---------------------------------------------------------------------------
SCRATCH = {
    "claude-code": [
        (ALL, "{HOME}/.claude/scratch"), (ALL, "{HOME}/.claude/scratchpad"), (ALL, "{HOME}/.claude/plans"),
        (ALL, "{HOME}/.claude/paste-cache"), (ALL, "{HOME}/.claude/todos"), (ALL, "{HOME}/.claude/file-history"),
        (ALL, "{HOME}/.claude/shell-snapshots"), (ALL, "{HOME}/.claude/projects/*/*/scratchpad"),
        (ALL, "{HOME}/.claude/projects/*/*/artifacts"), (ALL, "{TEMP}/claude/*/*/scratchpad"), (ALL, "{TEMP}/claude/*/scratchpad"),
        (ALL, "{TEMP}/claude-*/scratchpad"), (ALL, "{TEMP}/claude-*/*/*/scratchpad"),
        (ALL, "{TEMP}/claude-*/*/*/tasks"), ("l", "{XCFG}/Claude/git-shadow/scratch"), ("l", "{XCFG}/Claude/downloads-under-way"),
        (ALL, "{TEMP}/claude_*.py"), (ALL, "{TEMP}/claude_*.ps1"), (ALL, "{TEMP}/claude_*.sh"),
        (ALL, "{TEMP}/claude_*.js"), (ALL, "{TEMP}/claude_*.patch"), (ALL, "{TEMP}/claude-*-cwd"),
        ("w", "{APPDATA}/Claude/artifacts"), ("w", "{APPDATA}/Claude/git-shadow/scratch"), ("w", "{APPDATA}/Claude/downloads-under-way"),
        ("w", "{LOCAL}/Claude-Data/*/artifacts"), ("l", "{XCFG}/Claude/artifacts"), ("m", "{LIB}/Application Support/Claude/artifacts"),
    ],
    "google-antigravity": [
        (ALL, "{HOME}/.gemini/antigravity/scratch"), (ALL, "{HOME}/.gemini/antigravity/brain"),
        (ALL, "{HOME}/.gemini/antigravity/brain/*/scratch"), (ALL, "{HOME}/.gemini/antigravity-ide/scratch"),
        (ALL, "{HOME}/.gemini/antigravity-ide/brain"), (ALL, "{HOME}/.gemini/antigravity/implicit"),
        (ALL, "{HOME}/.gemini/antigravity-backup"),
    ],
    "antigravity-cli": [
        (ALL, "{HOME}/.gemini/antigravity-cli/scratch"), (ALL, "{HOME}/.gemini/antigravity-cli/brain"),
        (ALL, "{HOME}/.gemini/antigravity-cli/implicit"), (ALL, "{HOME}/.gemini/antigravity-cli/persistent_terminals"),
    ],
    "gemini-cli": [
        (ALL, "{HOME}/.gemini/scratch"), (ALL, "{HOME}/.gemini/tmp/*/scratch"), (ALL, "{HOME}/.gemini/tmp/*/attachments"),
        (ALL, "{HOME}/.gemini/tmp/*/artifacts"), (ALL, "{HOME}/.gemini/tmp/*/tool-output"), (ALL, "{HOME}/.gemini/tmp/*/plans"),
        (ALL, "{HOME}/.gemini/tmp/*/todos"), (ALL, "{HOME}/.gemini/tmp/*/checkpoints"),
    ],
    "qwen-code": [
        (ALL, "{HOME}/.qwen/scratch"), (ALL, "{HOME}/.qwen/artifacts"), (ALL, "{HOME}/.qwen/tmp/*/scratch"),
        (ALL, "{HOME}/.qwen/tmp/*/attachments"), (ALL, "{HOME}/.qwen/tmp/*/checkpoints"),
    ],
    "openai-codex": [
        (ALL, "{HOME}/.codex/tmp"), (ALL, "{HOME}/.codex/.tmp"), (ALL, "{HOME}/.codex/attachments"), (ALL, "{HOME}/.codex/shell_snapshots"), (ALL, "{HOME}/.codex/plans"),
        (ALL, "{HOME}/.codex/pets"), (ALL, "{HOME}/.codex/codex-artifact-session*"), (ALL, "{TEMP}/codex-artifact-session*"),
        ("w", "{LOCAL}/Temp/codex-artifact-session*"), (ALL, "{HOME}/.cache/codex-runtimes"),
    ],
    "kiro": [
        (ALL, "{HOME}/.kiro/scratch"), (ALL, "{HOME}/.kiro/tmp"), (ALL, "{HOME}/.kiro/crew/scratch"), (ALL, "{HOME}/.kiro/crew/artifacts"),
        (ALL, "{TEMP}/kiro-log"), ("w", "{APPDATA}/Kiro/User/globalStorage/kiro.kiroagent/*/scratch"),
    ],
    "github-copilot": [
        (ALL, "{HOME}/.copilot/scratch"), (ALL, "{HOME}/.copilot/tmp"), (ALL, "{HOME}/.copilot/attachments"),
        ("w", "{LOCAL}/copilot/tmp"), ("w", "{TEMP}/*copilot-tool-output*"), ("w", "{TEMP}/copilot-*"),
    ],
    "gorilla-opencode": [
        (ALL, "{XDATA}/gorilla-opencode/tmp"), (ALL, "{XDATA}/gorilla-opencode/scratch"), (ALL, "{HOME}/.gorilla-opencode/tmp"),
        (ALL, "{HOME}/.gorilla-opencode/scratch"), ("l", "{XSTATE}/gorilla-opencode/tool-output"),
        ("w", "{LOCAL}/gorilla-opencode/tmp"), ("w", "{LOCAL}/gorilla-opencode/scratch"),
        (ALL, "{TEMP}/opencode-tools-test*"),
    ],
    "opencode": [
        (ALL, "{XDATA}/opencode/tmp"), (ALL, "{XDATA}/opencode/tool-output"), (ALL, "{XDATA}/opencode/snapshot"),
        ("w", "{TEMP}/opencode"),
    ],
    "ibm-bob": [(ALL, "{HOME}/.bob/scratch"), (ALL, "{HOME}/.bob/tmp"), (ALL, "{HOME}/.bob/artifacts")],
    "cursor": [(ALL, "{HOME}/.cursor/projects/*/agent-tools"), (ALL, "{HOME}/.cursor/projects/*/terminals"), (ALL, "{HOME}/.cursor/plans")],
    "windsurf": [(ALL, "{HOME}/.codeium/windsurf/brain"), (ALL, "{HOME}/.codeium/windsurf/code_tracker")],
    "cline": [(ALL, "{HOME}/.cline/data/tasks/*/checkpoints")],
    "goose": [(ALL, "{XDATA}/goose/tmp")],
    "aider": [(ALL, "{HOME}/.aider/caches")],
    "openhands": [(ALL, "{HOME}/.openhands/file_store"), (ALL, "{HOME}/.openhands/workspace")],
    "continue": [(ALL, "{HOME}/.continue/.diffs"), (ALL, "{HOME}/.continue/sessions")],
    "lm-studio": [(ALL, "{HOME}/.lmstudio/.internal/user-files"), (ALL, "{HOME}/.lmstudio/user-files")],
    "jan": [("w", "{APPDATA}/Jan/data/threads/*/files")],
}
# Scratch kept inside every VS Code-style editor extension (Cline, Roo, Kilo ...):
EXT_SCRATCH = ["tasks/*/checkpoints", "checkpoints", "tasks/*/attachments", "cache", "tmp"]
# Per-project scratch the agents leave inside code projects.
PROJECT_SCRATCH = [".claude/plans", ".claude/scratch", ".agent", ".antigravity", ".kiro/specs", ".cursor/plans",
                   ".codex/plans", ".gemini/tmp", ".aider.tags.cache.v4", ".aider.tags.cache.v3", ".roo/plans",
                   ".kilocode/plans", ".continue/sessions", ".opencode/plans", ".windsurf/plans", "scratch", "scratchpad"]
