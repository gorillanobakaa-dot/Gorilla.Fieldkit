#!/bin/sh
# Version: 1.3.0 · updated 26-12-11-15-50
# Fieldkit on a computer WITHOUT git (macOS or Linux): no Homebrew, no Xcode, no admin password needed.
#
#   sh install.sh [--yes|--setup] [--full] [--wheel] [--rules|--no-rules] [--branch NAME] [FOLDER]
#
# Downloaded on its own:   curl -fLO https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/main/install.sh
#                          sh install.sh                (it downloads Fieldkit's zip into ./Fieldkit)
# Inside an unzipped Fieldkit folder (downloaded in a browser):  sh install.sh     (no download)
#
# Born 2026-10-23 on a 2011 MacBook Air (macOS 10.13, 4 GB), cleaned of Homebrew, Xcode and git to save memory:
# the first Mac the harness met, where "git clone" could not work. What it does, asking before each step that
# downloads or installs (--yes answers yes):
#   1 finds a Python 3.11 or newer, also where python.org hides it (/usr/local/bin is missing from ssh's PATH)
#   2 downloads the newest published version with curl (33 MB on 2027-01-02: the ready programs are in it), compares
#     it with the version's own SHA256SUMS and unzips it into FOLDER (default ./Fieldkit); --branch NAME takes
#     GitHub's zip of that branch instead (20 MB, no ready audit program in it, no sums to compare with);
#     never into a folder that already has files in it
#   3 runs the doctor's probe: the machine, and the way in (zip; lean when memory is under 8 GB or no compiler)
#   4 makes a private Python environment in FOLDER/.venv and installs the lean set (PyYAML, psutil), or with
#     --full every dependency; outside FOLDER only what is asked for first: the "Find with Fieldkit" shortcut and 5
#   5 runs the doctor, asks to add the rules for AI coding agents (a text block in each agent's own rules file;
#     --no-rules: not asked; --rules: a no is exit 3) and writes INSTALLED.txt
# --setup: for the double-click installers (packaging/): yes to every step inside FOLDER, no to everything outside it;
#     with --rules the agent rules are added too. FIELDKIT_PYTHON names the Python to use.
# --wheel: Fieldkit itself as a wheel (a copy), not editable, for an agent in a sandbox that may not read FOLDER;
#     taken without a question when an Antigravity agent (agy) is found; the sandbox is not widened; after an update:
#     fieldkit doctor --wheel
# Exit 0 ready, 3 something to do (the last lines say what), 2 bad usage.
set -u
REPO_ZIP="https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/archive/refs/heads"
RELEASES="${FIELDKIT_RELEASES_PAGE:-https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases}"   # another address: tests, a mirror
YES=0; SETUP=0; FULL=0; WHEEL=0; RULES=ask; RULES_DONE=0; BRANCH=""; DEST=""
while [ $# -gt 0 ]; do
  case "$1" in
    --yes|-y) YES=1 ;;
    --setup) SETUP=1 ;;
    --full) FULL=1 ;;
    --wheel) WHEEL=1 ;;
    --rules) RULES=1 ;;
    --no-rules) RULES=0 ;;
    --branch) shift; BRANCH="${1:-main}" ;;
    -h|--help) sed -n '2,29p' "$0"; exit 0 ;;
    -*) echo "unknown option $1 (sh install.sh --help)"; exit 2 ;;
    *) DEST="$1" ;;
  esac
  shift
done

ask() {   # ask "question": 0 = yes
  [ "$YES" = 1 ] && { echo "$1 yes (--yes)"; return 0; }
  [ "$SETUP" = 1 ] && { echo "$1 no (--setup)"; return 1; }   # outside the folder: never without the person's own yes
  printf '%s [y/N] ' "$1"
  a=""; n=0   # at a keyboard Enter alone asks again (20 times); no keyboard (a script, a test): the answer is no
  while { read -r a </dev/tty; } 2>/dev/null && [ -z "$a" ] && [ "$n" -lt 20 ]; do n=$((n+1)); printf 'Type y or n, then Enter: '; done
  [ -n "$a" ] || [ "$n" -gt 0 ] || read -r a || true
  case "$a" in y|Y|yes|YES|da|DA) return 0 ;; *) return 1 ;; esac
}
say() { printf '%s\n' "$*"; }
BULK=0
ask_step() { [ "$BULK" = 1 ] && return 0; ask "$@"; }   # the one summary question said yes to the steps (E10 fault 7)
LOG=""
note() { LOG="$LOG$*
"; }

# 1 Python 3.11+
PY=""
for c in ${FIELDKIT_PYTHON:+"$FIELDKIT_PYTHON"} python3 /usr/local/bin/python3 /usr/local/bin/python3.14 /usr/local/bin/python3.13 /usr/local/bin/python3.12 \
         /usr/local/bin/python3.11 /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         python3.14 python3.13 python3.12 python3.11 "$HOME/.local/bin/python3"; do
  p=$(command -v "$c" 2>/dev/null) || continue
  "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null && { PY="$p"; break; }
done
if [ -z "$PY" ]; then
  say "Fieldkit needs Python 3.11 or newer and none was found."
  case "$(uname -s)" in
    Darwin) say "Download it from https://www.python.org/downloads/macos/ (the 3.13 installer runs on macOS 10.13 and newer), install it, then run this again." ;;
    *) say "Install it with your system's package manager (Debian/Ubuntu: sudo apt-get install python3), then run this again." ;;
  esac
  exit 3
fi
say "Fieldkit is a menu that finds the right tool for what you want to do, plus safety rules for AI coding agents."
say "At the end you will have that menu, one command away. It takes about 5 minutes."
say "Everything goes into one folder; nothing outside it changes unless you say yes. Each download is asked first."
say "Python: $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"

# the one summary: check first, download nothing; ONE question (Y yes / n no / d step by step)
say ""
say "ALREADY ON THIS COMPUTER (not downloaded again)"
say "  ok  Python $("$PY" -c 'import sys; print(sys.version.split()[0])') ($PY)"
command -v git >/dev/null 2>&1 && say "  ok  Git ($(command -v git))"
say "WILL DOWNLOAD"
say "  Fieldkit, about 33 MB, from GitHub (GitHub sees this computer's address)"
say "  A few small Python packages from PyPI (PyPI sees the address and the package names)"
say "  They go into a private environment in the folder, so they never clash with your own Python packages."
if [ "$YES" = 1 ] || [ "$SETUP" = 1 ] || [ "${FIELDKIT_SUMMARY:-0}" = 1 ] || ( : </dev/tty ) 2>/dev/null; then
  if [ "$YES" = 1 ] || [ "$SETUP" = 1 ]; then A=y; echo "Install everything? [Y = yes / n = no / d = ask me step by step] y (--yes)"
  else
    printf 'Install everything? [Y = yes / n = no / d = ask me step by step] '
    A=""; n=0   # at a keyboard Enter alone asks again (20 times)
    while { read -r A </dev/tty; } 2>/dev/null && [ -z "$A" ] && [ "$n" -lt 20 ]; do n=$((n+1)); printf 'Type y or n, then Enter: '; done
    [ -n "$A" ] || { [ "$n" -gt 0 ] && A=n; } || read -r A || true
  fi
  case "$A" in
    ""|y|Y|yes|YES|da|DA) BULK=1 ;;
    d|D) BULK=0 ;;
    *) say "Nothing was changed."; exit 3 ;;
  esac
fi

# 2 the code: here already, or GitHub's zip
HERE=$(cd "$(dirname "$0")" && pwd)
if [ -f "$HERE/fieldkit/core/doctor.py" ] && [ -z "$DEST" ]; then
  SRC="$HERE"
  say "Fieldkit is already here: $SRC (no download)"
else
  DEST="${DEST:-$PWD/Fieldkit}"
  case "$DEST" in /*) ;; *) DEST="$PWD/$DEST" ;; esac
  if [ -d "$DEST" ] && [ -n "$(ls -A "$DEST" 2>/dev/null)" ]; then
    say "STOP: $DEST already has files in it. Choose an empty or new folder: sh install.sh /path/to/new-folder"
    exit 3
  fi
  WANT=""; WHICH="the newest published version, about 33 MB"
  if [ -n "${FIELDKIT_ZIP_URL:-}" ]; then URL="$FIELDKIT_ZIP_URL"; WHICH="from $URL"
  elif [ -n "$BRANCH" ]; then URL="$REPO_ZIP/$BRANCH.zip"; WHICH="branch $BRANCH, about 20 MB"
  else URL="$RELEASES/latest"; fi
  if ! command -v curl >/dev/null 2>&1; then
    say "curl is missing, so download Fieldkit in a browser instead:"
    say "  1. open $URL"
    say "  2. unzip it (double-click the zip)"
    say "  3. in the unzipped folder run: sh install.sh"
    exit 3
  fi
  ask_step "Download Fieldkit ($WHICH) into $DEST?" || { say "Nothing downloaded."; exit 3; }
  if [ "$URL" = "$RELEASES/latest" ]; then      # the address of the newest version ends in its name: .../releases/tag/v1.2.3
    TAG=$(curl -fsSL --retry 3 -o /dev/null -w '%{url_effective}' "$URL"); TAG="${TAG##*/}"
    printf '%s\n' "$TAG" | grep -Eq '^v[0-9]+(\.[0-9]+)*$' || { say "STOP: GitHub did not say which version is the newest ($URL). Nothing downloaded; try again later."; exit 3; }
    URL="$RELEASES/download/$TAG/fieldkit-$TAG.zip"
    WANT=$(curl -fsSL --retry 3 "$RELEASES/download/$TAG/SHA256SUMS-$TAG.txt" | awk -v f="fieldkit-$TAG.zip" '$2 == f || $2 == "*" f { print tolower($1) }')
    [ "${#WANT}" -eq 64 ] || { say "STOP: the list of sums of $TAG could not be read, so the download could not be checked. Nothing downloaded; try again later."; exit 3; }
    say "The newest published version is $TAG."
  fi
  TMP=$(mktemp -d 2>/dev/null || mktemp -d -t fieldkit)
  # A dropped connection resumes from where it stopped, not from zero (the people this is for are on single-digit
  # KB/s). Stops when a try makes no progress, after 6 tries, or when the server cannot resume twice in a row.
  fetch() {
    PART="$TMP/fieldkit.zip.part"; TRY=0; LAST=-1; NORESUME=0
    while [ "$TRY" -lt 6 ]; do
      TRY=$((TRY + 1))
      curl -fL --retry 3 --retry-delay 5 -C - -o "$PART" "$URL"; RC=$?
      [ "$RC" -eq 0 ] && { mv "$PART" "$TMP/fieldkit.zip"; return 0; }
      if [ "$RC" -eq 33 ]; then                 # the server does not do ranges: start again from zero, once
        NORESUME=$((NORESUME + 1)); rm -f "$PART"
        [ "$NORESUME" -ge 2 ] && { say "The server cannot resume a download and it broke twice."; return 1; }
        say "The server cannot resume; downloading again from the start."; continue
      fi
      NOW=$(wc -c < "$PART" 2>/dev/null | tr -d ' '); NOW=${NOW:-0}
      if [ "$NOW" -le "$LAST" ]; then say "No progress since the last try ($NOW bytes): stopping."; return 1; fi
      LAST=$NOW
      say "The download stopped at $NOW bytes (curl $RC); resuming, try $TRY of 6."
      sleep "${FIELDKIT_RETRY_WAIT:-10}"
    done
    return 1
  }
  zip_ok() { "$PY" -c 'import hashlib, sys, zipfile
z, want = sys.argv[1:]
if not zipfile.is_zipfile(z) or zipfile.ZipFile(z).testzip() is not None: sys.exit(1)
got = hashlib.sha256()
with open(z, "rb") as f:
    for part in iter(lambda: f.read(1 << 20), b""): got.update(part)
sys.exit(1 if want and got.hexdigest() != want else 0)' "$1" "$WANT"; }
  if ! fetch; then
    say "The download failed ($URL). On a weak connection try again later; or download it in a browser and run install.sh inside the unzipped folder."
    exit 3
  fi
  if ! zip_ok "$TMP/fieldkit.zip"; then          # a resumed file can be damaged: one clean download, then stop
    say "The downloaded zip is damaged; downloading it once more from the start."
    rm -f "$TMP/fieldkit.zip"
    fetch && zip_ok "$TMP/fieldkit.zip" || { say "The zip is still damaged ($URL). Download it in a browser instead."; exit 3; }
  fi
  [ -n "$WANT" ] && say "The download is the published one (SHA-256 $WANT)."
  SIZE=$(wc -c < "$TMP/fieldkit.zip" | tr -d ' ')
  if command -v unzip >/dev/null 2>&1; then unzip -q "$TMP/fieldkit.zip" -d "$TMP/x"
  else "$PY" -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$TMP/fieldkit.zip" "$TMP/x"; fi
  INNER=$(ls -d "$TMP/x"/*/ 2>/dev/null | head -1)
  [ -f "$INNER/fieldkit/core/doctor.py" ] || { say "The zip does not hold Fieldkit ($URL)."; exit 3; }
  mkdir -p "$DEST" && cp -R "$INNER". "$DEST"/ && rm -rf "$TMP"
  SRC="$DEST"
  say "Unzipped into $SRC"
  note "downloaded  $URL  ($SIZE bytes)  ->  $SRC        remove: delete the folder $SRC"
fi
cd "$SRC" || exit 3

# 3 the machine and read-only installer preflight (before creating .venv or installing packages)
"$PY" -m fieldkit.core.doctor --probe || true
"$PY" -m fieldkit.desk.install_preflight --lean --allow-missing-terminal || exit 3

# 4 a private environment in the folder
if [ "$FULL" = 1 ]; then WHAT="every dependency (about 150 MB; needs a fast connection)"; else WHAT="the lean set: PyYAML and psutil (about 2 MB)"; fi
if ask_step "Make a private Python environment in $SRC/.venv and install $WHAT?"; then
  "$PY" -m venv "$SRC/.venv" || { say "Could not make the environment ($PY -m venv)."; exit 3; }
  VPY="$SRC/.venv/bin/python"
  note "created     $SRC/.venv  (a private Python environment; nothing outside the folder)        remove: delete $SRC/.venv"
  if [ "${FIELDKIT_SKIP_PIP:-0}" = 1 ]; then
    say "(FIELDKIT_SKIP_PIP=1: no packages installed; tests only)"
  else
    if [ "$FULL" = 1 ]; then
      "$VPY" -m pip install -e "$SRC[test]" || { say "Installing failed: see the lines above."; exit 3; }
      note "installed   every dependency of pyproject.toml into $SRC/.venv"
    else
      "$VPY" -m pip install "pyyaml>=6" "psutil>=5.9" || { say "Installing failed: see the lines above."; exit 3; }
      note "installed   pyyaml, psutil into $SRC/.venv"
    fi
    # an agent in a sandbox may not read this folder through an editable install: where Antigravity is, a wheel
    FLAG=""; [ "$WHEEL" = 1 ] && FLAG="--wheel"
    OUT=$(cd "$SRC" && "$VPY" -m fieldkit.core.editable "$SRC" $FLAG) || { say "$OUT"; say "Installing Fieldkit failed: see the lines above."; exit 3; }
    say "$OUT"
    case "$OUT" in
      *"mode: wheel"*) note "installed   fieldkit as a wheel (a copy; after an update: fieldkit doctor --wheel) into $SRC/.venv" ;;
      *) note "installed   fieldkit (editable) into $SRC/.venv" ;;
    esac
  fi
  # P9: compile once, and keep .pyc writing on when an agent sets PYTHONDONTWRITEBYTECODE=1 (fieldkit pycache)
  if [ "${FIELDKIT_SKIP_PIP:-0}" != 1 ]; then (cd "$SRC" && "$VPY" -m fieldkit pycache warm --install-pth >/dev/null 2>&1) ||
    note "NOT done    the program files were not prepared for a fast start; later: fieldkit pycache warm --install-pth"; fi
else
  say "No environment made. To use Fieldkit without it: cd $SRC && $PY -m fieldkit doctor --lean"
  VPY="$PY"
fi

# Prepare bundled or previously gathered Python tools with the installed interpreter.
"$VPY" -m fieldkit.compileonce build || exit 3

# GitHub repository settings against fieldkit/desk/github-settings.yaml: read only, never stops the install
if [ "$SETUP" = 0 ] && [ -f "$SRC/fieldkit/method/shipdoctor.py" ]; then "$VPY" -m fieldkit ship doctor --install || true; fi

# Voice alerts: every agent here gets the hook that speaks only when there is something new. Never stops the install.
if [ "$SETUP" = 0 ] && [ -f "$SRC/fieldkit/voice/hook.py" ]; then "$VPY" -m fieldkit voice wire --add || say "(voice alerts not set up; later: fieldkit voice wire --add)"; fi

# GitHub speed settings: audit your repositories once per Fieldkit version; ONE screen, ONE saved choice. Never stops the install.
if [ "$SETUP" = 0 ] && [ -f "$SRC/fieldkit/github/standing.py" ]; then "$VPY" -m fieldkit github welcome --if-new || say "(GitHub speed settings not looked at; later: fieldkit github welcome)"; fi

# 5 the doctor, optional rules, and the list
if [ "$FULL" = 1 ]; then "$VPY" -m fieldkit.core.doctor; RC=$?; else "$VPY" -m fieldkit.core.doctor --lean; RC=$?; fi
if [ "$RC" = 0 ] && [ "$RULES" != 0 ] && [ -f "$SRC/fieldkit/rules.py" ]; then
  RHOME="${FIELDKIT_RULES_HOME:-$HOME}"
  say "Set up everything: this is one question for all of it."
  say "For the AI coding agents found under $RHOME (Claude Code, Codex, Gemini, Kiro, Gorilla OpenCode): one short block of text in each agent's rules file, the guard hooks, skills and subagent settings. Your text and settings stay, with a backup first."
  say "For this computer: small watchers that keep work going, the heat down and the Wi-Fi up. Nothing is downloaded. Take it all out again: fieldkit portable remove"
  if { [ "$SETUP" = 1 ] && [ "$RULES" = 1 ]; } || ask "Set it up?"; then
    RULES_DONE=1
    "$VPY" -m fieldkit.rules install --home "$RHOME" && "$VPY" -m fieldkit.rules check --home "$RHOME" || RC=3
    # G11.32: the guard hooks came with the rules; now the skills and the subagent settings, then the one check
    if [ "$RC" = 0 ]; then (cd "$SRC" && "$VPY" -m fieldkit portable apply --home "$RHOME") || RC=3; fi
    [ "$RC" = 0 ] && note "rules       installed and checked under $RHOME with guard hooks, skills and subagent settings (backups in $SRC/state/rules-backup; fk portable checks them again)"
  else
    say "Agent rules not installed."
    [ "$RULES" = 1 ] && RC=3
  fi
fi
# The watchers, timers and ready programs of fieldkit/portable/manifest.yaml: the yes above was for them too. Not in a
# test (no packages) and not when the rules went to another home folder: these belong to this computer.
MACHINE_DONE=0
if [ "$RC" = 0 ] && [ "$RULES_DONE" = 1 ] && [ "${FIELDKIT_SKIP_PIP:-0}" != 1 ] && [ -z "${FIELDKIT_RULES_HOME:-}" ]; then
  MACHINE_DONE=1
  (cd "$SRC" && "$VPY" -m fieldkit portable apply --machine) || say "One of them is not in place yet (the line with NO above). Fieldkit works without it. Later: fieldkit portable apply --machine"
fi
{
  echo "What install.sh downloaded and installed ($(date '+%Y-%m-%d %H:%M'))"
  printf '%s' "$LOG"
  [ "$MACHINE_DONE" = 1 ] && echo "The watchers, timers and ready programs of this computer (take them out: cd $SRC && $VPY -m fieldkit portable remove)"
  if [ "$RULES_DONE" = 1 ]; then
    echo "To remove Fieldkit: cd $SRC && $VPY -m fieldkit portable remove && $VPY -m fieldkit rules uninstall (they take the watchers, hooks and rules out), then delete $SRC."
  else
    echo "Nothing was installed outside $SRC. To remove everything, delete that folder."
  fi
} > "$SRC/INSTALLED.txt"
say "The list of everything downloaded and installed: $SRC/INSTALLED.txt"
if [ "$RC" = 0 ]; then
  [ "$RULES_DONE" = 0 ] && say "Optional AI agent rules: cd $SRC && $VPY -m fieldkit rules install"
  FKBIN="$(dirname "$VPY")/fk"
  OPEN="To search for what you want to do, copy this line, paste it and press Enter: cd '$SRC' && '$VPY' -m fieldkit find"
  # a computer with no desktop folder (a server) gets no shortcut
  if [ -f "$SRC/fieldkit/academic/shortcut.py" ] && [ "${FIELDKIT_SKIP_PIP:-0}" != 1 ] && [ -d "$HOME/Desktop" ]      && ask "Put \"Find with Fieldkit\" on your desktop?"; then
    if (cd "$SRC" && "$VPY" -m fieldkit find --shortcut >/dev/null); then
      OPEN="To search for what you want to do, double-click \"Find with Fieldkit\" on your desktop."
      echo "added       the shortcut Find with Fieldkit (desktop, menu)        remove: cd $SRC && $VPY -m fieldkit find --shortcut --remove" >> "$SRC/INSTALLED.txt"
    fi
  fi
  say ""
  say "Fieldkit is ready."
  say "To open the menu, copy this line, paste it and press Enter:"
  if [ -x "$FKBIN" ] && "$FKBIN" --version >/dev/null 2>&1; then
    say "  '$FKBIN'"
    say "To type just fk from any folder, add this line to your ~/.profile: export PATH=\"$(dirname "$FKBIN"):\$PATH\""
  else
    say "  cd '$SRC' && '$VPY' -m fieldkit"
  fi
  say "$OPEN"
else
  say "NOT READY yet: the doctor's lines above say what is missing and the line that installs it."
fi
exit "$RC"
