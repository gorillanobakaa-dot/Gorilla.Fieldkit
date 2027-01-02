#!/bin/sh
# The word `fk` of the .deb and of the Mac package. The package holds a kit (the version's own zip, install.sh, the few
# Python packages); the first call sets Fieldkit up for this person with that same install.sh, without a download, in
# ~/.local/share/Fieldkit, and every later call goes straight there. A newer package moves the copy forward the same way.
set -u
kit="${FIELDKIT_KIT:-/usr/lib/fieldkit}"
home="$HOME/.local/share/Fieldkit"
word="$(basename "$0")"; case "$word" in fk|fieldkit) ;; *) word=fk ;; esac
kept="state local"                                         # the person's own folders: never deleted, moved to the new copy
say() { printf '%s\n' "$*" >&2; }
version_in() { sed -n 's/^__version__ *= *"\([^"]*\)".*/\1/p' "$1" 2>/dev/null | head -1; }
newer() { awk -v a="$1" -v b="$2" 'BEGIN { n = split(a, x, "."); split(b, y, "."); for (i = 1; i <= n; i++) { if (x[i]+0 > y[i]+0) exit 0; if (x[i]+0 < y[i]+0) exit 1 } exit 1 }'; }
usable() {
  [ -x "$home/.venv/bin/fk" ] || return 1
  [ "$(uname -s)" = Linux ] || return 0
  real="$(readlink -f "$home/.venv/bin/python")"           # a system that moved to another Python: make the copy again
  [ -d "$home/.venv/lib/${real##*/}" ]
}
everything() {
  # One question, at a keyboard only. FIELDKIT_EVERYTHING=1 or 0 answers it. An update keeps the first answer.
  [ -f "$HOME/.fieldkit/portable.json" ] && return 0
  [ -d "$home" ] && return 1
  case "${FIELDKIT_EVERYTHING:-}" in 1) return 0 ;; 0) return 1 ;; esac
  [ -t 0 ] && [ -t 2 ] || return 1
  say "Set up everything (recommended), or only the menu?"
  say "Everything: small watchers that keep work going, the heat down and the Wi-Fi up, and safety rules for the AI helpers you have. Your own text and settings stay, with a copy first. Later: fk portable remove"
  printf 'Everything? [Y/n] ' >&2
  read -r a || return 1
  case "$a" in n|N|no|No|NO) return 1 ;; *) return 0 ;; esac
}
set_up() {
  how=--no-rules; if everything; then how=--rules; fi
  say "Setting up Fieldkit for you. No download. This takes one to five minutes, once."
  log="$HOME/.local/share/Fieldkit-setup.log"
  mkdir -p "$HOME/.local/share"
  if [ -e "$home.before" ]; then say "STOP: $home.before is left from a setup that broke off. Your files are in it; move it away, then type fk again."; exit 3; fi
  [ -d "$home" ] && mv "$home" "$home.before"
  python=""; [ -x "$kit/python/bin/python3" ] && python="$kit/python/bin/python3"
  if ! FIELDKIT_PYTHON="$python" FIELDKIT_ZIP_URL="file://$(printf '%s' "$kit/fieldkit.zip" | sed 's/ /%20/g')" PIP_NO_INDEX=1 PIP_FIND_LINKS="$kit/wheels" \
      sh "$kit/install.sh" --setup $how "$home" >"$log" 2>&1 </dev/null; then
    [ -d "$home" ] && mv "$home" "$home.broken-$(date +%Y%m%d%H%M%S)"
    [ -d "$home.before" ] && mv "$home.before" "$home"
    say "Fieldkit could not be set up. Nothing of yours changed. What happened: $log"; tail -5 "$log" >&2
    exit 3
  fi
  if [ -d "$home.before" ]; then
    for own in $kept; do
      if [ -d "$home.before/$own" ]; then
        [ -d "$home/$own" ] && mv "$home/$own" "$home/$own.new"
        mv "$home.before/$own" "$home/$own" || exit 3      # the old copy stays when a folder of the person cannot move
        if [ -d "$home/$own.new" ]; then                     # what this setup wrote and the person has not stays too
          cp -Rn "$home/$own.new/." "$home/$own/" 2>/dev/null || true
          rm -rf "$home/$own.new"
        fi
      fi
    done
    # the way back of each tool that changed this computer stays with the person too
    (cd "$home.before" && find toolbox -type d -name backups 2>/dev/null) | while IFS= read -r undo; do
      mkdir -p "$home/$undo" && cp -Rn "$home.before/$undo/." "$home/$undo/" 2>/dev/null || true
    done
    rm -rf "$home.before"
  fi
  say "Fieldkit is ready."
}
have="$(version_in "$home/fieldkit/__init__.py")"
if ! usable || newer "$(cat "$kit/VERSION")" "${have:-0}"; then set_up; fi
exec "$home/.venv/bin/$word" "$@"
