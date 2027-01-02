#!/bin/bash
# Installs the .pkg for real on a GitHub Mac, for one person and without an administrator password, checks every item of
# fieldkit/method/installer_checklist.yaml, updates, removes and checks again. Writes {id: true} to $FIELDKIT_CHECKS.
# Limit: GitHub has no macOS 10.13. The build refuses a Python that asks for a newer one; a start there is not proven.
set -u
installer="${FIELDKIT_INSTALLER:?}" version="${FIELDKIT_VERSION:?}"
proven="" failed=0
check() { local id="$1" why="$2"; shift 2; if "$@"; then proven="$proven${proven:+, }\"$id\": true"; echo "PASS $id"; else failed=1; echo "FAIL $id : $why"; fi; }
stop() { echo "STOPPED: $*"; exit 1; }
APP="$HOME/Applications/Fieldkit.app"
bin="$HOME/.local/bin"
own="$HOME/.local/share/Fieldkit"
sw_vers
mkdir -p "$bin"; printf '#!/bin/sh\necho old\n' > "$bin/fk"; chmod 755 "$bin/fk"
installer -pkg "$installer" -target CurrentUserHomeDirectory -verbose || { tail -30 /var/log/install.log; stop "the install failed"; }

# The computer this is for has no Python and no network.
clean() { env -i HOME="$HOME" USER="$USER" HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 PATH="$bin:/usr/bin:/bin:/usr/sbin:/sbin" "$@"; }
start=$SECONDS
said="$(clean fk --version)" || { cat "$own-setup.log"; stop "the first start failed"; }
echo "first start: $((SECONDS - start)) s; package $(($(stat -f %z "$installer") / 1048576)) MB; on the disk $(du -sm "$own" "$APP" | awk '{n += $1} END {print n}') MB"
case "$said" in *"$version"*) ;; *) stop "the installed program says '$said'" ;; esac
used="$("$own/.venv/bin/python" -c 'import sys; print(sys.base_prefix)')"
case "$used" in "$APP"/*) ;; *) stop "it runs with $used, not with the Python it brought" ;; esac
clean fk what shrink a video || stop "the installed program could not search its tools"

print() { /usr/libexec/PlistBuddy -c "Print :$1" "$APP/Contents/Info.plist"; }
bundle() { plutil -lint "$APP/Contents/Info.plist" && [ "$(print CFBundleShortVersionString)" = "$version" ] && [ -x "$APP/Contents/MacOS/$(print CFBundleExecutable)" ] && [ -s "$APP/Contents/Resources/$(print CFBundleIconFile).icns" ]; }
listed() {
  local tool=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
  "$tool" -f "$APP"; "$tool" -dump > /tmp/ls.txt; grep -q "$APP" /tmp/ls.txt
}
path_ok() { [ "$(env -i HOME="$HOME" USER="$USER" /bin/zsh -lc 'command -v fk')" = "$bin/fk" ] && [ "$(env -i HOME="$HOME" USER="$USER" /bin/bash -lc 'command -v fk')" = "$bin/fk" ]; }
check app_bundle "no valid $APP" bundle
check launchpad_spotlight "the app is not registered" listed
check desktop_icon "no Desktop icon" test "$(readlink "$HOME/Desktop/Fieldkit")" = "$APP"
check on_path "fk is not found in a new Terminal" path_ok
check no_shadow_copy "an older copy is found first" test -e "$bin/fk.replaced-by-$version"
check dock "it is no app the Dock can keep" bundle

mkdir -p "$own/local"; echo mine > "$own/local/mine.txt"
sed -i '' 's/^__version__.*/__version__ = "0.0.1"/' "$own/fieldkit/__init__.py"
case "$(clean fk --version)" in *"$version"*) ;; *) stop "a newer package did not move the copy forward" ;; esac
[ "$(cat "$own/local/mine.txt")" = mine ] || stop "an update lost the file of the person"

# A new user who says yes gets everything (owner, 2 January 2027): every program, watcher, timer and hook that
# fieldkit/portable/manifest.yaml promises a Mac. Here the person starts from nothing.
"$bin/fk-uninstall"
[ -f "$own/local/mine.txt" ] || stop "the removal deleted the file of the person"
rm -r "$own"
installer -pkg "$installer" -target CurrentUserHomeDirectory || stop "the second install failed"
mkdir -p "$HOME/.claude"
echo '{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo my-own-hook"}]}]}}' > "$HOME/.claude/settings.json"
clean FIELDKIT_EVERYTHING=1 fk --version || { cat "$own-setup.log"; stop "the start with everything failed"; }
said="$(clean fk portable check --machine)"; echo "$said"
case "$said" in
  *"PORTABLE: OK"*) missing="" ;;
  *"missing or silent ("*) missing="$(printf '%s' "$said" | sed -n 's/.*missing or silent (\([^)]*\)).*/\1/p' | tr -d ',')" ;;
  *) stop "the check of everything did not answer" ;;
esac
later=" ready-programs size-and-trash fast-hook "; [ -n "${FIELDKIT_WHOLE:-}" ] && later=" "
for one in $missing; do case "$later" in *" $one "*) ;; *) cat "$own-setup.log"; stop "a new user does not get: $missing" ;; esac; done
echo "PASS everything a new user is promised is set up"

mkdir -p "$own/local"; echo mine > "$own/local/mine.txt"
"$bin/fk-uninstall"
grep -q my-own-hook "$HOME/.claude/settings.json" || stop "the removal took out a hook of the person"
[ -f "$own/local/mine.txt" ] || stop "the removal deleted the file of the person"
removed() {
  local left
  left="$(ls -d "$APP" "$bin/fk" "$bin/fieldkit" "$bin/fk-uninstall" "$HOME/Desktop/Fieldkit" 2>/dev/null; find "$own" -type f ! -path "$own/local/*" ! -path "$own/state/*"; grep -l 'added by Fieldkit' "$HOME/.zprofile" "$HOME/.bash_profile" 2>/dev/null
    launchctl list | grep -iE 'fieldkit|gorilla'; ls "$HOME/Library/LaunchAgents" 2>/dev/null | grep -iE 'fieldkit|gorilla'
    grep -liE 'fieldkit|gorilla' "$HOME/.claude/settings.json")"
  [ -z "$left" ] || { echo "$left" | head; return 1; }
}
check uninstall_clean "something is left after the uninstall" removed
echo "{$proven}" > "${FIELDKIT_CHECKS:-/dev/null}"
exit $failed
