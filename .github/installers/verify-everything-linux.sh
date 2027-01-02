#!/usr/bin/env bash
# A new Linux user who says yes gets everything (owner, 2 January 2027): every program, watcher, timer, menu entry and hook
# of fieldkit/portable/manifest.yaml, out of this very package, on a whole computer with systemd. Then all of it goes again.
# The package itself (menu, icons, update) is checked by verify-debian.sh. Writes {} to $FIELDKIT_CHECKS.
set -u
installer="${FIELDKIT_INSTALLER:?}" version="${FIELDKIT_VERSION:?}"
stop() { echo "STOPPED: $*"; exit 1; }
home=/opt/person        # a home folder that is nobody's real one
sudo useradd -m -d "$home" ana || stop "no person could be made"
uid="$(id -u ana)"
sudo loginctl enable-linger ana       # this person is signed in: systemd runs their timers
for _ in $(seq 20); do sudo test -S "/run/user/$uid/bus" && break; sleep 1; done
sudo test -S "/run/user/$uid/bus" || stop "systemd of the person did not start"
as_ana() {
  (cd / && sudo -u ana env -i HOME="$home" USER=ana XDG_RUNTIME_DIR="/run/user/$uid" HTTPS_PROXY=http://127.0.0.1:9 \
    HTTP_PROXY=http://127.0.0.1:9 PATH="$home/.local/bin:/usr/local/bin:/usr/bin:/bin" FIELDKIT_EVERYTHING=1 "$@")
}
as_ana sh -c 'mkdir -p ~/.claude && printf "%s" "{\"hooks\":{\"Stop\":[{\"hooks\":[{\"type\":\"command\",\"command\":\"echo my-own-hook\"}]}]}}" > ~/.claude/settings.json'

sudo apt-get install -y "$installer" || stop "the install failed"
start=$SECONDS
said="$(as_ana fk --version)" || { sudo cat "$home/.local/share/Fieldkit-setup.log"; stop "the first start failed"; }
echo "first start with everything: $((SECONDS - start)) s"
[[ "$said" == *"$version"* ]] || stop "the installed program says '$said'"

# Without the version's own zip (a pull request) the programs that only the release builds cannot be here.
later=" ready-programs size-and-trash fast-hook "; [ -n "${FIELDKIT_WHOLE:-}" ] && later=" "
said="$(as_ana fk portable check --machine)"; echo "$said"
case "$said" in
  *"PORTABLE: OK"*) missing="" ;;
  *"missing or silent ("*) missing="$(sed -n 's/.*missing or silent (\([^)]*\)).*/\1/p' <<<"$said" | tr -d ',')" ;;
  *) stop "the check of everything did not answer" ;;
esac
lost=""; for one in $missing; do [[ "$later" == *" $one "* ]] || lost+=" $one"; done
[ -z "$lost" ] || { sudo cat "$home/.local/share/Fieldkit-setup.log"; stop "a new user does not get:$lost"; }
as_ana fk portable prove || stop "a guard of a new user stays silent"
echo "PASS everything a new user is promised is set up"

sudo apt-get remove -y fieldkit
left="$(as_ana systemctl --user list-unit-files --no-legend | grep -iE 'fieldkit|gorilla'
  sudo find "$home/.config/systemd" "$home/.config/autostart" "$home/.local/share" ! -path "$home/.local/share/Fieldkit*" \( -iname '*fieldkit*' -o -iname '*gorilla*' \) 2>/dev/null
  sudo grep -liE 'fieldkit|gorilla' "$home/.claude/settings.json"
  pgrep -u ana -af fieldkit)"
[ -z "$left" ] || { echo "$left" | head -20; stop "something is left after the removal"; }
sudo grep -q my-own-hook "$home/.claude/settings.json" || stop "the removal took out a hook of the person"
echo "PASS nothing of it is left after the removal"
echo "{}" > "${FIELDKIT_CHECKS:-/dev/null}"
